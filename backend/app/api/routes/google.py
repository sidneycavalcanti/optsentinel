"""Entrar/cadastrar com Google: OpenID Connect, authorization code + PKCE (S256), state e nonce.

O id_token vem direto do token endpoint por TLS, autenticado com o client secret (OIDC Core 3.1.3.7):
conferimos iss, aud, exp, nonce e email_verified.
"""
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes.auth import entrar
from app.core import auth, contas, sessoes
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Usuario

router = APIRouter()
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EMISSORES = {"https://accounts.google.com", "accounts.google.com"}
COOKIE_IDA, COOKIE_NOVO = "os_google", "os_google_novo"


def pkce() -> tuple[str, str]:
    v = secrets.token_urlsafe(48)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().rstrip("=")


def _redirect_uri() -> str:
    return settings.public_url.rstrip("/") + "/api/auth/google/callback"


def _erro(msg: str) -> RedirectResponse:
    return RedirectResponse("/login?" + urlencode({"erro": msg}))


@router.get("/auth/google/login")
def google_login(request: Request, convite: str | None = None):
    if not settings.google_client_id:
        raise HTTPException(404, "login com Google não configurado")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = pkce()
    url = AUTH_URL + "?" + urlencode({
        "client_id": settings.google_client_id, "redirect_uri": _redirect_uri(), "response_type": "code",
        "scope": "openid email profile", "state": state, "nonce": nonce, "code_challenge": challenge,
        "code_challenge_method": "S256", "prompt": "select_account"})
    resp = RedirectResponse(url)
    resp.set_cookie(COOKIE_IDA, auth.assinar({"s": state, "n": nonce, "v": verifier, "c": convite}, 600), max_age=600,
                    httponly=True, samesite="lax", secure=sessoes.https(request), path="/")
    return resp


@router.get("/auth/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    ida = auth.verificar(request.cookies.get(COOKIE_IDA))
    if error:
        return _erro("login com Google cancelado")
    if not ida or not code or not secrets.compare_digest(state, ida["s"]):
        return _erro("sessão de login expirada; tente de novo")
    try:
        r = httpx.post(TOKEN_URL, timeout=15, data={
            "grant_type": "authorization_code", "code": code, "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret, "redirect_uri": _redirect_uri(),
            "code_verifier": ida["v"]})
        r.raise_for_status()
        c = json.loads(auth._unb64(r.json()["id_token"].split(".")[1]))
    except Exception:  # noqa: BLE001
        return _erro("falha ao falar com o Google")
    if (c.get("iss") not in EMISSORES or c.get("aud") != settings.google_client_id or c.get("exp", 0) < time.time()
            or c.get("nonce") != ida["n"] or c.get("email_verified") is not True or not c.get("email")):
        return _erro("login do Google inválido ou e-mail não verificado")
    em, sub = contas.normalizar_email(c["email"]), str(c["sub"])

    if ida.get("c"):  # aceitando convite com a conta Google
        t = contas.consumir_token(db, "convite", ida["c"])
        if not t or t.email != em:
            return _erro("convite inválido ou para outro e-mail")
        if db.query(Usuario).filter_by(email=em).first():
            return _erro("esse e-mail já tem conta")
        u = contas.criar_usuario(db, tenant_id=t.tenant_id, email=em, papel=t.papel or "leitura", google_sub=sub,
                                 confirmado=True, nome=c.get("name"))
        db.commit()
        resp = RedirectResponse("/dashboard")
        entrar(db, request, resp, u, "google")
        resp.delete_cookie(COOKIE_IDA, path="/")
        return resp

    u = db.query(Usuario).filter((Usuario.google_sub == sub) | (Usuario.email == em)).first()
    if u:
        if u.google_sub and u.google_sub != sub:
            return _erro("esse e-mail está ligado a outra conta Google")
        u.google_sub, u.email_confirmado = sub, True
        db.commit()
        resp = RedirectResponse("/dashboard")
        entrar(db, request, resp, u, "google")
    else:
        resp = RedirectResponse("/cadastro/empresa")
        resp.set_cookie(COOKIE_NOVO, auth.assinar({"e": em, "s": sub, "n": c.get("name")}, 1800), max_age=1800,
                        httponly=True, samesite="lax", secure=sessoes.https(request), path="/")
    resp.delete_cookie(COOKIE_IDA, path="/")
    return resp


class EmpresaIn(BaseModel):
    empresa: str = Field(min_length=2, max_length=160)


@router.post("/cadastro/google")
def cadastro_google(body: EmpresaIn, request: Request, response: Response, db: Session = Depends(get_db)):
    p = auth.verificar(request.cookies.get(COOKIE_NOVO))
    if not p:
        raise HTTPException(400, "entre com o Google de novo")
    if db.query(Usuario).filter((Usuario.email == p["e"]) | (Usuario.google_sub == p["s"])).first():
        raise HTTPException(409, "essa conta Google já tem cadastro; faça login")
    t = contas.criar_tenant(db, body.empresa)
    u = contas.criar_usuario(db, tenant_id=t.id, email=p["e"], papel="admin", google_sub=p["s"], confirmado=True,
                             nome=p.get("n"))
    db.commit()
    entrar(db, request, response, u, "google")
    response.delete_cookie(COOKIE_NOVO, path="/")
    return {"ok": True}
