"""Cadastro self-service por e-mail, confirmação e aceite de convite."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes.auth import entrar
from app.core import contas, email, senhas
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Tenant, Usuario

router = APIRouter()


class CadastroIn(BaseModel):
    empresa: str = Field(min_length=2, max_length=160)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    senha: str = Field(max_length=256)


@router.post("")
def cadastrar(body: CadastroIn, db: Session = Depends(get_db)):
    if erro := senhas.problema_senha_nova(body.senha):
        raise HTTPException(400, erro)
    em = contas.normalizar_email(body.email)
    resposta = {"ok": True, "mensagem": "Enviamos um link de confirmação para o seu e-mail."}
    if db.query(Usuario).filter_by(email=em).first():
        # mesma resposta para não revelar quem tem conta; o dono do e-mail é avisado
        email.enviar(em, "OptSentinel: você já tem conta",
                     f"Alguém tentou criar uma conta com este e-mail, mas você já tem conta. Entre em {settings.public_url}/login")
        return resposta
    t = contas.criar_tenant(db, body.empresa)
    u = contas.criar_usuario(db, tenant_id=t.id, email=em, papel="admin", senha=body.senha)
    tok = contas.emitir_token(db, tipo="confirmar", tenant_id=t.id, email=em, usuario_id=u.id, horas=24)
    email.enviar(em, "OptSentinel: confirme seu e-mail",
                 f"Confirme seu e-mail para começar o teste de {settings.trial_dias} dias:\n"
                 f"{settings.public_url}/confirmar?token={tok} \n\nO link vale por 24 horas.")
    return resposta


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=128)


@router.post("/confirmar")
def confirmar(body: TokenIn, request: Request, response: Response, db: Session = Depends(get_db)):
    t = contas.consumir_token(db, "confirmar", body.token)
    u = t and db.get(Usuario, t.usuario_id)
    if not u:
        raise HTTPException(400, "link inválido ou expirado")
    u.email_confirmado = True
    db.commit()
    entrar(db, request, response, u, "local")
    return {"ok": True}


@router.get("/convite")
def ver_convite(token: str, db: Session = Depends(get_db)):
    t = contas.ver_token(db, "convite", token)
    if not t:
        raise HTTPException(400, "convite inválido ou expirado")
    return {"empresa": db.get(Tenant, t.tenant_id).nome, "email": t.email}


class ConviteIn(TokenIn):
    senha: str = Field(max_length=256)
    nome: str | None = Field(None, max_length=160)


@router.post("/convite")
def aceitar_convite(body: ConviteIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if erro := senhas.problema_senha_nova(body.senha):
        raise HTTPException(400, erro)
    t = contas.consumir_token(db, "convite", body.token)
    if not t:
        raise HTTPException(400, "convite inválido ou expirado")
    if db.query(Usuario).filter_by(email=t.email).first():
        raise HTTPException(409, "esse e-mail já tem conta")
    u = contas.criar_usuario(db, tenant_id=t.tenant_id, email=t.email, papel=t.papel or "leitura", senha=body.senha,
                             confirmado=True, nome=body.nome)
    db.commit()
    entrar(db, request, response, u, "local")
    return {"ok": True}
