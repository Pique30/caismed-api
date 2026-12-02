from uuid import uuid4

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import ApiException
from app.core.security import PerfilEnum, hash_password
from app.core.utils import email_valido, parse_hhmm
from app.models.catalogo import Clinica, Disponibilidade, Especialidade
from app.models.usuario import Profissional, Usuario
from app.schemas.catalogo import (
    ClinicaCreateIn,
    ClinicaOut,
    ClinicaUpdateIn,
    DisponibilidadeCreateIn,
    DisponibilidadeOut,
    EspecialidadeCreateIn,
    EspecialidadeOut,
    EspecialidadeUpdateIn,
    ProfissionalAdminOut,
    ProfissionalCreateIn,
    ProfissionalOut,
    ProfissionalUpdateIn,
)
from app.services import agenda_service

# Grade padrão criada automaticamente quando o admin informa uma clínica ao cadastrar o médico
DIAS_PADRAO = [1, 2, 3, 4, 5]  # Segunda a Sexta (padrão JS 0=Dom..6=Sáb)
BLOCOS_PADRAO = [("08:00", "12:00"), ("13:00", "17:00")]


def criar_especialidade(db: Session, body: EspecialidadeCreateIn) -> EspecialidadeOut:
    esp_id = body.id.strip().lower().replace(" ", "_")
    if db.get(Especialidade, esp_id):
        raise ApiException(status.HTTP_409_CONFLICT, "Já existe uma especialidade com este ID.")
    esp = Especialidade(
        id=esp_id,
        nome=body.nome.strip(),
        descricao=body.descricao.strip(),
        valor=float(body.valor),
        ativa=True,
    )
    db.add(esp)
    db.commit()
    return EspecialidadeOut(id=esp.id, nome=esp.nome, descricao=esp.descricao, valor=float(esp.valor))


def atualizar_especialidade(
    db: Session, esp_id: str, body: EspecialidadeUpdateIn
) -> EspecialidadeOut:
    esp = db.get(Especialidade, esp_id)
    if esp is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Especialidade não encontrada.")
    if body.nome is not None:
        esp.nome = body.nome.strip()
    if body.descricao is not None:
        esp.descricao = body.descricao.strip()
    if body.valor is not None:
        esp.valor = float(body.valor)
    if body.ativa is not None:
        esp.ativa = body.ativa
    db.commit()
    return EspecialidadeOut(id=esp.id, nome=esp.nome, descricao=esp.descricao, valor=float(esp.valor))


def criar_clinica(db: Session, body: ClinicaCreateIn) -> ClinicaOut:
    cid = body.id.strip() if body.id else f"u-{uuid4().hex[:8]}"
    if db.get(Clinica, cid):
        raise ApiException(status.HTTP_409_CONFLICT, "Já existe uma clínica com este ID.")
    c = Clinica(
        id=cid,
        nome=body.nome.strip(),
        bairro=body.bairro.strip(),
        cidade=body.cidade.strip(),
        endereco=body.endereco.strip(),
        telefone=body.telefone.strip(),
        horario=body.horario.strip(),
        ativa=True,
    )
    db.add(c)
    db.commit()
    return ClinicaOut(
        id=c.id,
        nome=c.nome,
        bairro=c.bairro,
        cidade=c.cidade,
        endereco=c.endereco,
        telefone=c.telefone,
        horario=c.horario,
    )


def atualizar_clinica(db: Session, clinica_id: str, body: ClinicaUpdateIn) -> ClinicaOut:
    c = db.get(Clinica, clinica_id)
    if c is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Clínica não encontrada.")
    for campo in ("nome", "bairro", "cidade", "endereco", "telefone", "horario"):
        val = getattr(body, campo)
        if val is not None:
            setattr(c, campo, val.strip())
    if body.ativa is not None:
        c.ativa = body.ativa
    db.commit()
    return ClinicaOut(
        id=c.id,
        nome=c.nome,
        bairro=c.bairro,
        cidade=c.cidade,
        endereco=c.endereco,
        telefone=c.telefone,
        horario=c.horario,
    )


