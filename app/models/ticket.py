from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _new_id() -> str:
    return uuid4().hex


class TicketRecuperacao(Base):
    """Solicitações de recuperação de senha encaminhadas ao administrador."""

    __tablename__ = "tickets_recuperacao"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_new_id)
    usuario_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True, index=True
    )
    perfil: Mapped[str] = mapped_column(String(20), nullable=False)  # paciente | profissional
    identificador_informado: Mapped[str] = mapped_column(String(120), nullable=False)
    email_destino: Mapped[str | None] = mapped_column(String(160), nullable=True)
    observacao: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pendente", nullable=False, index=True
    )  # pendente | resolvido | rejeitado
    nova_senha_temporaria: Mapped[str | None] = mapped_column(String(60), nullable=True)
    email_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    resolvido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    usuario: Mapped["Usuario | None"] = relationship()
