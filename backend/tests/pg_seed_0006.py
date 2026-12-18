"""Grava dados no formato antigo (até a 0006) para testar a migração do Lab. Usado só por infra/test-pg.sh."""
import hashlib
import json
import os

from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text

from app.core.auth import _b64

f = Fernet(os.environ["ENCRYPTION_KEY"].encode())
sal = os.urandom(16)
usuarios = {"admin": {"hash": _b64(sal) + "$" + _b64(hashlib.scrypt(b"senha-do-lab-1", salt=sal, n=2**14, r=8, p=1))}}
with create_engine(os.environ["MIGRATE_DATABASE_URL"]).begin() as c:
    c.execute(text("INSERT INTO app_settings (chave, valor_criptografado, atualizado_em) VALUES "
                   "('usuarios', :u, now()), ('zabbix', :z, now())"),
              {"u": f.encrypt(json.dumps(usuarios).encode()), "z": f.encrypt(b'{"url": "http://z", "token": "t"}')})
    c.execute(text("INSERT INTO hypervisor_connections (tipo, nome, host, porta, credenciais_criptografadas, "
                   "verificar_ssl, ativo, criado_em) VALUES ('proxmox', 'pve-lab', 'h', 8006, :c, true, true, now())"),
              {"c": f.encrypt(b'{"usuario": "root@pam", "senha": "segredo-pve"}')})
print("seed 0006 ok")
