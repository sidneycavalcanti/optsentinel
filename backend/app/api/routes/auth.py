"""Login local, SSO OpenID Connect e configuração do SSO."""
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

from app.api.deps import exige_admin, sessao_atual
from app.core import auth, senhas, sessoes
from app.core.config import settings
from app.core.models import Tenant, Usuario
from app.core.tenancy import usar_tenant
from app.core.app_settings import apagar, gravar, ler
from app.core.db import get_db

router = APIRouter()
COOKIE_SSO = "os_sso"


class Credenciais(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    senha: str = Field(min_length=1, max_length=256)


def _ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()


def _empresa(db: Session, tenant_id: int | None) -> dict | None:
    t = db.get(Tenant, tenant_id) if tenant_id else None
    return t and {"nome": t.nome, "slug": t.slug, "estado": t.estado,
                  "trial_ate": t.trial_ate and sessoes._utc(t.trial_ate).isoformat()}


@router.get("/estado")
def estado(request: Request, response: Response, empresa: str | None = None, db: Session = Depends(get_db)):
    sessoes.garantir_csrf(response, request)
    s = request.state.sessao
    sso = {"ativo": False, "nome": "Microsoft 365"}
    if empresa and (t := db.query(Tenant).filter_by(slug=empresa).one_or_none()):
        with usar_tenant(t.id):
            cfg = ler(db, "sso") or {}
        sso = {"ativo": bool(cfg.get("ativo")), "nome": cfg.get("nome_botao") or "Microsoft 365"}
    return {"logado": bool(s), "email": s and s.email, "papel": s and s.papel, "origem": s and s.origem,
            "empresa": s and _empresa(db, s.tenant_id), "sso": sso,
            "google": bool(settings.google_client_id), "cadastro_aberto": True}


def entrar(db: Session, request: Request, response: Response, u: Usuario, origem: str) -> None:
    token = sessoes.criar(db, email=u.email, papel=u.papel, origem=origem, tenant_id=u.tenant_id,
                          usuario_id=u.id, ip=_ip(request))
    sessoes.gravar_cookies(response, request, token)


@router.post("/login")
def login(body: Credenciais, request: Request, response: Response, db: Session = Depends(get_db)):
    email, ip = body.email.strip().lower(), _ip(request)
    if auth.bloqueado("u:" + email) or auth.bloqueado("ip:" + ip, auth.MAX_FALHAS_IP):
        raise HTTPException(429, "muitas tentativas erradas; espere 15 minutos")
    u = db.query(Usuario).filter_by(email=email).one_or_none()
    if not u or not u.senha_hash or not senhas.confere_senha(body.senha, u.senha_hash):
        auth.registrar_falha("u:" + email)
        auth.registrar_falha("ip:" + ip)
        if auth.bloqueado("u:" + email):
            raise HTTPException(429, "muitas tentativas erradas; espere 15 minutos")
        raise HTTPException(401, "e-mail ou senha inválidos")
    if not u.email_confirmado:
        raise HTTPException(403, "confirme seu e-mail pelo link que enviamos")
    auth.limpar_falhas("u:" + email)
    if senhas.precisa_rehash(u.senha_hash):
        u.senha_hash = senhas.hash_senha(body.senha)
        db.commit()
    entrar(db, request, response, u, "local")
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    sessoes.revogar(db, sessoes.token_do_request(request))
    sessoes.apagar_cookies(response)
    return {"ok": True}


@router.post("/sair-todos")
def sair_todos(request: Request, response: Response, s=Depends(sessao_atual), db: Session = Depends(get_db)):
    if s.usuario_id:
        sessoes.revogar_usuario(db, s.usuario_id)
    else:
        sessoes.revogar(db, sessoes.token_do_request(request))
    sessoes.apagar_cookies(response)
    return {"ok": True}


class TrocaSenha(BaseModel):
    atual: str
    nova: str = Field(max_length=256)


@router.post("/senha")
def trocar_senha(body: TrocaSenha, request: Request, response: Response, s=Depends(sessao_atual),
                 db: Session = Depends(get_db)):
    u = db.get(Usuario, s.usuario_id) if s.usuario_id else None
    if not u or not u.senha_hash or not senhas.confere_senha(body.atual, u.senha_hash):
        raise HTTPException(400, "senha atual incorreta")
    if erro := senhas.problema_senha_nova(body.nova):
        raise HTTPException(400, erro)
    u.senha_hash = senhas.hash_senha(body.nova)
    db.commit()
    sessoes.revogar_usuario(db, u.id)  # derruba as outras sessões e emite uma nova para esta
    entrar(db, request, response, u, s.origem)
    return {"ok": True}


# ---------- SSO (OpenID Connect, fluxo authorization code) ----------

def _pkce() -> tuple[str, str]:
    v = secrets.token_urlsafe(48)
    return v, auth._b64(hashlib.sha256(v.encode()).digest())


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
def sso_login(request: Request, empresa: str, db: Session = Depends(get_db)):
    t = db.query(Tenant).filter_by(slug=empresa).one_or_none()
    if not t:
        raise HTTPException(404, "empresa não encontrada")
    with usar_tenant(t.id):
        cfg = ler(db, "sso")
    if not cfg or not cfg.get("ativo"):
        raise HTTPException(404, "SSO não configurado")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = _pkce()
    url = _descoberta(cfg)["authorization_endpoint"] + "?" + urlencode({
        "client_id": cfg["client_id"], "response_type": "code", "scope": "openid email profile",
        "redirect_uri": _base(request, cfg) + "/api/auth/sso/callback", "state": state, "nonce": nonce,
        "response_mode": "query", "code_challenge": challenge, "code_challenge_method": "S256"})
    resp = RedirectResponse(url)
    resp.set_cookie(COOKIE_SSO, auth.assinar({"s": state, "n": nonce, "v": verifier, "t": t.id}, 600), max_age=600,
                    httponly=True, samesite="lax", secure=sessoes.https(request), path="/")
    return resp


def _erro(msg: str) -> RedirectResponse:
    return RedirectResponse("/login?" + urlencode({"erro": msg}))


@router.get("/sso/callback")
def sso_callback(request: Request, code: str = "", state: str = "", error_description: str = "",
                 db: Session = Depends(get_db)):
    pend = auth.verificar(request.cookies.get(COOKIE_SSO))
    if error_description:
        return _erro(error_description[:200])
    if not pend or not code or not secrets.compare_digest(state, pend["s"]):
        return _erro("sessão de login expirada; tente de novo")
    with usar_tenant(pend["t"]):
        cfg = ler(db, "sso") or {}
    if not cfg.get("ativo"):
        return _erro("SSO desta empresa está desligado")
    try:
        meta = _descoberta(cfg)
        r = httpx.post(meta["token_endpoint"], timeout=15, data={
            "grant_type": "authorization_code", "code": code, "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"], "redirect_uri": _base(request, cfg) + "/api/auth/sso/callback",
            "code_verifier": pend["v"]})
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
    token = sessoes.criar(db, email=email.lower(), papel="admin", origem="sso", tenant_id=pend["t"], ip=_ip(request))
    sessoes.gravar_cookies(resp, request, token)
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


@router.get("/sso", dependencies=[Depends(exige_admin)])
def get_sso(db: Session = Depends(get_db)):
    return _sso_out(ler(db, "sso"))


@router.put("/sso", dependencies=[Depends(exige_admin)])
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


@router.delete("/sso", status_code=204, dependencies=[Depends(exige_admin)])
def delete_sso(db: Session = Depends(get_db)):
    apagar(db, "sso")
