from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.connectors import CONNECTORS
from app.core.crypto import encrypt_json
from app.core.db import get_db
from app.core.models import HypervisorConnection
from app.core.scheduler import build_connector, sync_connection

router = APIRouter()


class ConnectionIn(BaseModel):
    tipo: Literal["vmware", "proxmox", "hyperv"]
    nome: str = Field(min_length=1, max_length=128)
    host: str = Field(min_length=1, max_length=255)
    porta: int = Field(443, ge=1, le=65535)
    usuario: str = Field(min_length=1)
    senha: str = Field(min_length=1)
    verificar_ssl: bool = True
    site: str | None = Field(None, max_length=128)

    @model_validator(mode="after")
    def _normaliza(self):
        # aceita o que se cola do navegador: "https://10.0.0.5:8006/" -> host "10.0.0.5", porta 8006
        h = self.host.strip().split("://", 1)[-1].split("/", 1)[0]
        if ":" in h and h.rsplit(":", 1)[1].isdigit():
            h, p = h.rsplit(":", 1)
            self.porta = int(p)
        self.host = h
        # Proxmox exige realm: "root" -> "root@pam"
        if self.tipo == "proxmox" and "@" not in self.usuario:
            self.usuario = self.usuario.strip() + "@pam"
        return self


class ConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tipo: str
    nome: str
    host: str
    porta: int
    verificar_ssl: bool
    site: str | None
    ativo: bool
    ultima_sincronizacao: datetime | None
    ultimo_erro: str | None
    criado_em: datetime


def _get(db: Session, id: int) -> HypervisorConnection:
    conn = db.get(HypervisorConnection, id)
    if conn is None:
        raise HTTPException(404, "conexão não encontrada")
    return conn


@router.get("", response_model=list[ConnectionOut])
def listar(db: Session = Depends(get_db)):
    return db.scalars(select(HypervisorConnection).order_by(HypervisorConnection.id)).all()


@router.post("", response_model=ConnectionOut, status_code=201)
def criar(body: ConnectionIn, db: Session = Depends(get_db)):
    # Testa antes de salvar: nunca guarda conexão que não autentica.
    connector = CONNECTORS[body.tipo](body.host, body.porta, body.usuario, body.senha, body.verificar_ssl)
    try:
        connector.test_connection()
    except Exception as e:
        raise HTTPException(400, f"falha ao conectar: {str(e) or e.__class__.__name__}")
    finally:
        connector.close()

    conn = HypervisorConnection(
        **body.model_dump(exclude={"usuario", "senha"}),
        credenciais_criptografadas=encrypt_json({"usuario": body.usuario, "senha": body.senha}),
    )
    db.add(conn)
    db.commit()
    return conn


@router.post("/{id}/sync", response_model=ConnectionOut)
def sincronizar(id: int, db: Session = Depends(get_db)):
    conn = _get(db, id)
    sync_connection(db, conn, build_connector(conn))
    return conn


@router.delete("/{id}", status_code=204)
def remover(id: int, db: Session = Depends(get_db)):
    _get(db, id)
    db.execute(delete(HypervisorConnection).where(HypervisorConnection.id == id))
    db.commit()
