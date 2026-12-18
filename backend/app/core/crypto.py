"""Segredos no banco: AES-256-GCM com envelope.

- Cada empresa tem uma DEK (32 bytes) guardada em tenants.dek_cifrada, cifrada pela KEK mestra.
  Formato: versão_kek (1 byte) | nonce (12) | cifra+tag. AAD = b"dek:<tenant>".
- Valor cifrado: 0x02 | nonce (12) | cifra+tag. AAD = b"<tenant>:<campo>" (copiar para outra empresa/campo não decifra).
- Valores antigos em Fernet (começam com b"gAAAA") continuam legíveis; a migration 0007 os regrava.
"""
import base64
import json
import os

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings
from app.core.tenancy import tenant_atual

VERSAO_VALOR = b"\x02"
_cache_dek: dict[int, bytes] = {}


def _keks() -> dict[int, bytes]:
    if settings.master_keys:
        out = {}
        for par in settings.master_keys.split(","):
            v, k = par.strip().split(":", 1)
            chave = base64.b64decode(k)
            if len(chave) != 32:
                raise ValueError(f"MASTER_KEYS versão {v}: a chave precisa ter 32 bytes")
            out[int(v)] = chave
        return out
    derivada = HKDF(hashes.SHA256(), 32, salt=None, info=b"optsentinel-kek-v1").derive(settings.encryption_key.encode())
    return {1: derivada}


def nova_dek() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def embrulhar_dek(dek: bytes, tenant_id: int) -> bytes:
    keks = _keks()
    v = max(keks)
    nonce = os.urandom(12)
    return bytes([v]) + nonce + AESGCM(keks[v]).encrypt(nonce, dek, f"dek:{tenant_id}".encode())


def desembrulhar_dek(blob: bytes, tenant_id: int) -> bytes:
    kek = _keks()[blob[0]]
    return AESGCM(kek).decrypt(blob[1:13], blob[13:], f"dek:{tenant_id}".encode())


def cifrar(dek: bytes, data: dict, tenant_id: int, campo: str) -> bytes:
    nonce = os.urandom(12)
    return VERSAO_VALOR + nonce + AESGCM(dek).encrypt(nonce, json.dumps(data).encode(), f"{tenant_id}:{campo}".encode())


def decifrar(dek: bytes, blob: bytes, tenant_id: int, campo: str) -> dict:
    return json.loads(AESGCM(dek).decrypt(blob[1:13], blob[13:], f"{tenant_id}:{campo}".encode()))


def decifrar_legado(blob: bytes) -> dict:
    return json.loads(Fernet(settings.encryption_key.encode()).decrypt(blob))


def limpar_cache() -> None:
    _cache_dek.clear()


def _dek(tenant_id: int) -> bytes:
    if tenant_id not in _cache_dek:
        from app.core.db import SessionLocal
        from app.core.models import Tenant
        with SessionLocal() as db:
            t = db.get(Tenant, tenant_id)
            if not t:
                raise LookupError(f"empresa {tenant_id} não existe")
            _cache_dek[tenant_id] = desembrulhar_dek(t.dek_cifrada, tenant_id)
    return _cache_dek[tenant_id]


def _tid(tenant_id: int | None) -> int:
    tid = tenant_id or tenant_atual()
    if not tid:
        raise RuntimeError("cifrar/decifrar exige empresa no contexto")
    return tid


def encrypt_json(data: dict, campo: str = "conexao", tenant_id: int | None = None) -> bytes:
    tid = _tid(tenant_id)
    return cifrar(_dek(tid), data, tid, campo)


def decrypt_json(blob: bytes, campo: str = "conexao", tenant_id: int | None = None) -> dict:
    if blob[:1] != VERSAO_VALOR:
        return decifrar_legado(blob)
    tid = _tid(tenant_id)
    return decifrar(_dek(tid), blob, tid, campo)


def rotacionar_kek(db) -> int:
    """Regrava a DEK de todas as empresas com a KEK mais nova. Os valores não mudam (a DEK é a mesma)."""
    from sqlalchemy import select
    from app.core.models import Tenant
    n = 0
    for t in db.scalars(select(Tenant)).all():
        t.dek_cifrada = embrulhar_dek(desembrulhar_dek(t.dek_cifrada, t.id), t.id)
        n += 1
    db.commit()
    return n
