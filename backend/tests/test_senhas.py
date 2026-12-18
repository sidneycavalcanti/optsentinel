import hashlib
import os

from app.core import senhas
from app.core.config import settings


def test_argon2id():
    h = senhas.hash_senha("uma senha longa 1")
    assert h.startswith("$argon2id$") and "m=19456,t=2,p=1" in h
    assert senhas.confere_senha("uma senha longa 1", h)
    assert not senhas.confere_senha("outra", h)
    assert not senhas.precisa_rehash(h)


def test_scrypt_legado_confere_e_pede_rehash():
    from app.core.auth import _b64
    sal = os.urandom(16)
    legado = _b64(sal) + "$" + _b64(hashlib.scrypt(b"senha-velha-1", salt=sal, n=2**14, r=8, p=1))
    assert senhas.confere_senha("senha-velha-1", legado)
    assert not senhas.confere_senha("errada", legado)
    assert senhas.precisa_rehash(legado)


def test_regra_senha_nova(monkeypatch):
    assert senhas.problema_senha_nova("curta") is not None
    assert senhas.problema_senha_nova("uma senha longa 1") is None
    monkeypatch.setattr(settings, "hibp_enabled", True)
    monkeypatch.setattr(senhas, "senha_vazada", lambda s: True)
    assert "vazamentos" in senhas.problema_senha_nova("uma senha longa 1")


def test_hibp_k_anonymity(monkeypatch):
    sha = hashlib.sha1(b"password123456").hexdigest().upper()
    pedidos = []

    class R:
        status_code = 200
        text = f"0000000000000000000000000000000000A:1\r\n{sha[5:]}:42\r\n"

    def get(url, **kw):
        pedidos.append(url)
        return R()

    monkeypatch.setattr(senhas.httpx, "get", get)
    assert senhas.senha_vazada("password123456")
    assert pedidos[0].endswith("/range/" + sha[:5])  # só o prefixo sai da máquina
