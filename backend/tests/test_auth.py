"""Login local, proteção das rotas e regras do SSO."""
from fastapi.testclient import TestClient

from app.core import auth
from app.core.config import settings
from app.main import app


def test_login_protege_api(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    c = TestClient(app)
    assert c.get("/api/vms").status_code == 401
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/auth/estado").json()["precisa_configurar"] is True
    assert c.post("/api/auth/setup", json={"usuario": "admin", "senha": "curta"}).status_code == 422
    assert c.post("/api/auth/setup", json={"usuario": "admin", "senha": "senha-forte-1"}).status_code == 200
    assert c.get("/api/vms").status_code == 200  # cookie da sessão já veio no setup
    assert TestClient(app).post("/api/auth/setup", json={"usuario": "x", "senha": "outra-senha"}).status_code == 409

    novo = TestClient(app)
    assert novo.post("/api/auth/login", json={"usuario": "admin", "senha": "errada-123"}).status_code == 401
    assert novo.post("/api/auth/login", json={"usuario": "admin", "senha": "senha-forte-1"}).status_code == 200
    assert novo.get("/api/auth/estado").json()["usuario"] == "admin"
    novo.post("/api/auth/logout")
    assert novo.get("/api/vms").status_code == 401

    for _ in range(auth.MAX_FALHAS - 1):
        novo.post("/api/auth/login", json={"usuario": "admin", "senha": "errada-123"})
    # 5ª falha bloqueia; depois nem a senha certa entra até passar o bloqueio
    assert novo.post("/api/auth/login", json={"usuario": "admin", "senha": "errada-123"}).status_code == 429
    assert novo.post("/api/auth/login", json={"usuario": "admin", "senha": "senha-forte-1"}).status_code == 429
    auth._falhas.clear()

    falso = TestClient(app, cookies={auth.COOKIE: auth.assinar({"u": "admin", "o": "local"})[:-3] + "AAA"})
    assert falso.get("/api/vms").status_code == 401  # assinatura adulterada


def test_regras_sso():
    assert auth.permitido("Ana@Empresa.com.br", ["empresa.com.br"])
    assert auth.permitido("ana@empresa.com.br", ["@empresa.com.br"])
    assert auth.permitido("bob@x.com", ["ana@empresa.com.br", "bob@x.com"])
    assert not auth.permitido("ana@empresa.com.br.evil.com", ["empresa.com.br"])
    assert not auth.permitido("ana@outra.com", [])
    assert auth.verificar(auth.assinar({"u": "a"}, -1)) is None  # expirado
