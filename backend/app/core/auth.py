"""Login: usuários locais (senha com scrypt) + SSO OpenID Connect (Microsoft 365/Entra ID, Google, Keycloak...).

Sessão = cookie httpOnly assinado com HMAC (chave derivada da ENCRYPTION_KEY), sem estado no servidor.
"""
import base64
import hashlib
import hmac
import json
import os
import time

from sqlalchemy.orm import Session

from app.core.app_settings import gravar, ler
from app.core.config import settings

COOKIE = "os_sessao"
DURACAO_S = 12 * 3600
_CHAVE = hashlib.sha256(b"optsentinel-sessao:" + settings.encryption_key.encode()).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def assinar(dados: dict, duracao_s: int = DURACAO_S) -> str:
    corpo = _b64(json.dumps({**dados, "exp": int(time.time()) + duracao_s}).encode())
    return corpo + "." + _b64(hmac.new(_CHAVE, corpo.encode(), "sha256").digest())


def verificar(token: str | None) -> dict | None:
    try:
        corpo, assinatura = (token or "").split(".")
        if not hmac.compare_digest(_unb64(assinatura), hmac.new(_CHAVE, corpo.encode(), "sha256").digest()):
            return None
        dados = json.loads(_unb64(corpo))
        return dados if dados["exp"] > time.time() else None
    except (ValueError, KeyError):
        return None


def hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    return _b64(sal) + "$" + _b64(hashlib.scrypt(senha.encode(), salt=sal, n=2**14, r=8, p=1))


def confere_senha(senha: str, guardado: str) -> bool:
    sal, h = guardado.split("$")
    return hmac.compare_digest(_unb64(h), hashlib.scrypt(senha.encode(), salt=_unb64(sal), n=2**14, r=8, p=1))


# Usuários locais ficam em app_settings["usuarios"] (criptografado): {login: {"hash": ...}}
def usuarios(db: Session) -> dict:
    return ler(db, "usuarios") or {}


def salvar_usuario(db: Session, login: str, senha: str) -> None:
    gravar(db, "usuarios", {**usuarios(db), login: {"hash": hash_senha(senha)}})


# ponytail: contador em memória (1 processo uvicorn); mover para o banco se rodar com vários workers
MAX_FALHAS, BLOQUEIO_S = 5, 15 * 60
_falhas: dict[str, list[float]] = {}


def bloqueado(login: str) -> bool:
    recentes = [t for t in _falhas.get(login, []) if t > time.time() - BLOQUEIO_S]
    _falhas[login] = recentes
    return len(recentes) >= MAX_FALHAS


def autenticar(db: Session, login: str, senha: str) -> bool:
    """Falso também quando o login está bloqueado por excesso de tentativas (não chega a testar a senha)."""
    if bloqueado(login):
        return False
    u = usuarios(db).get(login)
    if u and confere_senha(senha, u["hash"]):
        _falhas.pop(login, None)
        return True
    _falhas.setdefault(login, []).append(time.time())
    return False


def permitido(email: str, permitidos: list[str]) -> bool:
    """Lista de e-mails e/ou domínios (`empresa.com.br` ou `@empresa.com.br`)."""
    email = email.lower()
    for p in (x.strip().lower().lstrip("@") for x in permitidos):
        if p and (email == p or email.endswith("@" + p)):
            return True
    return False
