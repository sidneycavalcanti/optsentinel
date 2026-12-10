"""Configurações editáveis pela interface. Segredos nunca voltam na resposta."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.app_settings import apagar, gravar, ler, zabbix_config
from app.core.db import get_db
from app.core.scheduler import sync_zabbix_config
from app.core.zabbix_client import ZabbixClient

router = APIRouter()


class ZabbixIn(BaseModel):
    url: str = Field(min_length=1, max_length=500)
    token: str | None = None  # vazio = mantém o token já salvo
    verificar_ssl: bool = True
    ativo: bool = True
    mapa: dict[str, str] = {}  # host do Zabbix -> nome da VM/host aqui, quando os nomes diferem


def _zabbix_out(db: Session) -> dict:
    cfg = zabbix_config(db) or {}
    return {
        "configurado": bool(cfg),
        "origem": cfg.get("origem"),  # "interface" | "env" | None
        "url": cfg.get("url"),
        "verificar_ssl": cfg.get("verificar_ssl", True),
        "ativo": cfg.get("ativo", True),
        "mapa": cfg.get("mapa", {}),
        "status": ler(db, "zabbix_status"),
    }


@router.get("/zabbix")
def get_zabbix(db: Session = Depends(get_db)):
    return _zabbix_out(db)


@router.put("/zabbix")
def put_zabbix(body: ZabbixIn, db: Session = Depends(get_db)):
    url = body.url.strip()
    if "://" not in url:
        url = "https://" + url
    token = (body.token or "").strip() or (zabbix_config(db) or {}).get("token")
    if not token:
        raise HTTPException(400, "informe o token de API do Zabbix")
    cfg = {"url": url, "token": token, "verificar_ssl": body.verificar_ssl, "ativo": body.ativo,
           "mapa": {k.strip().lower(): v.strip() for k, v in body.mapa.items() if k.strip() and v.strip()}}
    try:
        versao = ZabbixClient(url, token, body.verificar_ssl).testar()
    except Exception as e:
        raise HTTPException(400, f"falha ao conectar no Zabbix: {e}")
    gravar(db, "zabbix", cfg)
    if body.ativo:
        sync_zabbix_config(db, cfg)
    return {**_zabbix_out(db), "versao": versao}


@router.post("/zabbix/sync")
def sync_zabbix_agora(db: Session = Depends(get_db)):
    cfg = zabbix_config(db)
    if not cfg:
        raise HTTPException(404, "Zabbix não configurado")
    sync_zabbix_config(db, cfg)
    return _zabbix_out(db)


@router.delete("/zabbix", status_code=204)
def delete_zabbix(db: Session = Depends(get_db)):
    apagar(db, "zabbix")
    apagar(db, "zabbix_status")
