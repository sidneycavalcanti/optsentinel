"""Senhas: Argon2id (parâmetros OWASP), leitura do scrypt antigo e checagem de vazamento (HIBP, k-anonymity)."""
import hashlib
import hmac

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings

MINIMO = 12
_ph = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)


def hash_senha(senha: str) -> str:
    return _ph.hash(senha)


def _confere_scrypt(senha: str, guardado: str) -> bool:
    from app.core.auth import _unb64
    sal, h = guardado.split("$")
    return hmac.compare_digest(_unb64(h), hashlib.scrypt(senha.encode(), salt=_unb64(sal), n=2**14, r=8, p=1))


def confere_senha(senha: str, guardado: str) -> bool:
    if guardado.startswith("$argon2"):
        try:
            return _ph.verify(guardado, senha)
        except (VerificationError, InvalidHashError):
            return False
    try:
        return _confere_scrypt(senha, guardado)
    except ValueError:
        return False


def precisa_rehash(guardado: str) -> bool:
    return not guardado.startswith("$argon2") or _ph.check_needs_rehash(guardado)


def senha_vazada(senha: str) -> bool:
    """Só os 5 primeiros caracteres do SHA-1 saem da máquina. Falha de rede = não bloqueia o cadastro."""
    sha = hashlib.sha1(senha.encode()).hexdigest().upper()
    try:
        r = httpx.get(f"https://api.pwnedpasswords.com/range/{sha[:5]}", headers={"Add-Padding": "true"}, timeout=5)
        if r.status_code != 200:
            return False
    except httpx.HTTPError:
        return False
    for linha in r.text.splitlines():
        sufixo, _, n = linha.partition(":")
        if sufixo == sha[5:] and n.strip() != "0":
            return True
    return False


def problema_senha_nova(senha: str) -> str | None:
    if len(senha) < MINIMO:
        return f"a senha precisa ter pelo menos {MINIMO} caracteres"
    if settings.hibp_enabled and senha_vazada(senha):
        return "essa senha aparece em vazamentos conhecidos; escolha outra"
    return None
