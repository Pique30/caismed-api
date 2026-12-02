"""Camada de serviços e regras de negócio da API CaisMed."""

from app.services import (
    admin_service,
    agenda_service,
    auth_service,
    consulta_service,
    email_service,
    ia_service,
    notificacao_service,
    ticket_service,
    triagem_service,
)

__all__ = [
    "admin_service",
    "agenda_service",
    "auth_service",
    "consulta_service",
    "email_service",
    "ia_service",
    "notificacao_service",
    "ticket_service",
    "triagem_service",
]
