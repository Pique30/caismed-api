from datetime import datetime, timezone
import secrets

from fastapi import status
from sqlalchemy import case, select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import ApiException
from app.core.security import hash_password
from app.core.utils import so_digitos
from app.models.ticket import TicketRecuperacao
from app.models.usuario import Paciente, Profissional, Usuario
from app.schemas.ticket import (
    EmailEnvioOut,
    EsqueciSenhaIn,
    EsqueciSenhaOut,
    TicketOut,
    TicketResolucaoOut,
    TicketResolverIn,
)
from app.services import email_service
from app.services.notificacao_service import criar_notificacao

MENSAGEM_GENERICA_SOLICITACAO = (
    "Se os dados informados estiverem corretos, sua solicitação foi encaminhada ao administrador. "
    "Em breve você receberá orientações no e-mail cadastrado."
)


def _serializar_ticket(t: TicketRecuperacao) -> TicketOut:
    return TicketOut(
        id=t.id,
        usuario_id=t.usuario_id,
        usuario_nome=t.usuario.nome if t.usuario else None,
        perfil=t.perfil,
        identificador_informado=t.identificador_informado,
        email_destino=t.email_destino,
        observacao=t.observacao,
        status=t.status,
        nova_senha_temporaria=t.nova_senha_temporaria,
        email_status=t.email_status,
        criado_em=t.criado_em.isoformat(),
        resolvido_em=t.resolvido_em.isoformat() if t.resolvido_em else None,
    )


def _localizar_usuario(db: Session, perfil: str, identificador: str) -> Usuario | None:
    ident = identificador.strip()
    if perfil == "paciente":
        cpf_digits = so_digitos(ident)
        if len(cpf_digits) == 11:
            pac = db.scalar(
                select(Paciente)
                .options(joinedload(Paciente.usuario))
                .where(Paciente.cpf == cpf_digits)
            )
            if pac and pac.usuario:
                return pac.usuario
        if "@" in ident:
            return db.scalar(
                select(Usuario).where(
                    Usuario.perfil == "paciente",
                    Usuario.email == ident.lower(),
                )
            )
        return None

    if perfil == "profissional":
        prof = db.scalar(
            select(Profissional)
            .options(joinedload(Profissional.usuario))
            .where(Profissional.matricula == ident)
        )
        if prof and prof.usuario:
            return prof.usuario
        if "@" in ident:
            return db.scalar(
                select(Usuario).where(
                    Usuario.perfil == "profissional",
                    Usuario.email == ident.lower(),
                )
            )
        return None

    return None


def solicitar_recuperacao_senha(db: Session, body: EsqueciSenhaIn) -> EsqueciSenhaOut:
    identificador = body.identificador.strip()
    if len(identificador) < 2:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Informe seu CPF ou matrícula para solicitar a recuperação de senha.",
        )

    usuario = _localizar_usuario(db, body.perfil, identificador)
    ticket = TicketRecuperacao(
        usuario_id=usuario.id if usuario else None,
        perfil=body.perfil,
        identificador_informado=identificador,
        email_destino=usuario.email if usuario else None,
        observacao=body.observacao.strip(),
        status="pendente",
    )
    db.add(ticket)
    db.commit()

    return EsqueciSenhaOut(ok=True, message=MENSAGEM_GENERICA_SOLICITACAO)


def listar_tickets(db: Session, status_filtro: str | None = None) -> list[TicketOut]:
    prioridade_status = case(
        (TicketRecuperacao.status == "pendente", 0),
        (TicketRecuperacao.status == "resolvido", 1),
        else_=2,
    )
    stmt = (
        select(TicketRecuperacao)
        .options(joinedload(TicketRecuperacao.usuario))
        .order_by(prioridade_status.asc(), TicketRecuperacao.criado_em.desc())
    )
    if status_filtro and status_filtro.strip():
        st = status_filtro.strip().lower()
        if st not in {"pendente", "resolvido", "rejeitado"}:
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Status de filtro inválido. Use pendente, resolvido ou rejeitado.",
            )
        stmt = stmt.where(TicketRecuperacao.status == st)

    itens = db.scalars(stmt).all()
    return [_serializar_ticket(t) for t in itens]


def _gerar_senha_temporaria() -> str:
    return f"Cais@{secrets.token_hex(3).upper()}"


def resolver_ticket(
    db: Session, ticket_id: str, body: TicketResolverIn
) -> TicketResolucaoOut:
    ticket = db.scalar(
        select(TicketRecuperacao)
        .options(joinedload(TicketRecuperacao.usuario))
        .where(TicketRecuperacao.id == ticket_id)
    )
    if ticket is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Ticket de recuperação não encontrado.")

    if ticket.status != "pendente":
        raise ApiException(
            status.HTTP_400_BAD_REQUEST,
            "Este ticket já foi processado anteriormente.",
        )

    agora = datetime.now(timezone.utc)

    if body.acao == "rejeitar":
        ticket.status = "rejeitado"
        ticket.resolvido_em = agora
        ticket.email_status = "nao_aplicavel"
        db.commit()
        db.refresh(ticket)
        return TicketResolucaoOut(
            ticket=_serializar_ticket(ticket),
            email=EmailEnvioOut(
                enviado=False,
                modo="nao_aplicavel",
                detalhe="Ticket rejeitado; nenhum e-mail foi enviado.",
            ),
            message="Ticket rejeitado com sucesso.",
        )

    # Ação: aprovar
    if ticket.usuario is None:
        raise ApiException(
            status.HTTP_400_BAD_REQUEST,
            "Não há usuário vinculado a este identificador. Rejeite o ticket.",
        )

    if body.senha_temporaria and body.senha_temporaria.strip():
        senha_temp = body.senha_temporaria.strip()
        if len(senha_temp) < 6:
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A senha temporária deve ter pelo menos 6 caracteres.",
            )
    else:
        senha_temp = _gerar_senha_temporaria()

    ticket.usuario.senha_hash = hash_password(senha_temp)
    email_destino = ticket.email_destino or ticket.usuario.email
    ticket.email_destino = email_destino

    resultado_email = email_service.enviar_email_recuperacao(
        para=email_destino,
        nome_usuario=ticket.usuario.nome,
        perfil=ticket.perfil,
        identificador=ticket.identificador_informado,
        senha_temporaria=senha_temp,
    )

    ticket.status = "resolvido"
    ticket.nova_senha_temporaria = senha_temp
    ticket.email_status = resultado_email.modo
    ticket.resolvido_em = agora

    criar_notificacao(
        db,
        usuario_id=ticket.usuario.id,
        titulo="Senha redefinida",
        texto="Sua solicitação de recuperação de senha foi atendida pelo administrador.",
    )
    db.commit()
    db.refresh(ticket)

    msg = (
        "Ticket aprovado! Senha atualizada e e-mail enviado via SMTP."
        if resultado_email.enviado
        else "Ticket aprovado! Senha atualizada (envio registrado em modo fallback)."
    )
    return TicketResolucaoOut(
        ticket=_serializar_ticket(ticket),
        email=resultado_email,
        message=msg,
    )
