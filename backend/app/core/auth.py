"""Assinatura HMAC de dados curtos (state do SSO/Google, cadastro pendente), bloqueio por tentativas
e regra de e-mails permitidos no SSO. A sessão de login fica no banco (app.core.sessoes)."""
import base64
import hashlib
import hmac
import json
import time

from app.core.config import settings

DURACAO_S = 600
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


# ponytail: contador em memória (1 processo uvicorn); mover para o banco se rodar com vários workers
MAX_FALHAS, MAX_FALHAS_IP, BLOQUEIO_S = 5, 20, 15 * 60
_falhas: dict[str, list[float]] = {}


def bloqueado(chave: str, maximo: int = MAX_FALHAS) -> bool:
    recentes = [t for t in _falhas.get(chave, []) if t > time.time() - BLOQUEIO_S]
    _falhas[chave] = recentes
    return len(recentes) >= maximo


def registrar_falha(chave: str) -> None:
    _falhas.setdefault(chave, []).append(time.time())


def limpar_falhas(chave: str) -> None:
    _falhas.pop(chave, None)


def permitido(email: str, permitidos: list[str]) -> bool:
    """Lista de e-mails e/ou domínios (`empresa.com.br` ou `@empresa.com.br`)."""
    email = email.lower()
    for p in (x.strip().lower().lstrip("@") for x in permitidos):
        if p and (email == p or email.endswith("@" + p)):
            return True
    return False
