"""Login por e-mail, sessão no servidor, CSRF, papel leitura e bloqueio por tentativas."""
import hashlib
import os

from fastapi.testclient import TestClient

from app.core import auth, senhas
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Sessao, Usuario
from app.main import app


def _usuario(email, senha, papel="admin", confirmado=True, tenant_id=1):
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=tenant_id, email=email, senha_hash=senhas.hash_senha(senha), papel=papel,
                       email_confirmado=confirmado))
        db.commit()


def _logar(email, senha):
    c = TestClient(app)
    c.get("/api/auth/estado")  # recebe o cookie de CSRF
    r = c.post("/api/auth/login", json={"email": email, "senha": senha})
    return c, r


def _csrf(c):
    return {"x-csrf-token": c.cookies.get("os_csrf")}


def test_login_sessao_csrf(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("ana@lab.com", "senha-forte-12")
    assert TestClient(app).get("/api/vms").status_code == 401
    assert TestClient(app).get("/api/health").status_code == 200

    c, r = _logar("ANA@lab.com", "senha-forte-12")
    assert r.status_code == 200
    assert c.get("/api/vms").status_code == 200
    est = c.get("/api/auth/estado").json()
    assert est["email"] == "ana@lab.com" and est["empresa"]["slug"] == "lab"

    # escrita com sessão sem o header de CSRF é recusada
    assert c.post("/api/auth/sair-todos").status_code == 403
    assert c.post("/api/auth/logout", headers=_csrf(c)).status_code == 200
    assert c.get("/api/vms").status_code == 401  # sessão apagada no servidor, não só o cookie


def test_sessao_revogada_e_cookie_falso(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("bia@lab.com", "senha-forte-12")
    c, _ = _logar("bia@lab.com", "senha-forte-12")
    with SessionLocal() as db:
        db.query(Sessao).filter(Sessao.email == "bia@lab.com").delete()
        db.commit()
    assert c.get("/api/vms").status_code == 401
    assert TestClient(app, cookies={"os_sessao": "inventado"}).get("/api/vms").status_code == 401


def test_nao_confirmado_e_leitura(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("novo@lab.com", "senha-forte-12", confirmado=False)
    assert _logar("novo@lab.com", "senha-forte-12")[1].status_code == 403
    _usuario("ler@lab.com", "senha-forte-12", papel="leitura")
    c, _ = _logar("ler@lab.com", "senha-forte-12")
    assert c.get("/api/vms").status_code == 200
    assert c.post("/api/connections", json={}, headers=_csrf(c)).status_code == 403


def test_bloqueio_por_tentativas(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("cai@lab.com", "senha-forte-12")
    for _ in range(auth.MAX_FALHAS - 1):
        assert _logar("cai@lab.com", "errada-errada")[1].status_code == 401
    assert _logar("cai@lab.com", "errada-errada")[1].status_code == 429
    assert _logar("cai@lab.com", "senha-forte-12")[1].status_code == 429
    auth._falhas.clear()


def test_rehash_scrypt_no_login(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    sal = os.urandom(16)
    legado = auth._b64(sal) + "$" + auth._b64(hashlib.scrypt(b"senha-antiga-9", salt=sal, n=2**14, r=8, p=1))
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=1, email="admin", senha_hash=legado, papel="admin", email_confirmado=True))
        db.commit()
    assert _logar("admin", "senha-antiga-9")[1].status_code == 200
    with SessionLocal() as db:
        assert db.query(Usuario).filter_by(email="admin").one().senha_hash.startswith("$argon2id$")


def test_regras_sso():
    assert auth.permitido("Ana@Empresa.com.br", ["empresa.com.br"])
    assert not auth.permitido("ana@empresa.com.br.evil.com", ["empresa.com.br"])
    assert auth.verificar(auth.assinar({"u": "a"}, -1)) is None
