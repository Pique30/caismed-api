from sqlalchemy.orm import Session

from app.core.security import PerfilEnum, hash_password
from app.models.catalogo import Clinica, Especialidade
from app.models.usuario import Usuario

ESPECIALIDADES_SEED = [
    {
        "id": "clinico_geral",
        "nome": "Clínico Geral",
        "descricao": "Avaliação geral e porta de entrada para outras especialidades",
        "valor": 180.0,
    },
    {
        "id": "pediatria",
        "nome": "Pediatria",
        "descricao": "Saúde de bebês, crianças e adolescentes",
        "valor": 200.0,
    },
    {
        "id": "cardiologia",
        "nome": "Cardiologia",
        "descricao": "Coração, pressão arterial e circulação",
        "valor": 260.0,
    },
    {
        "id": "dermatologia",
        "nome": "Dermatologia",
        "descricao": "Pele, cabelos e unhas",
        "valor": 240.0,
    },
    {
        "id": "ortopedia",
        "nome": "Ortopedia",
        "descricao": "Ossos, articulações, coluna e músculos",
        "valor": 250.0,
    },
    {
        "id": "ginecologia",
        "nome": "Ginecologia",
        "descricao": "Saúde da mulher e gestação",
        "valor": 230.0,
    },
]

CLINICAS_SEED = [
    {
        "id": "u1",
        "nome": "CaisMed Olinda",
        "bairro": "Casa Caiada",
        "cidade": "Olinda",
        "endereco": "Av. Presidente Kennedy, 1200",
        "telefone": "(81) 3000-1001",
        "horario": "Seg a Sex, 7h às 19h. Sáb, 8h às 12h",
    },
    {
        "id": "u2",
        "nome": "CaisMed Recife",
        "bairro": "Boa Viagem",
        "cidade": "Recife",
        "endereco": "Av. Domingos Ferreira, 850",
        "telefone": "(81) 3000-1002",
        "horario": "Seg a Sex, 7h às 20h. Sáb, 8h às 13h",
    },
    {
        "id": "u3",
        "nome": "CaisMed Paulista",
        "bairro": "Centro",
        "cidade": "Paulista",
        "endereco": "Av. Duque de Caxias, 430",
        "telefone": "(81) 3000-1003",
        "horario": "Seg a Sex, 7h às 18h",
    },
]


def seed_database(db: Session) -> None:
    """
    Popula a base mínima inicial de forma idempotente:
    - Especialidades da rede
    - Clínicas da rede
    - Usuário Administrador padrão para primeiro acesso (admin@caismed.com.br / admin123)

    Profissionais são cadastrados dinamicamente pelo Administrador via /api/admin/profissionais,
    e pacientes criam suas próprias contas via /api/auth/register.
    """
    for item in ESPECIALIDADES_SEED:
        if db.get(Especialidade, item["id"]) is None:
            db.add(Especialidade(**item))

    for item in CLINICAS_SEED:
        if db.get(Clinica, item["id"]) is None:
            db.add(Clinica(**item))

    if db.get(Usuario, "adm-demo") is None:
        db.add(
            Usuario(
                id="adm-demo",
                perfil=PerfilEnum.ADMIN.value,
                nome="Administrador CaisMed",
                email="admin@caismed.com.br",
                senha_hash=hash_password("admin123"),
            )
        )

    db.commit()
