from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.core import email as email_mod
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Tenant, Usuario
from app.main import app


def _cliente():
    c = TestClient(app)
    c.get("/api/auth/estado")
    return c


def _h(c):
    return {"x-csrf-token": c.cookies.get("os_csrf")}


def _caixa(monkeypatch):
    caixa = []
    monkeypatch.setattr(email_mod, "enviar", lambda para, assunto, texto: caixa.append((para, assunto, texto)))
    return caixa


def _token(texto):
    return texto.split("token=")[1].split()[0]


def test_cadastro_confirmacao_e_trial(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    caixa = _caixa(monkeypatch)
    c = _cliente()
    r = c.post("/api/cadastro", json={"empresa": "Hotel Mar", "email": "Dono@HotelMar.com", "senha": "senha-boa-1234"})
    assert r.status_code == 200 and len(caixa) == 1 and caixa[0][0] == "dono@hotelmar.com"
    assert c.post("/api/auth/login", json={"email": "dono@hotelmar.com", "senha": "senha-boa-1234"}).status_code == 403
    assert c.post("/api/cadastro/confirmar", json={"token": _token(caixa[0][2])}).status_code == 200
    est = c.get("/api/auth/estado").json()
    assert est["empresa"]["nome"] == "Hotel Mar" and est["empresa"]["estado"] == "trial" and est["papel"] == "admin"
    with SessionLocal() as db:
        t = db.query(Tenant).filter_by(nome="Hotel Mar").one()
        dias = (t.trial_ate.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).days
        assert 29 <= dias <= 30 and len(t.dek_cifrada) > 40
    # token de uso único
    assert c.post("/api/cadastro/confirmar", json={"token": _token(caixa[0][2])}, headers=_h(c)).status_code == 400


def test_email_repetido_nao_revela_e_nao_duplica(monkeypatch):
    caixa = _caixa(monkeypatch)
    c = _cliente()
    c.post("/api/cadastro", json={"empresa": "X1", "email": "rep@x.com", "senha": "senha-boa-1234"})
    r = c.post("/api/cadastro", json={"empresa": "X2", "email": "rep@x.com", "senha": "senha-boa-1234"})
    assert r.status_code == 200  # mesma resposta: não revela que o e-mail existe
    assert "já tem conta" in caixa[1][2]
    with SessionLocal() as db:
        assert db.query(Tenant).filter(Tenant.nome.in_(["X1", "X2"])).count() == 1


def test_senha_fraca_recusada(monkeypatch):
    _caixa(monkeypatch)
    assert _cliente().post("/api/cadastro", json={"empresa": "Yy", "email": "y@y.com", "senha": "curta"}).status_code == 400


def test_convite_admin_e_usuarios(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    caixa = _caixa(monkeypatch)
    adm = _cliente()
    adm.post("/api/cadastro", json={"empresa": "Conv", "email": "adm@conv.com", "senha": "senha-boa-1234"})
    adm.post("/api/cadastro/confirmar", json={"token": _token(caixa[-1][2])})
    assert adm.post("/api/usuarios/convites", json={"email": "op@conv.com", "papel": "leitura"}, headers=_h(adm)).status_code == 200
    tok = _token(caixa[-1][2])
    novo = _cliente()
    assert novo.get(f"/api/cadastro/convite?token={tok}").json() == {"empresa": "Conv", "email": "op@conv.com"}
    assert novo.post("/api/cadastro/convite", json={"token": tok, "senha": "senha-boa-1234"}).status_code == 200
    assert novo.get("/api/auth/estado").json()["papel"] == "leitura"
    assert novo.post("/api/usuarios/convites", json={"email": "z@conv.com", "papel": "admin"}, headers=_h(novo)).status_code == 403
    # a lista só traz usuários desta empresa (há usuários do Lab no banco, criados por outros testes)
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=1, email="de-fora@lab.com", papel="admin", email_confirmado=True))
        db.commit()
        id_fora = db.query(Usuario).filter_by(email="de-fora@lab.com").one().id
    emails = {u["email"] for u in adm.get("/api/usuarios").json()}
    assert emails == {"adm@conv.com", "op@conv.com"}
    assert adm.delete(f"/api/usuarios/{id_fora}", headers=_h(adm)).status_code == 404
