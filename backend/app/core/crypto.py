"""Credenciais (hypervisor, chaves de IA) sempre criptografadas com Fernet antes de ir pro banco."""
import json

from cryptography.fernet import Fernet

from app.core.config import settings

_fernet = Fernet(settings.encryption_key)


def encrypt_json(data: dict) -> bytes:
    return _fernet.encrypt(json.dumps(data).encode())


def decrypt_json(token: bytes) -> dict:
    return json.loads(_fernet.decrypt(token))