def listar_profissionais_admin(db: Session) -> list[ProfissionalAdminOut]:
    """Lista todos os profissionais para o painel administrativo (incluindo matrícula, e-mail e próximo slot)."""
    profs = (
        db.scalars(
            select(Profissional)
            .join(Profissional.usuario)
            .options(
                joinedload(Profissional.usuario),
                joinedload(Profissional.especialidades),
                joinedload(Profissional.disponibilidades),
            )
            .order_by(Usuario.nome.asc())
        )
        .unique()
        .all()
    )
    ativos_resumo = {p.id: p for p in agenda_service.listar_profissionais(db)}

    return [
        ProfissionalAdminOut(
            id=p.usuario_id,
            nome=p.usuario.nome,
            matricula=p.matricula,
            email=p.usuario.email,
            ativo=p.usuario.ativo,
            crm=p.crm,
            especialidades=[e.id for e in p.especialidades],
            nota=float(p.nota),
            bio=p.bio,
            clinicas=sorted({d.clinica_id for d in p.disponibilidades}),
            proximo=ativos_resumo[p.usuario_id].proximo if p.usuario_id in ativos_resumo else None,
        )
        for p in profs
    ]


def criar_profissional(db: Session, body: ProfissionalCreateIn) -> ProfissionalAdminOut:
    matricula = body.matricula.strip()
    if not matricula:
        raise ApiException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Informe a matrícula do profissional.")

    if db.scalar(select(Profissional.usuario_id).where(Profissional.matricula == matricula)):
        raise ApiException(status.HTTP_409_CONFLICT, "Já existe um profissional com esta matrícula.")

    email = body.email.strip().lower() if body.email and body.email.strip() else None
    if email:
        if not email_valido(email):
            raise ApiException(status.HTTP_422_UNPROCESSABLE_CONTENT, "E-mail inválido.")
        if db.scalar(select(Usuario.id).where(Usuario.email == email)):
            raise ApiException(status.HTTP_409_CONFLICT, "Este e-mail já está em uso.")

    # Aceita tanto `especialidade` (singular) quanto `especialidades` (lista)
    esp_ids: list[str] = []
    if body.especialidades:
        esp_ids.extend(e.strip() for e in body.especialidades if e and e.strip())
    if body.especialidade and body.especialidade.strip():
        if body.especialidade.strip() not in esp_ids:
            esp_ids.append(body.especialidade.strip())

    if not esp_ids:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Selecione pelo menos uma especialidade para o profissional.",
        )

    esps = db.scalars(select(Especialidade).where(Especialidade.id.in_(esp_ids))).all()
    if len(esps) != len(set(esp_ids)):
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Uma ou mais especialidades informadas não existem.",
        )

    clinica_alvo: Clinica | None = None
    if body.clinica_id and body.clinica_id.strip():
        clinica_alvo = db.get(Clinica, body.clinica_id.strip())
        if clinica_alvo is None:
            raise ApiException(status.HTTP_404_NOT_FOUND, "Clínica não encontrada.")

    # Valida horários customizados se informados
    blocos: list[tuple[str, str]] = BLOCOS_PADRAO
    if body.hora_inicio or body.hora_fim:
        if not (body.hora_inicio and body.hora_fim):
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Informe tanto o horário inicial quanto o horário final.",
            )
        if parse_hhmm(body.hora_fim) <= parse_hhmm(body.hora_inicio):
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "O horário final deve ser maior que o horário inicial.",
            )
        blocos = [(body.hora_inicio, body.hora_fim)]

    dias = body.dias_semana if body.dias_semana else DIAS_PADRAO
    if any(d < 0 or d > 6 for d in dias):
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Os dias da semana devem estar entre 0 (Domingo) e 6 (Sábado).",
        )

    uid = body.id.strip() if body.id else f"m-{uuid4().hex[:8]}"
    if db.get(Usuario, uid):
        raise ApiException(status.HTTP_409_CONFLICT, "Já existe um usuário com este ID.")

    usuario = Usuario(
        id=uid,
        perfil=PerfilEnum.PROFISSIONAL.value,
        nome=body.nome.strip(),
        email=email,
        senha_hash=hash_password(body.senha),
        ativo=True,
    )
    prof = Profissional(
        usuario_id=uid,
        matricula=matricula,
        crm=body.crm.strip(),
        nota=float(body.nota),
        bio=body.bio.strip(),
        especialidades=list(esps),
    )
    db.add(usuario)
    db.add(prof)
    db.flush()

    clinicas_ids: list[str] = []
    if clinica_alvo is not None:
        clinicas_ids = [clinica_alvo.id]
        for dia in sorted(set(dias)):
            for inicio, fim in blocos:
                db.add(
                    Disponibilidade(
                        profissional_id=uid,
                        clinica_id=clinica_alvo.id,
                        dia_semana=dia,
                        hora_inicio=inicio,
                        hora_fim=fim,
                        duracao_minutos=body.duracao_minutos,
                    )
                )

    db.commit()

    # Calcula o próximo horário livre para já devolver completo ao painel admin
    profs_ativos = agenda_service.listar_profissionais(db, q=usuario.nome)
    encontrado = next((p for p in profs_ativos if p.id == uid), None)

    return ProfissionalAdminOut(
        id=uid,
        nome=usuario.nome,
        matricula=prof.matricula,
        email=usuario.email,
        ativo=usuario.ativo,
        crm=prof.crm,
        especialidades=[e.id for e in esps],
        nota=float(prof.nota),
        bio=prof.bio,
        clinicas=clinicas_ids,
        proximo=encontrado.proximo if encontrado else None,
    )


