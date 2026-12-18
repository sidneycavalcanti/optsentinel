import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.api.routes import google
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Usuario
from app.main import app


def _jwt(claims):
    def b(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{b({'alg': 'RS256'})}.{b(claims)}.assinatura"


def _fluxo(monkeypatch, email, sub, verificado=True, nonce_errado=False):
    monkeypatch.setattr(settings, "google_client_id", "cid")
    monkeypatch.setattr(settings, "google_client_secret", "csec")
    c = TestClient(app, follow_redirects=False)
    r = c.get("/api/auth/google/login")
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["client_id"] == ["cid"]
    enviado = {}

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"id_token": _jwt({"iss": "https://accounts.google.com", "aud": "cid", "sub": sub, "email": email,
                                      "email_verified": verificado, "exp": time.time() + 300,
                                      "nonce": "x" if nonce_errado else q["nonce"][0], "name": "Fulano"})}

    def post(url, data=None, **kw):
        enviado.update(data)
        return Resp()

    monkeypatch.setattr(google.httpx, "post", post)
    r = c.get(f"/api/auth/google/callback?code=abc&state={q['state'][0]}")
    # o verifier enviado corresponde ao challenge da ida
    desafio = base64.urlsafe_b64encode(hashlib.sha256(enviado["code_verifier"].encode()).digest()).decode().rstrip("=")
    assert desafio == q["code_challenge"][0]
    return c, r


def test_google_cadastra_empresa_nova(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    c, r = _fluxo(monkeypatch, "g@novo.com", "sub-1")
    assert r.status_code in (302, 307) and r.headers["location"].endswith("/cadastro/empresa")
    c.get("/api/auth/estado")
    r = c.post("/api/cadastro/google", json={"empresa": "Novo SA"}, headers={"x-csrf-token": c.cookies.get("os_csrf")})
    assert r.status_code == 200
    est = c.get("/api/auth/estado").json()
    assert est["empresa"]["nome"] == "Novo SA" and est["origem"] == "google"
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email="g@novo.com").one()
        assert u.google_sub == "sub-1" and u.email_confirmado and u.senha_hash is None


def test_google_login_existente(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=1, email="ja@lab.com", papel="admin", email_confirmado=True))
        db.commit()
    c, r = _fluxo(monkeypatch, "ja@lab.com", "sub-2")
    assert r.headers["location"].endswith("/dashboard")
    assert c.get("/api/auth/estado").json()["empresa"]["slug"] == "lab"


def test_google_recusa_email_nao_verificado_e_nonce(monkeypatch):
    _, r = _fluxo(monkeypatch, "x@x.com", "sub-3", verificado=False)
    assert "/login?erro=" in r.headers["location"]
    _, r = _fluxo(monkeypatch, "x@x.com", "sub-3", nonce_errado=True)
    assert "/login?erro=" in r.headers["location"]
