"""Configurações salvas pela interface (tabela app_settings, valor criptografado)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt_json, encrypt_json
from app.core.models import AppSetting


def _row(db: Session, chave: str) -> AppSetting | None:
    return db.scalar(select(AppSetting).where(AppSetting.chave == chave))


def ler(db: Session, chave: str) -> dict | None:
    row = _row(db, chave)
    return decrypt_json(row.valor_criptografado, f"setting:{chave}") if row else None


def gravar(db: Session, chave: str, valor: dict) -> None:
    row = _row(db, chave)
    if row:
        row.valor_criptografado = encrypt_json(valor, f"setting:{chave}")
    else:
        db.add(AppSetting(chave=chave, valor_criptografado=encrypt_json(valor, f"setting:{chave}")))
    db.commit()


def apagar(db: Session, chave: str) -> None:
    if row := _row(db, chave):
        db.delete(row)
        db.commit()


def zabbix_config(db: Session) -> dict | None:
    """O que foi salvo na interface vale; senão, as variáveis ZABBIX_* do .env."""
    cfg = ler(db, "zabbix")
    if cfg:
        return {**cfg, "origem": "interface"}
    if settings.zabbix_url and settings.zabbix_token:
        return {"url": settings.zabbix_url, "token": settings.zabbix_token,
                "verificar_ssl": settings.zabbix_verificar_ssl, "ativo": True, "origem": "env"}
    return None
