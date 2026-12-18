"""Empresas, usuários e tokens de uso único (confirmar e-mail, convite)."""
import hashlib
import re
import secrets
import unicodedata
from datetime import timedelta

from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import settings
from app.core.models import Tenant, TokenUso, Usuario, agora
from app.core.sessoes import _utc


def normalizar_email(e: str) -> str:
    return e.strip().lower()


def _slug(nome: str) -> str:
    s = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40] or "empresa"


def criar_tenant(db: Session, nome: str) -> Tenant:
    base, n = _slug(nome), 1
    slug = base
    while db.query(Tenant).filter_by(slug=slug).first():
        n += 1
        slug = f"{base}-{n}"
    t = Tenant(nome=nome.strip(), slug=slug, estado="trial", trial_ate=agora() + timedelta(days=settings.trial_dias),
               dek_cifrada=b"")
    db.add(t)
    db.flush()  # precisa do id para o AAD da DEK
    t.dek_cifrada = crypto.embrulhar_dek(crypto.nova_dek(), t.id)
    return t


def criar_usuario(db: Session, *, tenant_id: int, email: str, papel: str, senha: str | None = None,
                  google_sub: str | None = None, confirmado: bool = False, nome: str | None = None) -> Usuario:
    from app.core.senhas import hash_senha
    u = Usuario(tenant_id=tenant_id, email=normalizar_email(email), papel=papel, nome=nome,
                senha_hash=hash_senha(senha) if senha else None, google_sub=google_sub, email_confirmado=confirmado)
    db.add(u)
    db.flush()
    return u


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def emitir_token(db: Session, *, tipo: str, tenant_id: int, email: str, papel: str | None = None,
                 usuario_id: int | None = None, horas: int = 24) -> str:
    token = secrets.token_urlsafe(32)
    db.add(TokenUso(tipo=tipo, token_hash=_h(token), tenant_id=tenant_id, email=normalizar_email(email), papel=papel,
                    usuario_id=usuario_id, expira_em=agora() + timedelta(hours=horas)))
    db.commit()
    return token


def ver_token(db: Session, tipo: str, token: str) -> TokenUso | None:
    t = db.query(TokenUso).filter_by(tipo=tipo, token_hash=_h(token or "")).one_or_none()
    if not t or t.usado_em or _utc(t.expira_em) < agora():
        return None
    return t


def consumir_token(db: Session, tipo: str, token: str) -> TokenUso | None:
    t = ver_token(db, tipo, token)
    if t:
        t.usado_em = agora()
    return t
