"""Login local, SSO OpenID Connect e configuração do SSO."""
import json
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import auth
from app.core.app_settings import apagar, gravar, ler
from app.core.db import get_db

router = APIRouter()
COOKIE_SSO = "os_sso"


def _https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def _cookie(resp: Response, request: Request, usuario: str, origem: str) -> None:
    resp.set_cookie(auth.COOKIE, auth.assinar({"u": usuario, "o": origem}), max_age=auth.DURACAO_S,
                    httponly=True, samesite="lax", secure=_https(request), path="/")


def usuario_atual(request: Request) -> dict:
    s = auth.verificar(request.cookies.get(auth.COOKIE))
    if not s:
        raise HTTPException(401, "faça login")
    return s


class Credenciais(BaseModel):
    usuario: str = Field(min_length=1, max_length=64)
    senha: str = Field(min_length=8, max_length=256)


@router.get("/estado")
def estado(request: Request, db: Session = Depends(get_db)):
    s = auth.verificar(request.cookies.get(auth.COOKIE))
    sso = ler(db, "sso") or {}
    return {"logado": bool(s), "usuario": s and s["u"], "origem": s and s["o"],
            "precisa_configurar": not auth.usuarios(db),
            "sso": {"ativo": bool(sso.get("ativo")), "nome": sso.get("nome_botao") or "Microsoft 365"}}


@router.post("/setup")
def setup(body: Credenciais, request: Request, response: Response, db: Session = Depends(get_db)):
    """Primeiro acesso: cria o administrador. Depois disso, fechado."""
    if auth.usuarios(db):
        raise HTTPException(409, "o administrador já foi criado")
    auth.salvar_usuario(db, body.usuario.strip(), body.senha)
    _cookie(response, request, body.usuario.strip(), "local")
    return {"ok": True}


@router.post("/login")
def login(body: Credenciais, request: Request, response: Response, db: Session = Depends(get_db)):
    if not auth.autenticar(db, body.usuario.strip(), body.senha):
        if auth.bloqueado(body.usuario.strip()):
            raise HTTPException(429, "muitas tentativas erradas; espere 15 minutos")
        raise HTTPException(401, "usuário ou senha inválidos")
    _cookie(response, request, body.usuario.strip(), "local")
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


class TrocaSenha(BaseModel):
    atual: str
    nova: str = Field(min_length=8, max_length=256)


@router.post("/senha")
def trocar_senha(body: TrocaSenha, s: dict = Depends(usuario_atual), db: Session = Depends(get_db)):
    if s["o"] != "local" or not auth.autenticar(db, s["u"], body.atual):
        raise HTTPException(400, "senha atual incorreta")
    auth.salvar_usuario(db, s["u"], body.nova)
    return {"ok": True}


# ---------- SSO (OpenID Connect, fluxo authorization code) ----------

def _issuer(cfg: dict) -> str:
    if cfg["provedor"] == "microsoft":
        return f"https://login.microsoftonline.com/{cfg['tenant']}/v2.0"
    return cfg["issuer"].rstrip("/")


def _descoberta(cfg: dict) -> dict:
    r = httpx.get(_issuer(cfg) + "/.well-known/openid-configuration", timeout=15)
    r.raise_for_status()
    return r.json()


def _base(request: Request, cfg: dict) -> str:
    if cfg.get("url_publica"):
        return cfg["url_publica"].rstrip("/")
    h = request.headers
    return f"{h.get('x-forwarded-proto', request.url.scheme)}://{h.get('x-forwarded-host', h.get('host'))}"


@router.get("/sso/login")
def sso_login(request: Request, db: Session = Depends(get_db)):
    cfg = ler(db, "sso")
    if not cfg or not cfg.get("ativo"):
        raise HTTPException(404, "SSO não configurado")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    url = _descoberta(cfg)["authorization_endpoint"] + "?" + urlencode({
        "client_id": cfg["client_id"], "response_type": "code", "scope": "openid email profile",
        "redirect_uri": _base(request, cfg) + "/api/auth/sso/callback", "state": state, "nonce": nonce,
        "response_mode": "query"})
    resp = RedirectResponse(url)
    resp.set_cookie(COOKIE_SSO, auth.assinar({"s": state, "n": nonce}, 600), max_age=600, httponly=True, samesite="lax",
                    secure=_https(request), path="/")
    return resp


def _erro(msg: str) -> RedirectResponse:
    return RedirectResponse("/login?" + urlencode({"erro": msg}))