def atualizar_profissional(
    db: Session, profissional_id: str, body: ProfissionalUpdateIn
) -> ProfissionalOut:
    prof = db.scalar(
        select(Profissional)
        .options(
            joinedload(Profissional.usuario),
            joinedload(Profissional.especialidades),
            joinedload(Profissional.disponibilidades),
        )
        .where(Profissional.usuario_id == profissional_id)
    )
    if prof is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Profissional não encontrado.")

    if body.nome is not None:
        prof.usuario.nome = body.nome.strip()
    if body.crm is not None:
        prof.crm = body.crm.strip()
    if body.nota is not None:
        prof.nota = float(body.nota)
    if body.bio is not None:
        prof.bio = body.bio.strip()
    if body.ativo is not None:
        prof.usuario.ativo = body.ativo
    if body.especialidades is not None:
        esps = db.scalars(
            select(Especialidade).where(Especialidade.id.in_(body.especialidades))
        ).all()
        if not esps or len(esps) != len(set(body.especialidades)):
            raise ApiException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Uma ou mais especialidades informadas não existem.",
            )
        prof.especialidades = list(esps)

    db.commit()
    return ProfissionalOut(
        id=prof.usuario_id,
        nome=prof.usuario.nome,
        crm=prof.crm,
        especialidades=[e.id for e in prof.especialidades],
        nota=float(prof.nota),
        bio=prof.bio,
        clinicas=sorted({d.clinica_id for d in prof.disponibilidades}),
        proximo=None,
    )


def adicionar_disponibilidade(
    db: Session, profissional_id: str, body: DisponibilidadeCreateIn
) -> DisponibilidadeOut:
    if db.get(Profissional, profissional_id) is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Profissional não encontrado.")
    if db.get(Clinica, body.clinica_id) is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Clínica não encontrada.")

    inicio = parse_hhmm(body.hora_inicio)
    fim = parse_hhmm(body.hora_fim)
    if fim <= inicio:
        raise ApiException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "O horário final deve ser maior que o horário inicial.",
        )

    disp = Disponibilidade(
        profissional_id=profissional_id,
        clinica_id=body.clinica_id,
        dia_semana=body.dia_semana,
        hora_inicio=body.hora_inicio,
        hora_fim=body.hora_fim,
        duracao_minutos=body.duracao_minutos,
    )
    db.add(disp)
    db.commit()
    return DisponibilidadeOut(
        id=disp.id,
        profissional_id=disp.profissional_id,
        clinica_id=disp.clinica_id,
        dia_semana=disp.dia_semana,
        hora_inicio=disp.hora_inicio,
        hora_fim=disp.hora_fim,
        duracao_minutos=disp.duracao_minutos,
    )


def remover_disponibilidade(db: Session, disponibilidade_id: str) -> None:
    disp = db.get(Disponibilidade, disponibilidade_id)
    if disp is None:
        raise ApiException(status.HTTP_404_NOT_FOUND, "Disponibilidade não encontrada.")
    db.delete(disp)
    db.commit()
