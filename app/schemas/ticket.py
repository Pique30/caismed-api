from typing import Literal

from app.schemas.common import CamelModel


class EsqueciSenhaIn(CamelModel):
    perfil: Literal["paciente", "profissional"]
    identificador: str
    observacao: str = ""


class EsqueciSenhaOut(CamelModel):
    ok: bool = True
    message: str


class TicketResolverIn(CamelModel):
    acao: Literal["aprovar", "rejeitar"]
    senha_temporaria: str | None = None


class EmailEnvioOut(CamelModel):
    enviado: bool
    modo: str
    detalhe: str


class TicketOut(CamelModel):
    id: str
    usuario_id: str | None = None
    usuario_nome: str | None = None
    perfil: str
    identificador_informado: str
    email_destino: str | None = None
    observacao: str
    status: str
    nova_senha_temporaria: str | None = None
    email_status: str | None = None
    criado_em: str
    resolvido_em: str | None = None


class TicketResolucaoOut(CamelModel):
    ticket: TicketOut
    email: EmailEnvioOut
    message: str
