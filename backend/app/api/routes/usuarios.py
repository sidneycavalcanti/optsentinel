"""Usuários da empresa (só admin). Usuario não tem TenantMixin: o filtro por tenant aqui é explícito."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import exige_admin
from app.core import contas, email, sessoes
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Tenant, Usuario

router = APIRouter()
PAPEIS = "^(admin|leitura)$"


def _out(u: Usuario) -> dict:
    return {"id": u.id, "email": u.email, "nome": u.nome, "papel": u.papel, "google": bool(u.google_sub),
            "criado_em": u.criado_em.isoformat()}


def _do_tenant(db: Session, s, uid: int) -> Usuario:
    u = db.get(Usuario, uid)
    if not u or u.tenant_id != s.tenant_id:
        raise HTTPException(404, "usuário não encontrado")
    return u


@router.get("")
def listar(s=Depends(exige_admin), db: Session = Depends(get_db)):
    return [_out(u) for u in db.query(Usuario).filter_by(tenant_id=s.tenant_id).order_by(Usuario.email)]


class ConviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    papel: str = Field(pattern=PAPEIS)


@router.post("/convites")
def convidar(body: ConviteIn, s=Depends(exige_admin), db: Session = Depends(get_db)):
    em = contas.normalizar_email(body.email)
    if db.query(Usuario).filter_by(email=em).first():
        raise HTTPException(409, "esse e-mail já tem conta")
    tok = contas.emitir_token(db, tipo="convite", tenant_id=s.tenant_id, email=em, papel=body.papel, horas=72)
    empresa = db.get(Tenant, s.tenant_id).nome
    email.enviar(em, f"Convite para {empresa} no OptSentinel",
                 f"{s.email} convidou você para {empresa}.\nAceite em: {settings.public_url}/convite?token={tok} \n"
                 "O convite vale por 72 horas.")
    return {"ok": True}


class PapelIn(BaseModel):
    papel: str = Field(pattern=PAPEIS)


@router.patch("/{uid}")
def mudar_papel(uid: int, body: PapelIn, s=Depends(exige_admin), db: Session = Depends(get_db)):
    u = _do_tenant(db, s, uid)
    if u.id == s.usuario_id:
        raise HTTPException(400, "você não pode mudar o seu próprio papel")
    u.papel = body.papel
    db.commit()
    sessoes.revogar_usuario(db, u.id)  # o papel novo vale no próximo login
    return _out(u)


@router.delete("/{uid}", status_code=204)
def remover(uid: int, s=Depends(exige_admin), db: Session = Depends(get_db)):
    u = _do_tenant(db, s, uid)
    if u.id == s.usuario_id:
        raise HTTPException(400, "você não pode remover a si mesmo")
    db.delete(u)
    db.commit()
