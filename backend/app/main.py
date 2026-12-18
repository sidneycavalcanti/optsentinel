"""Ponto de entrada da API. Ver CLAUDE.md para o plano de implementação por fases."""
import logging
import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.routes import auth as auth_routes, cadastro, capacity, google, usuarios, ia, connections, incidents, recomendacoes, settings as settings_routes, vms
from app.core import sessoes
from app.core.db import SessionLocal
from app.core.tenancy import usar_tenant
from app.core.config import settings
from app.core.scheduler import start_scheduler

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    sched = start_scheduler() if settings.scheduler_enabled else None
    yield
    if sched:
        sched.shutdown(wait=False)


app = FastAPI(title="Optsentinel API", version="0.1.0", lifespan=lifespan)


# Rotas abertas sem login. O webhook tem token próprio (X-Webhook-Token).
PUBLICAS = {"/api/health", "/api/auth/estado", "/api/auth/login", "/api/auth/logout",
            "/api/auth/sso/login", "/api/auth/sso/callback", "/api/auth/google/login", "/api/auth/google/callback",
            "/api/cadastro", "/api/cadastro/confirmar", "/api/cadastro/convite", "/api/cadastro/google",
            "/api/incidents/webhook"}
SEGUROS = {"GET", "HEAD", "OPTIONS"}
# o papel "leitura" só escreve nestas rotas (a própria sessão/senha)
LEITURA_PODE = {"/api/auth/logout", "/api/auth/sair-todos", "/api/auth/senha"}


def _carregar_sessao(token: str | None):
    with SessionLocal() as db:
        s = sessoes.ler(db, token)
        if s:
            db.expunge(s)
        return s


@app.middleware("http")
async def contexto(request: Request, call_next):
    p = request.url.path.rstrip("/")
    if not p.startswith("/api"):
        return await call_next(request)
    if not settings.auth_enabled:
        request.state.sessao = None
        with usar_tenant(settings.tenant_sem_auth):
            return await call_next(request)

    token = sessoes.token_do_request(request)
    s = await run_in_threadpool(_carregar_sessao, token) if token else None
    request.state.sessao = s
    # CSRF (double-submit): toda escrita feita com cookie de sessão precisa repetir o cookie os_csrf no header
    if token and request.method not in SEGUROS:
        c, h = request.cookies.get(sessoes.CSRF_COOKIE), request.headers.get(sessoes.CSRF_HEADER)
        if not c or not h or not secrets.compare_digest(c, h):
            return JSONResponse({"detail": "token CSRF ausente ou inválido"}, status_code=403)
    if p not in PUBLICAS and not s:
        return JSONResponse({"detail": "faça login"}, status_code=401)
    if s and s.papel == "leitura" and request.method not in SEGUROS and p not in LEITURA_PODE:
        return JSONResponse({"detail": "seu usuário é só de leitura"}, status_code=403)
    if s and s.tenant_id:
        with usar_tenant(s.tenant_id):
            return await call_next(request)
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(auth_routes.router, prefix="/api/auth")
app.include_router(cadastro.router, prefix="/api/cadastro")
app.include_router(usuarios.router, prefix="/api/usuarios")
app.include_router(google.router, prefix="/api")
app.include_router(connections.router, prefix="/api/connections")
app.include_router(vms.router, prefix="/api/vms")
app.include_router(incidents.router, prefix="/api/incidents")
app.include_router(settings_routes.router, prefix="/api/settings")
app.include_router(capacity.router, prefix="/api/capacity")
app.include_router(ia.router, prefix="/api/ia")
app.include_router(recomendacoes.router, prefix="/api/recommendations")
