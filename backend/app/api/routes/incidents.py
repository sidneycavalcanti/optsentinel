import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.alerts_ingest import registrar
from app.core.config import settings
from app.core.tenancy import usar_tenant
from app.core.db import get_db
from app.core.models import Incident, agora

router = APIRouter()


class WebhookIn(BaseModel):
    vm: str | None = Field(None, description="nome ou IP da VM")
    host: str | None = Field(None, description="nome do host, se o alerta for do host")
    severidade: str = "atencao"
    titulo: str = Field(min_length=1, max_length=255)
    descricao: str | None = None
    timestamp: datetime | None = None
    origem: str = Field("webhook_generico", max_length=32)
    id_externo: str | None = Field(None, max_length=128, description="id do evento na origem; repetir com resolvido=true fecha o incidente")
    resolvido: bool = False

    @model_validator(mode="after")
    def _alvo(self):
        if not (self.vm or self.host):
            raise ValueError("informe 'vm' ou 'host'")
        return self


@router.post("/webhook", status_code=201)
def webhook(body: WebhookIn, x_webhook_token: str | None = Header(None), db: Session = Depends(get_db)):
    if not settings.webhook_token or not secrets.compare_digest(x_webhook_token or "", settings.webhook_token):
        raise HTTPException(401, "token do webhook inválido ou WEBHOOK_TOKEN não configurado")
    quando = body.timestamp or agora()
    # ponytail: WEBHOOK_TOKEN global cai no Lab; o coletor (plano 2) traz token por empresa
    with usar_tenant(settings.tenant_webhook):
        inc = registrar(
            db, origem=body.origem, alvos=[body.vm or "", body.host or ""], severidade=body.severidade,
            titulo=body.titulo, descricao=body.descricao, external_id=body.id_externo,
            aberto_em=None if body.resolvido else quando, resolvido_em=quando if body.resolvido else None,
        )
        db.commit()
    return {"id": inc.id, "vm_id": inc.vm_id, "host_id": inc.host_id, "associado": bool(inc.vm_id or inc.host_id)}


@router.get("")
def listar(vm_id: int | None = None, horas: int = 24 * 7, db: Session = Depends(get_db)):
    q = select(Incident).where(Incident.aberto_em > agora() - timedelta(hours=horas)).order_by(Incident.aberto_em.desc())
    if vm_id is not None:
        q = q.where(Incident.vm_id == vm_id)
    return [
        {k: getattr(i, k) for k in ("id", "vm_id", "host_id", "origem", "alvo", "severidade", "titulo",
                                     "descricao", "aberto_em", "resolvido_em")}
        for i in db.scalars(q.limit(500))
    ]