@router.get("/sso/callback")
def sso_callback(request: Request, code: str = "", state: str = "", error_description: str = "",
                 db: Session = Depends(get_db)):
    cfg = ler(db, "sso") or {}
    pend = auth.verificar(request.cookies.get(COOKIE_SSO))
    if error_description:
        return _erro(error_description[:200])
    if not cfg.get("ativo") or not pend or not code or not secrets.compare_digest(state, pend["s"]):
        return _erro("sessão de login expirada; tente de novo")
    try:
        meta = _descoberta(cfg)
        r = httpx.post(meta["token_endpoint"], timeout=15, data={
            "grant_type": "authorization_code", "code": code, "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"], "redirect_uri": _base(request, cfg) + "/api/auth/sso/callback"})
        r.raise_for_status()
        # id_token recebido direto do token endpoint por TLS, autenticado com o client secret:
        # a OIDC Core (3.1.3.7) dispensa checar a assinatura nesse caso; conferimos aud, iss, nonce e exp.
        claims = json.loads(auth._unb64(r.json()["id_token"].split(".")[1]))
    except Exception as e:  # noqa: BLE001
        return _erro(f"falha no login: {e}"[:200])
    aud = claims.get("aud")
    if (cfg["client_id"] not in (aud if isinstance(aud, list) else [aud]) or claims.get("nonce") != pend["n"]
            or claims.get("exp", 0) < time.time()
            # Microsoft publica o issuer com {tenantid}; como o tenant é fixo (não "common"), isso prende o login ao diretório.
            or claims.get("iss", "").rstrip("/") != meta["issuer"].replace("{tenantid}", str(claims.get("tid"))).rstrip("/")):
        return _erro("token de login inválido")
    email = claims.get("email") or claims.get("preferred_username") or claims.get("upn") or ""
    if not auth.permitido(email, cfg.get("permitidos", [])):
        return _erro(f"{email or 'usuário'} não tem acesso a esta aplicação")
    resp = RedirectResponse("/dashboard")
    resp.delete_cookie(COOKIE_SSO, path="/")
    _cookie(resp, request, email, "sso")
    return resp


class SSOIn(BaseModel):
    provedor: str = Field(pattern="^(microsoft|oidc)$")
    tenant: str | None = None  # Microsoft: ID do diretório (tenant) ou domínio
    issuer: str | None = None  # OIDC genérico: URL do emissor
    client_id: str = Field(min_length=1)
    client_secret: str | None = None  # vazio = mantém o salvo
    permitidos: list[str] = Field(min_length=1)  # e-mails e/ou domínios
    url_publica: str | None = None
    nome_botao: str | None = None
    ativo: bool = True


def _sso_out(cfg: dict | None) -> dict:
    cfg = cfg or {}
    return {"configurado": bool(cfg), **{k: cfg.get(k) for k in ("provedor", "tenant", "issuer", "client_id", "permitidos",
                                                                 "url_publica", "nome_botao", "ativo")}}


@router.get("/sso", dependencies=[Depends(usuario_atual)])
def get_sso(db: Session = Depends(get_db)):
    return _sso_out(ler(db, "sso"))


@router.put("/sso", dependencies=[Depends(usuario_atual)])
def put_sso(body: SSOIn, db: Session = Depends(get_db)):
    atual = ler(db, "sso") or {}
    cfg = body.model_dump()
    cfg["client_secret"] = (body.client_secret or "").strip() or atual.get("client_secret")
    if not cfg["client_secret"]:
        raise HTTPException(400, "informe o client secret")
    if body.provedor == "microsoft" and not (body.tenant or "").strip():
        raise HTTPException(400, "informe o tenant (ID do diretório)")
    if body.provedor == "microsoft" and body.tenant.strip().lower() in ("common", "organizations", "consumers"):
        # Multi-tenant deixaria qualquer diretório do mundo afirmar o e-mail da sua empresa.
        raise HTTPException(400, "use o ID do diretório da empresa, não 'common'/'organizations'")
    if body.provedor == "oidc" and not (body.issuer or "").strip():
        raise HTTPException(400, "informe a URL do emissor (issuer)")
    try:
        _descoberta(cfg)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"não achei a configuração OpenID do provedor: {e}")
    gravar(db, "sso", cfg)
    return _sso_out(cfg)


@router.delete("/sso", status_code=204, dependencies=[Depends(usuario_atual)])
def delete_sso(db: Session = Depends(get_db)):
    apagar(db, "sso")
