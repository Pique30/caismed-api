"""Serviço de envio de e-mail via SMTP configurável por .env com fallback seguro."""

from email.message import EmailMessage
import logging
import smtplib

from app.core.config import get_settings
from app.schemas.ticket import EmailEnvioOut

logger = logging.getLogger("caismed.email")


def enviar_email_recuperacao(
    *,
    para: str | None,
    nome_usuario: str,
    perfil: str,
    identificador: str,
    senha_temporaria: str,
) -> EmailEnvioOut:
    """Envia senha temporária por SMTP ou registra em fallback seguro caso SMTP não esteja configurado."""
    destinatario = (para or "").strip()
    if not destinatario:
        return EmailEnvioOut(
            enviado=False,
            modo="sem_email",
            detalhe="O usuário não possui e-mail cadastrado; repasse a senha temporária por outro canal.",
        )

    settings = get_settings()
    assunto = "CaisMed — Nova senha temporária de acesso"
    rotulo_login = "CPF" if perfil == "paciente" else "Matrícula"
    corpo = (
        f"Olá, {nome_usuario}!\n\n"
        f"Sua solicitação de recuperação de senha no CaisMed foi aprovada pelo administrador.\n\n"
        f"- Perfil: {perfil.capitalize()}\n"
        f"- {rotulo_login}: {identificador}\n"
        f"- Senha temporária: {senha_temporaria}\n\n"
        "Após entrar no aplicativo, recomendamos alterar sua senha em Perfil > Editar Meus Dados.\n\n"
        "Equipe CaisMed — Saúde na Palma da Mão"
    )

    if not settings.smtp_configured:
        logger.info(
            "[EMAIL FALLBACK] Para=%s | Assunto=%s | Perfil=%s | Identificador=%s",
            destinatario,
            assunto,
            perfil,
            identificador,
        )
        return EmailEnvioOut(
            enviado=False,
            modo="fallback",
            detalhe=f"SMTP não configurado no servidor. Envio para {destinatario} registrado em modo fallback.",
        )

    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = settings.mail_from
    msg["To"] = destinatario
    msg.set_content(corpo)

    try:
        if settings.smtp_port == 465 and not settings.mail_use_tls:
            with smtplib.SMTP_SSL(
                settings.smtp_host.strip(),
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            ) as server:
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(
                settings.smtp_host.strip(),
                settings.smtp_port,
                timeout=settings.smtp_timeout_seconds,
            ) as server:
                server.ehlo()
                if settings.mail_use_tls:
                    server.starttls()
                    server.ehlo()
                if settings.smtp_user and settings.smtp_password:
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)

        logger.info("[EMAIL SMTP] Enviado com sucesso para %s", destinatario)
        return EmailEnvioOut(
            enviado=True,
            modo="smtp",
            detalhe=f"E-mail enviado via SMTP para {destinatario}.",
        )
    except Exception as exc:
        logger.warning("[EMAIL SMTP ERRO] Falha ao enviar para %s: %s", destinatario, exc)
        return EmailEnvioOut(
            enviado=False,
            modo="fallback",
            detalhe=f"Não foi possível enviar via SMTP ({exc}); registrado em modo fallback.",
        )
