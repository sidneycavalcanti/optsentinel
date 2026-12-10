"""Ponto de entrada da API. Ver CLAUDE.md para o plano de implementação por fases."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import capacity, connections, incidents, settings as settings_routes, vms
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


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(connections.router, prefix="/api/connections")
app.include_router(vms.router, prefix="/api/vms")
app.include_router(incidents.router, prefix="/api/incidents")
app.include_router(settings_routes.router, prefix="/api/settings")
app.include_router(capacity.router, prefix="/api/capacity")
# TODO (Fase 3): chat router em /api/chat
