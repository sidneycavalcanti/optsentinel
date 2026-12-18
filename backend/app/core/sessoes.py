"""Sessões guardadas no banco (revogáveis). O cookie leva um token aleatório; o banco guarda só o SHA-256."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Request, Response
from sqlalchemy.orm import Session

from app.core.models import Sessao, agora

INATIVIDADE = timedelta(hours=12)
MAXIMO = timedelta(days=7)
COOKIE_SEGURO, COOKIE_DEV = "__Host-os_sessao", "os_sessao"
CSRF_COOKIE, CSRF_HEADER = "os_csrf", "x-csrf-token"


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite devolve sem fuso


def https(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def criar(db: Session, *, email: str, papel: str, origem: str, tenant_id: int | None,
          usuario_id: int | None = None, ip: str | None = None) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Sessao(token_hash=_h(token), email=email, papel=papel, origem=origem, tenant_id=tenant_id,
                  usuario_id=usuario_id, ip=ip))
    db.commit()
    return token


def ler(db: Session, token: str | None) -> Sessao | None:
    if not token:
        return None
    s = db.query(Sessao).filter_by(token_hash=_h(token)).one_or_none()
    if not s:
        return None
    t = agora()
    if t - _utc(s.ultimo_uso) > INATIVIDADE or t - _utc(s.criado_em) > MAXIMO:
        db.delete(s)
        db.commit()
        return None
    if t - _utc(s.ultimo_uso) > timedelta(minutes=5):  # não grava a cada request
        s.ultimo_uso = t
        db.commit()
    return s


def revogar(db: Session, token: str | None) -> None:
    if token:
        db.query(Sessao).filter_by(token_hash=_h(token)).delete()
        db.commit()


def revogar_usuario(db: Session, usuario_id: int) -> None:
    db.query(Sessao).filter_by(usuario_id=usuario_id).delete()
    db.commit()


def revogar_tenant(db: Session, tenant_id: int) -> None:
    db.query(Sessao).filter_by(tenant_id=tenant_id).delete()
    db.commit()


def token_do_request(request: Request) -> str | None:
    return request.cookies.get(COOKIE_SEGURO) or request.cookies.get(COOKIE_DEV)


def gravar_cookies(resp: Response, request: Request, token: str) -> None:
    seguro = https(request)
    resp.set_cookie(COOKIE_SEGURO if seguro else COOKIE_DEV, token, max_age=int(MAXIMO.total_seconds()),
                    httponly=True, samesite="lax", secure=seguro, path="/")
    resp.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(24), samesite="strict", secure=seguro, path="/")


def garantir_csrf(resp: Response, request: Request) -> None:
    if not request.cookies.get(CSRF_COOKIE):
        resp.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(24), samesite="strict", secure=https(request), path="/")


def apagar_cookies(resp: Response) -> None:
    for nome in (COOKIE_SEGURO, COOKIE_DEV):
        resp.delete_cookie(nome, path="/")
