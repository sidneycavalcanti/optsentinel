"""Ponto de entrada da API. Ver CLAUDE.md para o plano de implementação por fases."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes import auth as auth_routes, capacity, ia, connections, incidents, recomendacoes, settings as settings_routes, vms
from app.core import auth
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
PUBLICAS = {"/api/health", "/api/auth/estado", "/api/auth/setup", "/api/auth/login", "/api/auth/logout",
            "/api/auth/sso/login", "/api/auth/sso/callback", "/api/incidents/webhook"}


@app.middleware("http")
async def exige_login(request: Request, call_next):
    p = request.url.path.rstrip("/")
    if settings.auth_enabled and p.startswith("/api") and p not in PUBLICAS \
            and not auth.verificar(request.cookies.get(auth.COOKIE)):
        return JSONResponse({"detail": "faça login"}, status_code=401)
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(auth_routes.router, prefix="/api/auth")
app.include_router(connections.router, prefix="/api/connections")
app.include_router(vms.router, prefix="/api/vms")
app.include_router(incidents.router, prefix="/api/incidents")
app.include_router(settings_routes.router, prefix="/api/settings")
app.include_router(capacity.router, prefix="/api/capacity")
app.include_router(ia.router, prefix="/api/ia")
app.include_router(recomendacoes.router, prefix="/api/recommendations")
