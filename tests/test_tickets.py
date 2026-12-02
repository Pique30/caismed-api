import smtplib

from app.core.config import get_settings
from tests.conftest import create_professional_as_admin, login_headers, register_patient


def test_esqueci_senha_ticket_aprovacao_fallback_e_novo_login(client):
    h_adm = login_headers(client, "admin", "admin@caismed.com.br", "admin123")
    h_pac, pac = register_patient(client)

    # 1. Paciente solicita recuperação de senha (rota pública)
    req = client.post(
        "/api/auth/esqueci-senha",
        json={
            "perfil": "paciente",
            "identificador": "390.533.447-05",
            "observacao": "Esqueci minha senha de acesso",
        },
    )
    assert req.status_code == 201, req.text
    assert req.json()["ok"] is True
    assert "administrador" in req.json()["message"].lower()

    # 2. Identificador inexistente retorna a mesma mensagem genérica segura sem quebrar
    req_inexistente = client.post(
        "/api/auth/esqueci-senha",
        json={"perfil": "paciente", "identificador": "999.999.999-99"},
    )
    assert req_inexistente.status_code == 201
    assert req_inexistente.json()["message"] == req.json()["message"]

    # 3. RBAC: paciente não pode listar nem resolver tickets
    assert client.get("/api/admin/tickets", headers=h_pac).status_code == 403

    # 4. Admin lista tickets pendentes
    pendentes = client.get("/api/admin/tickets?status=pendente", headers=h_adm)
    assert pendentes.status_code == 200
    lista = pendentes.json()
    assert len(lista) == 2

    ticket_valido = next(t for t in lista if t["usuarioId"] == pac["id"])
    ticket_desconhecido = next(t for t in lista if t["usuarioId"] is None)
    assert ticket_valido["emailDestino"] == "maria@exemplo.com"
    assert ticket_valido["usuarioNome"] == "Maria Oliveira"

    # 5. Aprovar ticket sem usuário vinculado deve retornar 400 (admin deve rejeitar)
    err_aprovar = client.post(
        f"/api/admin/tickets/{ticket_desconhecido['id']}/resolver",
        headers=h_adm,
        json={"acao": "aprovar"},
    )
    assert err_aprovar.status_code == 400

    # Rejeitar ticket desconhecido funciona
    rej = client.post(
        f"/api/admin/tickets/{ticket_desconhecido['id']}/resolver",
        headers=h_adm,
        json={"acao": "rejeitar"},
    )
    assert rej.status_code == 200
    assert rej.json()["ticket"]["status"] == "rejeitado"

    # 6. Admin aprova ticket válido em modo fallback (sem SMTP configurado)
    res = client.post(
        f"/api/admin/tickets/{ticket_valido['id']}/resolver",
        headers=h_adm,
        json={"acao": "aprovar"},
    )
    assert res.status_code == 200, res.text
    res_data = res.json()
    assert res_data["ticket"]["status"] == "resolvido"
    assert res_data["email"]["enviado"] is False
    assert res_data["email"]["modo"] == "fallback"
    nova_senha = res_data["ticket"]["novaSenhaTemporaria"]
    assert nova_senha and len(nova_senha) >= 6

    # 7. Não é possível resolver o mesmo ticket duas vezes
    dup = client.post(
        f"/api/admin/tickets/{ticket_valido['id']}/resolver",
        headers=h_adm,
        json={"acao": "aprovar"},
    )
    assert dup.status_code == 400

    # 8. Senha antiga não funciona mais; nova senha temporária funciona imediatamente!
    login_antigo = client.post(
        "/api/auth/login",
        json={"perfil": "paciente", "login": "390.533.447-05", "senha": "123456"},
    )
    assert login_antigo.status_code == 401

    login_novo = client.post(
        "/api/auth/login",
        json={"perfil": "paciente", "login": "390.533.447-05", "senha": nova_senha},
    )
    assert login_novo.status_code == 200

    # 9. Filtro por status=resolvido traz o ticket resolvido
    resolvidos = client.get("/api/admin/tickets?status=resolvido", headers=h_adm).json()
    assert len(resolvidos) == 1
    assert resolvidos[0]["id"] == ticket_valido["id"]


def test_ticket_profissional_com_envio_smtp_mockado(client, monkeypatch):
    h_adm = login_headers(client, "admin", "admin@caismed.com.br", "admin123")
    create_professional_as_admin(
        client,
        h_adm,
        id="m1",
        nome="Dra. Helena Cavalcanti",
        email="helena@caismed.com.br",
        matricula="2001",
        crm="CRM-PE 12345",
        especialidade="clinico_geral",
        clinica_id="u1",
    )

    # Profissional abre ticket de recuperação
    req = client.post(
        "/api/auth/esqueci-senha",
        json={"perfil": "profissional", "identificador": "2001", "observacao": "Troquei de celular"},
    )
    assert req.status_code == 201

    tickets = client.get("/api/admin/tickets?status=pendente", headers=h_adm).json()
    assert len(tickets) == 1
    tid = tickets[0]["id"]

    # Simula configuração SMTP e servidor SMTP
    enviados = []

    class _FakeSMTP:
        def __init__(self, host, port, timeout=None):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, user, password):
            self.user = user

        def send_message(self, msg):
            enviados.append(msg)

    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.exemplo.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_user", "mailer@caismed.com.br")
    monkeypatch.setattr(settings, "smtp_password", "segredo")
    monkeypatch.setattr(settings, "mail_use_tls", True)
    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)

    res = client.post(
        f"/api/admin/tickets/{tid}/resolver",
        headers=h_adm,
        json={"acao": "aprovar", "senhaTemporaria": "TempPro2026"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ticket"]["status"] == "resolvido"
    assert body["ticket"]["novaSenhaTemporaria"] == "TempPro2026"
    assert body["email"]["enviado"] is True
    assert body["email"]["modo"] == "smtp"

    assert len(enviados) == 1
    assert enviados[0]["To"] == "helena@caismed.com.br"
    assert "TempPro2026" in enviados[0].get_content()

    # Profissional consegue logar com a senha temporária definida pelo admin
    login_pro = client.post(
        "/api/auth/login",
        json={"perfil": "profissional", "login": "2001", "senha": "TempPro2026"},
    )
    assert login_pro.status_code == 200
