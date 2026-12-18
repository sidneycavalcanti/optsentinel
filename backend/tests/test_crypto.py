import base64
import os

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet

from app.core import crypto
from app.core.config import settings


def test_ida_e_volta_e_formato():
    blob = crypto.encrypt_json({"senha": "segredo-bem-longo-123"}, "conexao")
    assert blob[:1] == b"\x02" and b"segredo-bem-longo" not in blob
    assert crypto.decrypt_json(blob, "conexao") == {"senha": "segredo-bem-longo-123"}


def test_aad_prende_tenant_e_campo():
    dek = crypto.nova_dek()
    blob = crypto.cifrar(dek, {"a": 1}, 1, "conexao")
    with pytest.raises(InvalidTag):
        crypto.decifrar(dek, blob, 2, "conexao")  # copiado para outra empresa
    with pytest.raises(InvalidTag):
        crypto.decifrar(dek, blob, 1, "setting:ia")  # copiado para outro campo


def test_dek_embrulhada_por_empresa():
    dek = crypto.nova_dek()
    w = crypto.embrulhar_dek(dek, 7)
    assert crypto.desembrulhar_dek(w, 7) == dek
    with pytest.raises(InvalidTag):
        crypto.desembrulhar_dek(w, 8)


def test_le_fernet_legado():
    antigo = Fernet(settings.encryption_key.encode()).encrypt(b'{"x": 1}')
    assert crypto.decrypt_json(antigo, "conexao") == {"x": 1}


def test_rotacao_de_kek(monkeypatch):
    dek = crypto.nova_dek()
    w1 = crypto.embrulhar_dek(dek, 1)
    nova = base64.b64encode(os.urandom(32)).decode()
    monkeypatch.setattr(settings, "master_keys", f"{settings.master_keys},9:{nova}")
    w9 = crypto.embrulhar_dek(dek, 1)
    assert w9[0] == 9 and w1[0] != 9
    assert crypto.desembrulhar_dek(w1, 1) == dek  # versão antiga continua legível
