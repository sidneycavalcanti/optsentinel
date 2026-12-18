# Plano 1: multi-tenant, cadastro e base de segurança

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans para executar este plano tarefa por tarefa. Os passos usam checkbox (`- [ ]`) para acompanhamento.

**Objetivo:** fazer o OptSentinel atender várias empresas isoladas. Cada empresa se cadastra sozinha (Google ou e-mail), tem usuários e convites, e o sistema ganha a base de segurança do spec: Argon2id, AES-256-GCM com envelope, sessões no servidor, CSRF, RLS e CSP.

**Arquitetura:**
- Todas as tabelas de domínio ganham `tenant_id`.
- O isolamento tem duas travas:
  1. o SQLAlchemy injeta `tenant_id = <atual>` em toda consulta ORM;
  2. no Postgres, o RLS usa `app.tenant`, gravado no início de cada transação, e o app conecta com o papel `os_app`, que não é dono das tabelas.
- O tenant atual vem de uma `ContextVar`, setada pelo middleware a partir da sessão do servidor, ou pelo scheduler empresa a empresa.
- Sem tenant no contexto, nada é lido e nada é inserido (fail-closed).

**Stack:** FastAPI, SQLAlchemy 2, Alembic, Postgres 16 + TimescaleDB, `cryptography` (AESGCM, HKDF), `argon2-cffi`, `httpx`, Next 16 / React 19.

**Spec:** `docs/superpowers/specs/2026-12-17-saas-multitenant-design.md`

## Restrições globais

- Python 3.12 na imagem. Os testes locais rodam no venv `backend/.venv` (3.14) com SQLite. Os testes de Postgres e RLS rodam por `infra/test-pg.sh` (Docker, na .202).
- Commits pequenos, em português e no imperativo, terminando com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Nunca commitar `.env` nem chaves. Toda variável nova vai em `infra/.env.example`.
- Senha nova: **mínimo de 12 caracteres** e checagem no HIBP (k-anonymity). Login aceita qualquer tamanho.
- Argon2id: `time_cost=2, memory_cost=19456, parallelism=1`.
- Sessão: inatividade de 12 h, duração máxima de 7 dias. Cookie `__Host-os_sessao` em HTTPS e `os_sessao` em HTTP (dev/lab).
- Trial: 30 dias (`TRIAL_DIAS`).
- O tenant 1 é o "Lab" (slug `lab`, estado `ativo`), dono de todos os dados que já existem.
- Um e-mail pertence a uma única empresa.
- Comando de teste: `cd backend && .venv/Scripts/python.exe -m pytest -q`. Os 18 testes atuais têm de continuar passando em todas as tarefas.

## Mapa de arquivos

| Arquivo | Responsabilidade |
|---|---|
| `backend/app/core/tenancy.py` (novo) | ContextVar do tenant, `TenantMixin`, filtro automático do ORM, `set_config('app.tenant')` no Postgres |
| `backend/app/core/models.py` | `Tenant`, `Usuario`, `Sessao`, `TokenUso`; `TenantMixin` nas tabelas de domínio; PK composta em `AppSetting`; unique de `Incident` com tenant |
| `backend/app/core/crypto.py` | AES-256-GCM + envelope (DEK por tenant, KEK versionada, AAD), leitura do Fernet legado |
| `backend/app/core/senhas.py` (novo) | Argon2id, scrypt legado, rehash, HIBP, regra de senha nova |
| `backend/app/core/sessoes.py` (novo) | Sessões no banco, cookies de sessão e CSRF |
| `backend/app/core/contas.py` (novo) | Criar empresa, usuário e tokens de uso único |
| `backend/app/core/email.py` (novo) | Envio SMTP (Brevo). Sem SMTP, só registra no log |
| `backend/app/core/auth.py` | Mantém `assinar/verificar`, `permitido` e o bloqueio por tentativas (agora por e-mail e por IP). Sai o JSON de usuários |
| `backend/app/main.py` | Middleware: sessão → tenant, CSRF, papel leitura, rotas públicas |
| `backend/app/api/deps.py` (novo) | `sessao_atual`, `exige_admin` |
| `backend/app/api/routes/auth.py` | estado, login, logout, sair-todos, senha, SSO por empresa (com PKCE) |
| `backend/app/api/routes/google.py` (novo) | Google OIDC com PKCE: login, cadastro, aceitar convite |
| `backend/app/api/routes/cadastro.py` (novo) | Cadastro por e-mail, confirmação, convite |
| `backend/app/api/routes/usuarios.py` (novo) | Usuários da empresa e convites (admin) |
| `backend/app/core/scheduler.py`, `api/routes/ia.py`, `api/routes/incidents.py`, `api/routes/recomendacoes.py` | Rodar por tenant, propagar o contexto para threads, webhook no tenant Lab |
| `backend/alembic/env.py`, `alembic/versions/0007_multitenant.py` (novo) | Migração de schema, dados do Lab, nova cifragem, RLS e papel `os_app` |
| `backend/tests/conftest.py`, `tests/test_*.py` novos | Tenant 1 nos testes e os testes novos |
| `infra/test-pg.sh` (novo), `backend/tests/test_pg_rls.py` (novo) | Testes contra Postgres/Timescale de verdade |
| `infra/docker-compose.prod.yml`, `infra/.env.example`, `docs/*.md` | Deploy e documentação |
| `frontend/src/lib/api.ts`, `src/proxy.ts`, `src/app/layout.tsx`, `src/app/login/page.tsx`, `src/app/cadastro/**`, `src/app/confirmar/page.tsx`, `src/app/convite/page.tsx`, `src/app/settings/usuarios.tsx`, `src/app/settings/page.tsx` | Telas e CSP |

---

### Tarefa 1: Tenancy no ORM + modelos de conta

**Arquivos:**
- Criar: `backend/app/core/tenancy.py`, `backend/tests/test_tenancy.py`
- Modificar: `backend/app/core/models.py`, `backend/app/core/app_settings.py`, `backend/app/core/config.py`, `backend/tests/conftest.py`

**Interfaces:**
- Produz:
  - `tenancy.tenant_atual() -> int | None`
  - `tenancy.usar_tenant(tid: int)` (context manager)
  - `tenancy.visao_global()` (context manager)
  - `tenancy.TenantMixin`
  - modelos `Tenant`, `Usuario`, `Sessao`, `TokenUso`
  - `config.settings.trial_dias`, `tenant_sem_auth`, `tenant_webhook`
  - fixture `tenant1` (autouse) no conftest

- [ ] **Passo 1: escrever o teste que falha** em `backend/tests/test_tenancy.py`

```python
"""Isolamento entre empresas na camada ORM (o RLS do Postgres é testado em test_pg_rls.py)."""
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal
from app.core.models import AppSetting, HypervisorConnection, Tenant
from app.core.tenancy import usar_tenant, visao_global


def _conn(nome):
    return HypervisorConnection(tipo="proxmox", nome=nome, host="h", porta=8006, credenciais_criptografadas=b"x")


def test_tenant_a_nao_ve_b():
    with SessionLocal() as db:
        db.add(Tenant(id=901, nome="A", slug="a-901", dek_cifrada=b""))
        db.add(Tenant(id=902, nome="B", slug="b-902", dek_cifrada=b""))
        db.commit()
    with usar_tenant(901), SessionLocal() as db:
        db.add(_conn("so-do-a")); db.commit()
        id_a = db.scalar(select(HypervisorConnection.id).where(HypervisorConnection.nome == "so-do-a"))
    with usar_tenant(902), SessionLocal() as db:
        assert db.scalars(select(HypervisorConnection).where(HypervisorConnection.nome == "so-do-a")).all() == []
        assert db.get(HypervisorConnection, id_a) is None
        assert db.scalar(select(func.count(HypervisorConnection.id)).where(HypervisorConnection.nome == "so-do-a")) == 0
    with visao_global(), SessionLocal() as db:
        assert db.scalar(select(func.count(HypervisorConnection.id)).where(HypervisorConnection.nome == "so-do-a")) == 1


def test_sem_tenant_nao_le_nem_grava():
    from app.core.tenancy import _tenant
    tok = _tenant.set(None)
    try:
        with SessionLocal() as db:
            assert db.scalars(select(HypervisorConnection)).all() == []
            db.add(_conn("orfa"))
            with pytest.raises(IntegrityError):
                db.commit()
    finally:
        _tenant.reset(tok)


def test_app_settings_por_tenant():
    from app.core.app_settings import gravar, ler
    with SessionLocal() as db:
        db.add(Tenant(id=903, nome="C", slug="c-903", dek_cifrada=b"")); db.commit()
    with usar_tenant(1), SessionLocal() as db:
        gravar(db, "teste_iso", {"v": 1})
    with usar_tenant(903), SessionLocal() as db:
        assert ler(db, "teste_iso") is None
        gravar(db, "teste_iso", {"v": 2})
    with usar_tenant(1), SessionLocal() as db:
        assert ler(db, "teste_iso") == {"v": 1}
```

- [ ] **Passo 2: rodar e ver falhar**

Rode `cd backend && .venv/Scripts/python.exe -m pytest tests/test_tenancy.py -q`. O esperado é FALHA com `ModuleNotFoundError: app.core.tenancy`.

- [ ] **Passo 3: criar `backend/app/core/tenancy.py`**

```python
"""Isolamento por empresa (tenant).

Duas travas:
1. toda consulta ORM de modelo com TenantMixin recebe `tenant_id = <tenant atual>` (with_loader_criteria);
2. no Postgres, o RLS compara com `app.tenant`, gravado no início de cada transação (ver migration 0007).

Sem tenant no contexto: consultas não retornam nada (tenant_id IS NULL) e inserts falham (NOT NULL).
"""
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import ForeignKey, event, text
from sqlalchemy.orm import Mapped, Session, declared_attr, mapped_column, with_loader_criteria

_tenant: ContextVar[int | None] = ContextVar("tenant", default=None)
_global: ContextVar[bool] = ContextVar("visao_global", default=False)


def tenant_atual() -> int | None:
    return _tenant.get()


@contextmanager
def usar_tenant(tid: int):
    tok = _tenant.set(tid)
    try:
        yield
    finally:
        _tenant.reset(tok)


@contextmanager
def visao_global():
    """Desliga o filtro do ORM (jobs do sistema, migração). No Postgres o RLS ainda vale para o papel os_app."""
    tok = _global.set(True)
    try:
        yield
    finally:
        _global.reset(tok)


class TenantMixin:
    @declared_attr
    def tenant_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True, default=tenant_atual)


@event.listens_for(Session, "do_orm_execute")
def _filtra_tenant(state):
    if _global.get():
        return
    if (state.is_select and not state.is_column_load and not state.is_relationship_load) or state.is_update or state.is_delete:
        tid = _tenant.get()
        state.statement = state.statement.options(
            with_loader_criteria(TenantMixin, lambda cls: cls.tenant_id == tid, include_aliases=True))


@event.listens_for(Session, "after_begin")
def _rls_postgres(session, transaction, connection):
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('app.tenant', :t, true)"), {"t": str(_tenant.get() or "")})
```

- [ ] **Passo 4: modelos.** Em `backend/app/core/models.py`:
  - importar `from app.core.tenancy import TenantMixin`;
  - incluir `TenantMixin` antes de `Base` em `HypervisorConnection`, `Host`, `VirtualMachine`, `Metric`, `Incident` e `Recommendation`. Exemplo: `class Host(TenantMixin, Base):`;
  - trocar o unique de `Incident` para `UniqueConstraint("tenant_id", "origem", "external_id")`;
  - trocar `AppSetting` e acrescentar os modelos novos no fim do arquivo:

```python
class AppSetting(TenantMixin, Base):
    """Configurações editáveis pela interface (Zabbix, IA, SSO...), por empresa. Valor JSON criptografado."""
    __tablename__ = "app_settings"

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True,
                                           default=tenant_atual)
    chave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valor_criptografado: Mapped[bytes] = mapped_column(LargeBinary)
    atualizado_em: Mapped[datetime] = mapped_column(default=agora, onupdate=agora)


class Tenant(Base):
    """Empresa cliente. Sem TenantMixin: o login precisa achar a empresa antes de existir tenant no contexto."""
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    estado: Mapped[str] = mapped_column(String(16), default="trial")  # trial|ativo|carencia|bloqueado|cancelado
    trial_ate: Mapped[datetime | None]
    dek_cifrada: Mapped[bytes] = mapped_column(LargeBinary)  # chave de dados da empresa, cifrada pela KEK
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)  # None = dono
    email: Mapped[str] = mapped_column(String(255), unique=True)  # sempre minúsculo; no Lab migrado pode ser o login antigo
    nome: Mapped[str | None] = mapped_column(String(160))
    senha_hash: Mapped[str | None] = mapped_column(String(255))  # None = só entra pelo Google
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    papel: Mapped[str] = mapped_column(String(16), default="admin")  # admin | leitura | dono
    email_confirmado: Mapped[bool] = mapped_column(default=False)
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class Sessao(Base):
    __tablename__ = "sessoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    papel: Mapped[str] = mapped_column(String(16))
    origem: Mapped[str] = mapped_column(String(16))  # local | google | sso
    ip: Mapped[str | None] = mapped_column(String(64))
    criado_em: Mapped[datetime] = mapped_column(default=agora)
    ultimo_uso: Mapped[datetime] = mapped_column(default=agora)


class TokenUso(Base):
    """Token de uso único (confirmar e-mail, convite). Só o hash SHA-256 fica no banco."""
    __tablename__ = "tokens_uso"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(16))  # confirmar | convite
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(255))
    papel: Mapped[str | None] = mapped_column(String(16))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    expira_em: Mapped[datetime]
    usado_em: Mapped[datetime | None]
```

  Importe também `tenant_atual` de `app.core.tenancy`.

- [ ] **Passo 5: `app_settings.py`.** A PK agora é composta, então troque os três `db.get(AppSetting, chave)` por consulta (o filtro do tenant entra sozinho):

```python
from sqlalchemy import select
...
def _row(db: Session, chave: str) -> AppSetting | None:
    return db.scalar(select(AppSetting).where(AppSetting.chave == chave))
```

  Use `_row(db, chave)` em `ler`, `gravar` e `apagar`.

- [ ] **Passo 6: config.** Em `Settings`, acrescente:

```python
    trial_dias: int = 30
    tenant_sem_auth: int = 1  # empresa usada quando AUTH_ENABLED=false (só testes)
    tenant_webhook: int = 1  # empresa do webhook de incidentes com WEBHOOK_TOKEN global (Lab) até o coletor (plano 2)
```

- [ ] **Passo 7: conftest.** Os testes antigos gravam sem tenant. Crie o tenant 1 e deixe-o no contexto de cada teste. Substitua a fixture `_schema` por:

```python
@pytest.fixture(scope="session", autouse=True)
def _schema():
    from app.core.db import SessionLocal, engine
    from app.core.models import Base, Tenant
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(Tenant(id=1, nome="Lab", slug="lab", estado="ativo", dek_cifrada=b""))
        db.commit()


@pytest.fixture(autouse=True)
def tenant1():
    from app.core.tenancy import usar_tenant
    with usar_tenant(1):
        yield 1
```

- [ ] **Passo 8: rodar tudo**

Rode `cd backend && .venv/Scripts/python.exe -m pytest -q`. O esperado é PASSAR (18 testes antigos + 3 novos). Se algum teste antigo usar `TestClient` e falhar por não achar dados, isso é tratado na Tarefa 4 (middleware). Neste ponto `AUTH_ENABLED=false` e o middleware ainda não seta tenant. Caso falhe, acrescente no `exige_login` atual de `main.py`, como ponte: `if not settings.auth_enabled: with usar_tenant(settings.tenant_sem_auth): return await call_next(request)`.

- [ ] **Passo 9: commit**

```bash
git add backend/app/core/tenancy.py backend/app/core/models.py backend/app/core/app_settings.py backend/app/core/config.py backend/app/main.py backend/tests/conftest.py backend/tests/test_tenancy.py
git commit -m "adiciona isolamento por empresa no ORM e modelos de empresa, usuário, sessão e token"
```

---

### Tarefa 2: Criptografia AES-256-GCM com envelope

**Arquivos:**
- Modificar: `backend/app/core/crypto.py`, `backend/app/core/config.py`, `backend/app/api/routes/connections.py:83`, `backend/app/core/scheduler.py:24`, `backend/app/core/app_settings.py`, `backend/tests/conftest.py`
- Criar: `backend/tests/test_crypto.py`

**Interfaces:**
- Consome: `tenancy.tenant_atual()`, `models.Tenant`
- Produz:
  - `crypto.nova_dek() -> bytes`
  - `crypto.embrulhar_dek(dek: bytes, tenant_id: int) -> bytes`
  - `crypto.desembrulhar_dek(blob: bytes, tenant_id: int) -> bytes`
  - `crypto.cifrar(dek, data: dict, tenant_id: int, campo: str) -> bytes`
  - `crypto.decifrar(dek, blob: bytes, tenant_id: int, campo: str) -> dict`
  - `crypto.decifrar_legado(blob) -> dict`
  - `crypto.encrypt_json(data, campo="conexao", tenant_id=None) -> bytes`
  - `crypto.decrypt_json(blob, campo="conexao", tenant_id=None) -> dict`
  - `crypto.rotacionar_kek(db) -> int`
  - `crypto.limpar_cache()`

- [ ] **Passo 1: teste que falha** em `backend/tests/test_crypto.py`

```python
import base64
import os

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet

from app.core import crypto
from app.core.config import settings


def test_ida_e_volta_e_formato():
    blob = crypto.encrypt_json({"senha": "s3"}, "conexao")
    assert blob[:1] == b"\x02" and b"s3" not in blob
    assert crypto.decrypt_json(blob, "conexao") == {"senha": "s3"}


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
```

- [ ] **Passo 2:** rode `.venv/Scripts/python.exe -m pytest tests/test_crypto.py -q`. O esperado é FALHA (`AttributeError: nova_dek`).

- [ ] **Passo 3: config.** Em `Settings`:

```python
    # KEKs versionadas: "1:<base64 de 32 bytes>,2:<...>". A maior versão cifra; todas decifram.
    # Vazio = v1 derivada da ENCRYPTION_KEY (HKDF), para o lab subir sem variável nova.
    master_keys: str | None = None
```

- [ ] **Passo 4: reescrever `backend/app/core/crypto.py`**

```python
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
```

- [ ] **Passo 5: callers.**
  - `connections.py:83` continua `encrypt_json({...})` (o campo padrão é `"conexao"`).
  - `scheduler.py:24` continua `decrypt_json(conn.credenciais_criptografadas)`.
  - Em `app_settings.py`: `decrypt_json(row.valor_criptografado, f"setting:{chave}")` e `encrypt_json(valor, f"setting:{chave}")`.

- [ ] **Passo 6: conftest.** O tenant 1 precisa de uma DEK de verdade, e o teste de rotação precisa de `MASTER_KEYS`. Antes dos imports de `app.*`:

```python
import base64
os.environ["MASTER_KEYS"] = "1:" + base64.b64encode(os.urandom(32)).decode()
```

  Na fixture `_schema`, troque `dek_cifrada=b""` do tenant 1 por `dek_cifrada=crypto.embrulhar_dek(crypto.nova_dek(), 1)` (com `from app.core import crypto`). Em `tests/test_tenancy.py`, o tenant 903 grava configuração cifrada, então troque o `dek_cifrada=b""` dele por `dek_cifrada=crypto.embrulhar_dek(crypto.nova_dek(), 903)`.

- [ ] **Passo 7:** rode `.venv/Scripts/python.exe -m pytest -q`. O esperado é que TODOS passem.

- [ ] **Passo 8: commit**

```bash
git add backend/app/core/crypto.py backend/app/core/config.py backend/app/core/app_settings.py backend/tests/conftest.py backend/tests/test_crypto.py
git commit -m "troca Fernet por AES-256-GCM com chave por empresa, AAD e KEK versionada"
```

---

### Tarefa 3: Senhas: Argon2id, legado scrypt e HIBP

**Arquivos:**
- Criar: `backend/app/core/senhas.py`, `backend/tests/test_senhas.py`
- Modificar: `backend/requirements.txt` (adicionar `argon2-cffi>=23.1`), `backend/app/core/config.py` (`hibp_enabled: bool = True`), `backend/tests/conftest.py` (`os.environ["HIBP_ENABLED"] = "false"`)

**Interfaces:**
- Produz:
  - `senhas.hash_senha(s) -> str`
  - `senhas.confere_senha(s, h) -> bool`
  - `senhas.precisa_rehash(h) -> bool`
  - `senhas.senha_vazada(s) -> bool`
  - `senhas.problema_senha_nova(s) -> str | None`
  - `senhas.MINIMO = 12`

- [ ] **Passo 1:** instale com `.venv/Scripts/python.exe -m pip install "argon2-cffi>=23.1"` e acrescente a linha no `requirements.txt`.

- [ ] **Passo 2: teste que falha** em `backend/tests/test_senhas.py`

```python
import hashlib

from app.core import senhas
from app.core.config import settings


def test_argon2id():
    h = senhas.hash_senha("uma senha longa 1")
    assert h.startswith("$argon2id$") and "m=19456,t=2,p=1" in h
    assert senhas.confere_senha("uma senha longa 1", h)
    assert not senhas.confere_senha("outra", h)
    assert not senhas.precisa_rehash(h)


def test_scrypt_legado_confere_e_pede_rehash():
    import os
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
```

- [ ] **Passo 3:** rode `.venv/Scripts/python.exe -m pytest tests/test_senhas.py -q`. O esperado é FALHA (módulo inexistente).

- [ ] **Passo 4: criar `backend/app/core/senhas.py`**

```python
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
    return any(l.split(":")[0] == sha[5:] and l.split(":")[1].strip() != "0" for l in r.text.splitlines() if ":" in l)


def problema_senha_nova(senha: str) -> str | None:
    if len(senha) < MINIMO:
        return f"a senha precisa ter pelo menos {MINIMO} caracteres"
    if settings.hibp_enabled and senha_vazada(senha):
        return "essa senha aparece em vazamentos conhecidos; escolha outra"
    return None
```

- [ ] **Passo 5:** rode `.venv/Scripts/python.exe -m pytest -q`. O esperado é que TODOS passem.

- [ ] **Passo 6: commit**

```bash
git add backend/requirements.txt backend/app/core/senhas.py backend/app/core/config.py backend/tests/conftest.py backend/tests/test_senhas.py
git commit -m "adiciona Argon2id, migração do scrypt e checagem de senha vazada (HIBP)"
```

---

### Tarefa 4: Sessões no servidor, middleware, CSRF e rotas de login

**Arquivos:**
- Criar: `backend/app/core/sessoes.py`, `backend/app/api/deps.py`
- Modificar: `backend/app/main.py`, `backend/app/core/auth.py`, `backend/app/api/routes/auth.py`, `backend/app/api/routes/recomendacoes.py:23-24`, `backend/tests/test_auth.py`

**Interfaces:**
- Consome: `senhas.*`, `tenancy.usar_tenant`, `models.Sessao/Usuario/Tenant`
- Produz:
  - `sessoes.criar(db, *, email, papel, origem, tenant_id, usuario_id=None, ip=None) -> str`
  - `sessoes.ler(db, token) -> Sessao | None`
  - `sessoes.revogar(db, token)`, `sessoes.revogar_usuario(db, usuario_id)`, `sessoes.revogar_tenant(db, tenant_id)`
  - `sessoes.token_do_request(request) -> str | None`
  - `sessoes.gravar_cookies(resp, request, token)`, `sessoes.apagar_cookies(resp)`
  - `sessoes.CSRF_COOKIE = "os_csrf"`, `sessoes.CSRF_HEADER = "x-csrf-token"`
  - `deps.sessao_atual(request) -> Sessao`, `deps.exige_admin(request) -> Sessao`
  - `auth.bloqueado(chave)`, `auth.registrar_falha(chave)`, `auth.limpar_falhas(chave)`
  - `request.state.sessao`

- [ ] **Passo 1: reescrever o teste** `backend/tests/test_auth.py`

```python
"""Login por e-mail, sessão no servidor, CSRF, papel leitura e bloqueio por tentativas."""
from fastapi.testclient import TestClient

from app.core import auth, senhas
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Sessao, Usuario
from app.main import app


def _usuario(email, senha, papel="admin", confirmado=True, tenant_id=1):
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=tenant_id, email=email, senha_hash=senhas.hash_senha(senha), papel=papel,
                       email_confirmado=confirmado))
        db.commit()


def _logar(email, senha):
    c = TestClient(app)
    c.get("/api/auth/estado")  # recebe o cookie de CSRF
    r = c.post("/api/auth/login", json={"email": email, "senha": senha})
    return c, r


def _csrf(c):
    return {"x-csrf-token": c.cookies.get("os_csrf")}


def test_login_sessao_csrf(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("ana@lab.com", "senha-forte-12")
    assert TestClient(app).get("/api/vms").status_code == 401
    assert TestClient(app).get("/api/health").status_code == 200

    c, r = _logar("ANA@lab.com", "senha-forte-12")
    assert r.status_code == 200
    assert c.get("/api/vms").status_code == 200
    est = c.get("/api/auth/estado").json()
    assert est["email"] == "ana@lab.com" and est["empresa"]["slug"] == "lab"

    # escrita com sessão sem o header de CSRF é recusada
    assert c.post("/api/auth/sair-todos").status_code == 403
    assert c.post("/api/auth/logout", headers=_csrf(c)).status_code == 200
    assert c.get("/api/vms").status_code == 401  # sessão apagada no servidor, não só o cookie


def test_sessao_revogada_e_cookie_falso(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("bia@lab.com", "senha-forte-12")
    c, _ = _logar("bia@lab.com", "senha-forte-12")
    with SessionLocal() as db:
        db.query(Sessao).filter(Sessao.email == "bia@lab.com").delete()
        db.commit()
    assert c.get("/api/vms").status_code == 401
    assert TestClient(app, cookies={"os_sessao": "inventado"}).get("/api/vms").status_code == 401


def test_nao_confirmado_e_leitura(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("novo@lab.com", "senha-forte-12", confirmado=False)
    assert _logar("novo@lab.com", "senha-forte-12")[1].status_code == 403
    _usuario("ler@lab.com", "senha-forte-12", papel="leitura")
    c, _ = _logar("ler@lab.com", "senha-forte-12")
    assert c.get("/api/vms").status_code == 200
    assert c.post("/api/connections", json={}, headers=_csrf(c)).status_code == 403


def test_bloqueio_por_tentativas(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    _usuario("cai@lab.com", "senha-forte-12")
    for _ in range(auth.MAX_FALHAS - 1):
        assert _logar("cai@lab.com", "errada-errada")[1].status_code == 401
    assert _logar("cai@lab.com", "errada-errada")[1].status_code == 429
    assert _logar("cai@lab.com", "senha-forte-12")[1].status_code == 429
    auth._falhas.clear()


def test_rehash_scrypt_no_login(monkeypatch):
    import hashlib, os
    monkeypatch.setattr(settings, "auth_enabled", True)
    sal = os.urandom(16)
    legado = auth._b64(sal) + "$" + auth._b64(hashlib.scrypt(b"senha-antiga-9", salt=sal, n=2**14, r=8, p=1))
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=1, email="admin", senha_hash=legado, papel="admin", email_confirmado=True))
        db.commit()
    assert _logar("admin", "senha-antiga-9")[1].status_code == 200
    with SessionLocal() as db:
        assert db.query(Usuario).filter_by(email="admin").one().senha_hash.startswith("$argon2id$")


def test_regras_sso():
    assert auth.permitido("Ana@Empresa.com.br", ["empresa.com.br"])
    assert not auth.permitido("ana@empresa.com.br.evil.com", ["empresa.com.br"])
    assert auth.verificar(auth.assinar({"u": "a"}, -1)) is None
```

- [ ] **Passo 2:** rode `.venv/Scripts/python.exe -m pytest tests/test_auth.py -q`. O esperado é FALHA.

- [ ] **Passo 3: criar `backend/app/core/sessoes.py`**

```python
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
```

- [ ] **Passo 4: `backend/app/core/auth.py`.**
  - Remova `hash_senha`, `confere_senha`, `usuarios`, `salvar_usuario` e `autenticar`, e atualize a docstring: "assinatura HMAC de dados curtos (state do SSO/Google, cadastro pendente), bloqueio por tentativas e regra de e-mails permitidos".
  - Troque o bloco do contador por:

```python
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
```

  - Remova os imports que ficaram sem uso (`os`, `Session`, `gravar`, `ler`).

- [ ] **Passo 5: criar `backend/app/api/deps.py`**

```python
from fastapi import HTTPException, Request

from app.core.models import Sessao


def sessao_atual(request: Request) -> Sessao:
    s = getattr(request.state, "sessao", None)
    if not s:
        raise HTTPException(401, "faça login")
    return s


def exige_admin(request: Request) -> Sessao:
    s = sessao_atual(request)
    if s.papel not in ("admin", "dono"):
        raise HTTPException(403, "só o administrador da empresa pode fazer isso")
    return s
```

- [ ] **Passo 6: middleware em `backend/app/main.py`.** Troque `PUBLICAS` e `exige_login` por:

```python
import secrets
from starlette.concurrency import run_in_threadpool

from app.core import sessoes
from app.core.db import SessionLocal
from app.core.tenancy import usar_tenant

# Rotas abertas sem login. O webhook tem token próprio (X-Webhook-Token).
PUBLICAS = {"/api/health", "/api/auth/estado", "/api/auth/login", "/api/auth/logout",
            "/api/auth/sso/login", "/api/auth/sso/callback", "/api/auth/google/login", "/api/auth/google/callback",
            "/api/cadastro", "/api/cadastro/confirmar", "/api/cadastro/convite", "/api/cadastro/google",
            "/api/incidents/webhook"}
SEGUROS = {"GET", "HEAD", "OPTIONS"}
# o papel "leitura" só escreve nestas rotas (a própria sessão/senha)
LEITURA_PODE = {"/api/auth/logout", "/api/auth/sair-todos", "/api/auth/senha"}


def _carregar_sessao(token: str | None):
    with SessionLocal() as db:
        s = sessoes.ler(db, token)
        if s:
            db.expunge(s)
        return s


@app.middleware("http")
async def contexto(request: Request, call_next):
    p = request.url.path.rstrip("/")
    if not p.startswith("/api"):
        return await call_next(request)
    if not settings.auth_enabled:
        request.state.sessao = None
        with usar_tenant(settings.tenant_sem_auth):
            return await call_next(request)

    token = sessoes.token_do_request(request)
    s = await run_in_threadpool(_carregar_sessao, token) if token else None
    request.state.sessao = s
    # CSRF (double-submit): toda escrita feita com cookie de sessão precisa repetir o cookie os_csrf no header
    if token and request.method not in SEGUROS:
        c, h = request.cookies.get(sessoes.CSRF_COOKIE), request.headers.get(sessoes.CSRF_HEADER)
        if not c or not h or not secrets.compare_digest(c, h):
            return JSONResponse({"detail": "token CSRF ausente ou inválido"}, status_code=403)
    if p not in PUBLICAS and not s:
        return JSONResponse({"detail": "faça login"}, status_code=401)
    if s and s.papel == "leitura" and request.method not in SEGUROS and p not in LEITURA_PODE:
        return JSONResponse({"detail": "seu usuário é só de leitura"}, status_code=403)
    if s and s.tenant_id:
        with usar_tenant(s.tenant_id):
            return await call_next(request)
    return await call_next(request)
```

- [ ] **Passo 7: rotas de login em `backend/app/api/routes/auth.py`.**
  - Substitua `_cookie`, `usuario_atual`, `Credenciais`, `estado`, `setup` (removido: o cadastro substitui o primeiro acesso), `login`, `logout`, `TrocaSenha` e `trocar_senha` por:

```python
from app.api.deps import exige_admin, sessao_atual
from app.core import senhas, sessoes
from app.core.models import Tenant, Usuario
from app.core.tenancy import usar_tenant


class Credenciais(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    senha: str = Field(min_length=1, max_length=256)


def _ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()


def _empresa(db: Session, tenant_id: int | None) -> dict | None:
    t = db.get(Tenant, tenant_id) if tenant_id else None
    return t and {"nome": t.nome, "slug": t.slug, "estado": t.estado,
                  "trial_ate": t.trial_ate and t.trial_ate.isoformat()}


@router.get("/estado")
def estado(request: Request, response: Response, empresa: str | None = None, db: Session = Depends(get_db)):
    sessoes.garantir_csrf(response, request)
    s = request.state.sessao
    sso = {"ativo": False, "nome": "Microsoft 365"}
    if empresa and (t := db.query(Tenant).filter_by(slug=empresa).one_or_none()):
        with usar_tenant(t.id):
            cfg = ler(db, "sso") or {}
        sso = {"ativo": bool(cfg.get("ativo")), "nome": cfg.get("nome_botao") or "Microsoft 365"}
    return {"logado": bool(s), "email": s and s.email, "papel": s and s.papel, "origem": s and s.origem,
            "empresa": s and _empresa(db, s.tenant_id), "sso": sso,
            "google": bool(settings.google_client_id), "cadastro_aberto": True}


def entrar(db: Session, request: Request, response: Response, u: Usuario, origem: str) -> None:
    token = sessoes.criar(db, email=u.email, papel=u.papel, origem=origem, tenant_id=u.tenant_id,
                          usuario_id=u.id, ip=_ip(request))
    sessoes.gravar_cookies(response, request, token)


@router.post("/login")
def login(body: Credenciais, request: Request, response: Response, db: Session = Depends(get_db)):
    email, ip = body.email.strip().lower(), _ip(request)
    if auth.bloqueado("u:" + email) or auth.bloqueado("ip:" + ip, auth.MAX_FALHAS_IP):
        raise HTTPException(429, "muitas tentativas erradas; espere 15 minutos")
    u = db.query(Usuario).filter_by(email=email).one_or_none()
    if not u or not u.senha_hash or not senhas.confere_senha(body.senha, u.senha_hash):
        auth.registrar_falha("u:" + email)
        auth.registrar_falha("ip:" + ip)
        if auth.bloqueado("u:" + email):
            raise HTTPException(429, "muitas tentativas erradas; espere 15 minutos")
        raise HTTPException(401, "e-mail ou senha inválidos")
    if not u.email_confirmado:
        raise HTTPException(403, "confirme seu e-mail pelo link que enviamos")
    auth.limpar_falhas("u:" + email)
    if senhas.precisa_rehash(u.senha_hash):
        u.senha_hash = senhas.hash_senha(body.senha)
        db.commit()
    entrar(db, request, response, u, "local")
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    sessoes.revogar(db, sessoes.token_do_request(request))
    sessoes.apagar_cookies(response)
    return {"ok": True}


@router.post("/sair-todos")
def sair_todos(response: Response, s=Depends(sessao_atual), db: Session = Depends(get_db)):
    if s.usuario_id:
        sessoes.revogar_usuario(db, s.usuario_id)
    else:
        sessoes.revogar(db, None)
    sessoes.apagar_cookies(response)
    return {"ok": True}


class TrocaSenha(BaseModel):
    atual: str
    nova: str = Field(max_length=256)


@router.post("/senha")
def trocar_senha(body: TrocaSenha, request: Request, response: Response, s=Depends(sessao_atual),
                 db: Session = Depends(get_db)):
    u = db.get(Usuario, s.usuario_id) if s.usuario_id else None
    if not u or not u.senha_hash or not senhas.confere_senha(body.atual, u.senha_hash):
        raise HTTPException(400, "senha atual incorreta")
    if erro := senhas.problema_senha_nova(body.nova):
        raise HTTPException(400, erro)
    u.senha_hash = senhas.hash_senha(body.nova)
    db.commit()
    sessoes.revogar_usuario(db, u.id)  # derruba as outras sessões e emite uma nova para esta
    entrar(db, request, response, u, s.origem)
    return {"ok": True}
```

  - Nas rotas `/sso` (GET/PUT/DELETE), troque `dependencies=[Depends(usuario_atual)]` por `dependencies=[Depends(exige_admin)]`. O SSO por empresa é ajustado na Tarefa 7.
  - No `sso_callback`, troque temporariamente `_cookie(resp, request, email, "sso")` por:

```python
    token = sessoes.criar(db, email=email.lower(), papel="admin", origem="sso", tenant_id=pend.get("t"), ip=_ip(request))
    sessoes.gravar_cookies(resp, request, token)
```

- [ ] **Passo 8:** em `recomendacoes.py`, troque `_quem` por:

```python
def _quem(request: Request) -> str:
    s = getattr(request.state, "sessao", None)
    return s.email if s else "usuário"
```

  Remova o import de `auth` se ficar sem uso.

- [ ] **Passo 9:** rode `.venv/Scripts/python.exe -m pytest -q`. O esperado é que TODOS passem.

- [ ] **Passo 10: commit**

```bash
git add backend/app/core/sessoes.py backend/app/core/auth.py backend/app/api/deps.py backend/app/main.py backend/app/api/routes/auth.py backend/app/api/routes/recomendacoes.py backend/tests/test_auth.py
git commit -m "troca a sessão assinada por sessão no servidor, adiciona CSRF double-submit, papel leitura e login por e-mail"
```

---

### Tarefa 5: Cadastro por e-mail, confirmação, convites e usuários da empresa

**Arquivos:**
- Criar: `backend/app/core/contas.py`, `backend/app/core/email.py`, `backend/app/api/routes/cadastro.py`, `backend/app/api/routes/usuarios.py`, `backend/tests/test_cadastro.py`
- Modificar: `backend/app/core/config.py`, `backend/app/main.py` (include_router)

**Interfaces:**
- Consome: `crypto.nova_dek/embrulhar_dek`, `senhas.*`, `sessoes.*`, `routes.auth.entrar`
- Produz:
  - `contas.normalizar_email(e) -> str`
  - `contas.criar_tenant(db, nome) -> Tenant`
  - `contas.criar_usuario(db, *, tenant_id, email, papel, senha=None, google_sub=None, confirmado=False, nome=None) -> Usuario`
  - `contas.emitir_token(db, *, tipo, tenant_id, email, papel=None, usuario_id=None, horas=24) -> str`
  - `contas.ver_token(db, tipo, token) -> TokenUso | None`
  - `contas.consumir_token(db, tipo, token) -> TokenUso | None`
  - `email.enviar(para, assunto, texto) -> None`
  - Rotas: `POST /api/cadastro`, `POST /api/cadastro/confirmar`, `GET|POST /api/cadastro/convite`, `GET /api/usuarios`, `POST /api/usuarios/convites`, `PATCH|DELETE /api/usuarios/{id}`

- [ ] **Passo 1: config.** Em `Settings`:

```python
    public_url: str = "http://localhost:3000"  # base dos links de e-mail e do redirect do Google
    smtp_host: str | None = None  # Brevo: smtp-relay.brevo.com
    smtp_port: int = 587
    smtp_usuario: str | None = None
    smtp_senha: str | None = None
    smtp_remetente: str = "OptSentinel <nao-responda@optsentinel.local>"
```

- [ ] **Passo 2: teste que falha** em `backend/tests/test_cadastro.py`

```python
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.core import email as email_mod
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Tenant, Usuario
from app.main import app


def _cliente():
    c = TestClient(app)
    c.get("/api/auth/estado")
    return c


def _h(c):
    return {"x-csrf-token": c.cookies.get("os_csrf")}


def _caixa(monkeypatch):
    caixa = []
    monkeypatch.setattr(email_mod, "enviar", lambda para, assunto, texto: caixa.append((para, assunto, texto)))
    return caixa


def _token(texto):
    return texto.split("token=")[1].split()[0]


def test_cadastro_confirmacao_e_trial(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    caixa = _caixa(monkeypatch)
    c = _cliente()
    r = c.post("/api/cadastro", json={"empresa": "Hotel Mar", "email": "Dono@HotelMar.com", "senha": "senha-boa-1234"})
    assert r.status_code == 200 and len(caixa) == 1 and caixa[0][0] == "dono@hotelmar.com"
    assert c.post("/api/auth/login", json={"email": "dono@hotelmar.com", "senha": "senha-boa-1234"}).status_code == 403
    assert c.post("/api/cadastro/confirmar", json={"token": _token(caixa[0][2])}).status_code == 200
    est = c.get("/api/auth/estado").json()
    assert est["empresa"]["nome"] == "Hotel Mar" and est["empresa"]["estado"] == "trial" and est["papel"] == "admin"
    with SessionLocal() as db:
        t = db.query(Tenant).filter_by(nome="Hotel Mar").one()
        dias = (t.trial_ate.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).days
        assert 29 <= dias <= 30 and len(t.dek_cifrada) > 40
    # token de uso único
    assert c.post("/api/cadastro/confirmar", json={"token": _token(caixa[0][2])}).status_code == 400


def test_email_repetido_nao_revela_e_nao_duplica(monkeypatch):
    caixa = _caixa(monkeypatch)
    c = _cliente()
    c.post("/api/cadastro", json={"empresa": "X1", "email": "rep@x.com", "senha": "senha-boa-1234"})
    r = c.post("/api/cadastro", json={"empresa": "X2", "email": "rep@x.com", "senha": "senha-boa-1234"})
    assert r.status_code == 200  # mesma resposta: não revela que o e-mail existe
    assert "já tem conta" in caixa[1][2]
    with SessionLocal() as db:
        assert db.query(Tenant).filter(Tenant.nome.in_(["X1", "X2"])).count() == 1


def test_senha_fraca_recusada(monkeypatch):
    _caixa(monkeypatch)
    assert _cliente().post("/api/cadastro", json={"empresa": "Y", "email": "y@y.com", "senha": "curta"}).status_code == 400


def test_convite_admin_e_usuarios(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    caixa = _caixa(monkeypatch)
    adm = _cliente()
    adm.post("/api/cadastro", json={"empresa": "Conv", "email": "adm@conv.com", "senha": "senha-boa-1234"})
    adm.post("/api/cadastro/confirmar", json={"token": _token(caixa[-1][2])})
    assert adm.post("/api/usuarios/convites", json={"email": "op@conv.com", "papel": "leitura"}, headers=_h(adm)).status_code == 200
    tok = _token(caixa[-1][2])
    novo = _cliente()
    assert novo.get(f"/api/cadastro/convite?token={tok}").json() == {"empresa": "Conv", "email": "op@conv.com"}
    assert novo.post("/api/cadastro/convite", json={"token": tok, "senha": "senha-boa-1234"}).status_code == 200
    assert novo.get("/api/auth/estado").json()["papel"] == "leitura"
    assert novo.post("/api/usuarios/convites", json={"email": "z@conv.com", "papel": "admin"}, headers=_h(novo)).status_code == 403
    # a lista só traz usuários desta empresa (há usuários do Lab no banco, criados por outros testes)
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=1, email="de-fora@lab.com", papel="admin", email_confirmado=True)); db.commit()
        id_fora = db.query(Usuario).filter_by(email="de-fora@lab.com").one().id
    emails = {u["email"] for u in adm.get("/api/usuarios").json()}
    assert emails == {"adm@conv.com", "op@conv.com"}
    assert adm.delete(f"/api/usuarios/{id_fora}", headers=_h(adm)).status_code == 404
```

- [ ] **Passo 3:** rode `.venv/Scripts/python.exe -m pytest tests/test_cadastro.py -q`. O esperado é FALHA (404 nas rotas).

- [ ] **Passo 4: `backend/app/core/email.py`**

```python
"""E-mail por SMTP (Brevo ou qualquer outro). Sem SMTP_HOST, só registra no log (dev)."""
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

log = logging.getLogger(__name__)


def enviar(para: str, assunto: str, texto: str) -> None:
    if not settings.smtp_host:
        log.warning("SMTP não configurado; e-mail para %s | %s\n%s", para, assunto, texto)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_remetente, para, assunto
    msg.set_content(texto)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
        s.starttls()
        if settings.smtp_usuario:
            s.login(settings.smtp_usuario, settings.smtp_senha or "")
        s.send_message(msg)
```

- [ ] **Passo 5: `backend/app/core/contas.py`**

```python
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
```

- [ ] **Passo 6: `backend/app/api/routes/cadastro.py`**

```python
"""Cadastro self-service por e-mail, confirmação e aceite de convite."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes.auth import entrar
from app.core import contas, email, senhas
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Tenant, Usuario

router = APIRouter()


class CadastroIn(BaseModel):
    empresa: str = Field(min_length=2, max_length=160)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    senha: str = Field(max_length=256)


@router.post("")
def cadastrar(body: CadastroIn, db: Session = Depends(get_db)):
    if erro := senhas.problema_senha_nova(body.senha):
        raise HTTPException(400, erro)
    em = contas.normalizar_email(body.email)
    resposta = {"ok": True, "mensagem": "Enviamos um link de confirmação para o seu e-mail."}
    if db.query(Usuario).filter_by(email=em).first():
        # mesma resposta para não revelar quem tem conta; o dono do e-mail é avisado
        email.enviar(em, "OptSentinel: você já tem conta",
                     f"Alguém tentou criar uma conta com este e-mail, mas você já tem conta. Entre em {settings.public_url}/login")
        return resposta
    t = contas.criar_tenant(db, body.empresa)
    u = contas.criar_usuario(db, tenant_id=t.id, email=em, papel="admin", senha=body.senha)
    tok = contas.emitir_token(db, tipo="confirmar", tenant_id=t.id, email=em, usuario_id=u.id, horas=24)
    email.enviar(em, "OptSentinel: confirme seu e-mail",
                 f"Confirme seu e-mail para começar o teste de {settings.trial_dias} dias:\n"
                 f"{settings.public_url}/confirmar?token={tok} \n\nO link vale por 24 horas.")
    return resposta


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=128)


@router.post("/confirmar")
def confirmar(body: TokenIn, request: Request, response: Response, db: Session = Depends(get_db)):
    t = contas.consumir_token(db, "confirmar", body.token)
    u = t and db.get(Usuario, t.usuario_id)
    if not u:
        raise HTTPException(400, "link inválido ou expirado")
    u.email_confirmado = True
    db.commit()
    entrar(db, request, response, u, "local")
    return {"ok": True}


@router.get("/convite")
def ver_convite(token: str, db: Session = Depends(get_db)):
    t = contas.ver_token(db, "convite", token)
    if not t:
        raise HTTPException(400, "convite inválido ou expirado")
    return {"empresa": db.get(Tenant, t.tenant_id).nome, "email": t.email}


class ConviteIn(TokenIn):
    senha: str = Field(max_length=256)
    nome: str | None = Field(None, max_length=160)


@router.post("/convite")
def aceitar_convite(body: ConviteIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if erro := senhas.problema_senha_nova(body.senha):
        raise HTTPException(400, erro)
    t = contas.consumir_token(db, "convite", body.token)
    if not t:
        raise HTTPException(400, "convite inválido ou expirado")
    if db.query(Usuario).filter_by(email=t.email).first():
        raise HTTPException(409, "esse e-mail já tem conta")
    u = contas.criar_usuario(db, tenant_id=t.tenant_id, email=t.email, papel=t.papel or "leitura", senha=body.senha,
                             confirmado=True, nome=body.nome)
    db.commit()
    entrar(db, request, response, u, "local")
    return {"ok": True}
```

- [ ] **Passo 7: `backend/app/api/routes/usuarios.py`**

```python
"""Usuários da empresa (só admin). Usuario não tem TenantMixin: o filtro por tenant aqui é explícito."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import exige_admin
from app.core import contas, email, sessoes
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Tenant, Usuario

router = APIRouter()
PAPEIS = "^(admin|leitura)$"


def _out(u: Usuario) -> dict:
    return {"id": u.id, "email": u.email, "nome": u.nome, "papel": u.papel, "google": bool(u.google_sub),
            "criado_em": u.criado_em.isoformat()}


def _do_tenant(db: Session, s, uid: int) -> Usuario:
    u = db.get(Usuario, uid)
    if not u or u.tenant_id != s.tenant_id:
        raise HTTPException(404, "usuário não encontrado")
    return u


@router.get("")
def listar(s=Depends(exige_admin), db: Session = Depends(get_db)):
    return [_out(u) for u in db.query(Usuario).filter_by(tenant_id=s.tenant_id).order_by(Usuario.email)]


class ConviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    papel: str = Field(pattern=PAPEIS)


@router.post("/convites")
def convidar(body: ConviteIn, s=Depends(exige_admin), db: Session = Depends(get_db)):
    em = contas.normalizar_email(body.email)
    if db.query(Usuario).filter_by(email=em).first():
        raise HTTPException(409, "esse e-mail já tem conta")
    tok = contas.emitir_token(db, tipo="convite", tenant_id=s.tenant_id, email=em, papel=body.papel, horas=72)
    empresa = db.get(Tenant, s.tenant_id).nome
    email.enviar(em, f"Convite para {empresa} no OptSentinel",
                 f"{s.email} convidou você para {empresa}.\nAceite em: {settings.public_url}/convite?token={tok} \n"
                 "O convite vale por 72 horas.")
    return {"ok": True}


class PapelIn(BaseModel):
    papel: str = Field(pattern=PAPEIS)


@router.patch("/{uid}")
def mudar_papel(uid: int, body: PapelIn, s=Depends(exige_admin), db: Session = Depends(get_db)):
    u = _do_tenant(db, s, uid)
    if u.id == s.usuario_id:
        raise HTTPException(400, "você não pode mudar o seu próprio papel")
    u.papel = body.papel
    db.commit()
    sessoes.revogar_usuario(db, u.id)  # o papel novo vale no próximo login
    return _out(u)


@router.delete("/{uid}", status_code=204)
def remover(uid: int, s=Depends(exige_admin), db: Session = Depends(get_db)):
    u = _do_tenant(db, s, uid)
    if u.id == s.usuario_id:
        raise HTTPException(400, "você não pode remover a si mesmo")
    db.delete(u)
    db.commit()
```

- [ ] **Passo 8:** em `main.py`, importe `cadastro, usuarios` e acrescente:

```python
app.include_router(cadastro.router, prefix="/api/cadastro")
app.include_router(usuarios.router, prefix="/api/usuarios")
```

- [ ] **Passo 9:** rode `.venv/Scripts/python.exe -m pytest -q`. O esperado é que TODOS passem.

- [ ] **Passo 10: commit**

```bash
git add backend/app/core/contas.py backend/app/core/email.py backend/app/core/config.py backend/app/api/routes/cadastro.py backend/app/api/routes/usuarios.py backend/app/main.py backend/tests/test_cadastro.py
git commit -m "adiciona cadastro self-service com trial, confirmação de e-mail, convites e gestão de usuários"
```

---

### Tarefa 6: Login e cadastro com Google (OIDC + PKCE)

**Arquivos:**
- Criar: `backend/app/api/routes/google.py`, `backend/tests/test_google.py`
- Modificar: `backend/app/core/config.py`, `backend/app/main.py` (include_router com prefix `/api`)

**Interfaces:**
- Consome: `auth.assinar/verificar/_unb64`, `contas.*`, `routes.auth.entrar`, `sessoes.https`
- Produz:
  - `GET /api/auth/google/login?convite=<token>`
  - `GET /api/auth/google/callback`
  - `POST /api/cadastro/google {empresa}`
  - `google.pkce() -> (verifier, challenge)`

- [ ] **Passo 1: config.**

```python
    google_client_id: str | None = None
    google_client_secret: str | None = None
```

- [ ] **Passo 2: teste que falha** em `backend/tests/test_google.py`

```python
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.api.routes import google
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.models import Usuario
from app.main import app


def _jwt(claims):
    b = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{b({'alg': 'RS256'})}.{b(claims)}.assinatura"


def _fluxo(monkeypatch, email, sub, verificado=True, nonce_errado=False):
    monkeypatch.setattr(settings, "google_client_id", "cid")
    monkeypatch.setattr(settings, "google_client_secret", "csec")
    c = TestClient(app, follow_redirects=False)
    r = c.get("/api/auth/google/login")
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["client_id"] == ["cid"]
    enviado = {}

    class Resp:
        def raise_for_status(self): pass
        def json(self):
            return {"id_token": _jwt({"iss": "https://accounts.google.com", "aud": "cid", "sub": sub, "email": email,
                                      "email_verified": verificado, "exp": time.time() + 300,
                                      "nonce": "x" if nonce_errado else q["nonce"][0], "name": "Fulano"})}

    def post(url, data=None, **kw):
        enviado.update(data)
        return Resp()

    monkeypatch.setattr(google.httpx, "post", post)
    r = c.get(f"/api/auth/google/callback?code=abc&state={q['state'][0]}")
    # o verifier enviado corresponde ao challenge da ida
    desafio = base64.urlsafe_b64encode(hashlib.sha256(enviado["code_verifier"].encode()).digest()).decode().rstrip("=")
    assert desafio == q["code_challenge"][0]
    return c, r


def test_google_cadastra_empresa_nova(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    c, r = _fluxo(monkeypatch, "g@novo.com", "sub-1")
    assert r.status_code in (302, 307) and r.headers["location"].endswith("/cadastro/empresa")
    c.get("/api/auth/estado")
    r = c.post("/api/cadastro/google", json={"empresa": "Novo SA"}, headers={"x-csrf-token": c.cookies.get("os_csrf")})
    assert r.status_code == 200
    est = c.get("/api/auth/estado").json()
    assert est["empresa"]["nome"] == "Novo SA" and est["origem"] == "google"
    with SessionLocal() as db:
        u = db.query(Usuario).filter_by(email="g@novo.com").one()
        assert u.google_sub == "sub-1" and u.email_confirmado and u.senha_hash is None


def test_google_login_existente(monkeypatch):
    monkeypatch.setattr(settings, "auth_enabled", True)
    with SessionLocal() as db:
        db.add(Usuario(tenant_id=1, email="ja@lab.com", papel="admin", email_confirmado=True)); db.commit()
    c, r = _fluxo(monkeypatch, "ja@lab.com", "sub-2")
    assert r.headers["location"].endswith("/dashboard")
    assert c.get("/api/auth/estado").json()["empresa"]["slug"] == "lab"


def test_google_recusa_email_nao_verificado_e_nonce(monkeypatch):
    _, r = _fluxo(monkeypatch, "x@x.com", "sub-3", verificado=False)
    assert "/login?erro=" in r.headers["location"]
    _, r = _fluxo(monkeypatch, "x@x.com", "sub-3", nonce_errado=True)
    assert "/login?erro=" in r.headers["location"]
```

- [ ] **Passo 3:** rode `.venv/Scripts/python.exe -m pytest tests/test_google.py -q`. O esperado é FALHA.

- [ ] **Passo 4: `backend/app/api/routes/google.py`**

```python
"""Entrar/cadastrar com Google: OpenID Connect, authorization code + PKCE (S256), state e nonce.

O id_token vem direto do token endpoint por TLS, autenticado com o client secret (OIDC Core 3.1.3.7):
conferimos iss, aud, exp, nonce e email_verified.
"""
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.routes.auth import entrar
from app.core import auth, contas, sessoes
from app.core.config import settings
from app.core.db import get_db
from app.core.models import Usuario

router = APIRouter()
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EMISSORES = {"https://accounts.google.com", "accounts.google.com"}
COOKIE_IDA, COOKIE_NOVO = "os_google", "os_google_novo"


def pkce() -> tuple[str, str]:
    v = secrets.token_urlsafe(48)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().rstrip("=")


def _redirect_uri() -> str:
    return settings.public_url.rstrip("/") + "/api/auth/google/callback"


def _erro(msg: str) -> RedirectResponse:
    return RedirectResponse("/login?" + urlencode({"erro": msg}))


@router.get("/auth/google/login")
def google_login(request: Request, convite: str | None = None):
    if not settings.google_client_id:
        raise HTTPException(404, "login com Google não configurado")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = pkce()
    url = AUTH_URL + "?" + urlencode({
        "client_id": settings.google_client_id, "redirect_uri": _redirect_uri(), "response_type": "code",
        "scope": "openid email profile", "state": state, "nonce": nonce, "code_challenge": challenge,
        "code_challenge_method": "S256", "prompt": "select_account"})
    resp = RedirectResponse(url)
    resp.set_cookie(COOKIE_IDA, auth.assinar({"s": state, "n": nonce, "v": verifier, "c": convite}, 600), max_age=600,
                    httponly=True, samesite="lax", secure=sessoes.https(request), path="/")
    return resp


@router.get("/auth/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    ida = auth.verificar(request.cookies.get(COOKIE_IDA))
    if error:
        return _erro("login com Google cancelado")
    if not ida or not code or not secrets.compare_digest(state, ida["s"]):
        return _erro("sessão de login expirada; tente de novo")
    try:
        r = httpx.post(TOKEN_URL, timeout=15, data={
            "grant_type": "authorization_code", "code": code, "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret, "redirect_uri": _redirect_uri(),
            "code_verifier": ida["v"]})
        r.raise_for_status()
        c = json.loads(auth._unb64(r.json()["id_token"].split(".")[1]))
    except Exception:  # noqa: BLE001
        return _erro("falha ao falar com o Google")
    if (c.get("iss") not in EMISSORES or c.get("aud") != settings.google_client_id or c.get("exp", 0) < time.time()
            or c.get("nonce") != ida["n"] or c.get("email_verified") is not True or not c.get("email")):
        return _erro("login do Google inválido ou e-mail não verificado")
    em, sub = contas.normalizar_email(c["email"]), str(c["sub"])

    if ida.get("c"):  # aceitando convite com a conta Google
        t = contas.consumir_token(db, "convite", ida["c"])
        if not t or t.email != em:
            return _erro("convite inválido ou para outro e-mail")
        if db.query(Usuario).filter_by(email=em).first():
            return _erro("esse e-mail já tem conta")
        u = contas.criar_usuario(db, tenant_id=t.tenant_id, email=em, papel=t.papel or "leitura", google_sub=sub,
                                 confirmado=True, nome=c.get("name"))
        db.commit()
        resp = RedirectResponse("/dashboard")
        entrar(db, request, resp, u, "google")
        resp.delete_cookie(COOKIE_IDA, path="/")
        return resp

    u = db.query(Usuario).filter((Usuario.google_sub == sub) | (Usuario.email == em)).first()
    if u:
        if u.google_sub and u.google_sub != sub:
            return _erro("esse e-mail está ligado a outra conta Google")
        u.google_sub, u.email_confirmado = sub, True
        db.commit()
        resp = RedirectResponse("/dashboard")
        entrar(db, request, resp, u, "google")
    else:
        resp = RedirectResponse("/cadastro/empresa")
        resp.set_cookie(COOKIE_NOVO, auth.assinar({"e": em, "s": sub, "n": c.get("name")}, 1800), max_age=1800,
                        httponly=True, samesite="lax", secure=sessoes.https(request), path="/")
    resp.delete_cookie(COOKIE_IDA, path="/")
    return resp


class EmpresaIn(BaseModel):
    empresa: str = Field(min_length=2, max_length=160)


@router.post("/cadastro/google")
def cadastro_google(body: EmpresaIn, request: Request, response: Response, db: Session = Depends(get_db)):
    p = auth.verificar(request.cookies.get(COOKIE_NOVO))
    if not p:
        raise HTTPException(400, "entre com o Google de novo")
    if db.query(Usuario).filter((Usuario.email == p["e"]) | (Usuario.google_sub == p["s"])).first():
        raise HTTPException(409, "essa conta Google já tem cadastro; faça login")
    t = contas.criar_tenant(db, body.empresa)
    u = contas.criar_usuario(db, tenant_id=t.id, email=p["e"], papel="admin", google_sub=p["s"], confirmado=True,
                             nome=p.get("n"))
    db.commit()
    entrar(db, request, response, u, "google")
    response.delete_cookie(COOKIE_NOVO, path="/")
    return {"ok": True}
```

- [ ] **Passo 5:** em `main.py`, importe `google` e acrescente `app.include_router(google.router, prefix="/api")`.

- [ ] **Passo 6:** rode `.venv/Scripts/python.exe -m pytest -q`. O esperado é que TODOS passem.

- [ ] **Passo 7: commit**

```bash
git add backend/app/api/routes/google.py backend/app/core/config.py backend/app/main.py backend/tests/test_google.py
git commit -m "adiciona entrar e cadastrar com Google (OIDC com PKCE, nonce e e-mail verificado)"
```

---

### Tarefa 7: SSO por empresa (com PKCE), scheduler por empresa e webhook no Lab

**Arquivos:**
- Modificar: `backend/app/api/routes/auth.py` (`sso_login`, `sso_callback`), `backend/app/core/scheduler.py`, `backend/app/api/routes/ia.py:41-45`, `backend/app/api/routes/incidents.py:36`
- Criar: `backend/tests/test_por_empresa.py`

**Interfaces:**
- Consome: `google.pkce()`, `tenancy.usar_tenant`, `models.Tenant`
- Produz:
  - `GET /api/auth/sso/login?empresa=<slug>`
  - `scheduler.por_empresa(fn) -> Callable[[], None]`
  - `scheduler.ESTADOS_COLETA = ("trial", "ativo", "carencia")`

- [ ] **Passo 1: teste que falha** em `backend/tests/test_por_empresa.py`

```python
from app.core import scheduler
from app.core.db import SessionLocal
from app.core.models import Tenant
from app.core.tenancy import tenant_atual


def test_job_roda_uma_vez_por_empresa_ativa():
    with SessionLocal() as db:
        db.add(Tenant(id=950, nome="Ativa", slug="ativa-950", estado="trial", dek_cifrada=b""))
        db.add(Tenant(id=951, nome="Bloq", slug="bloq-951", estado="bloqueado", dek_cifrada=b""))
        db.commit()
    vistos = []
    scheduler.por_empresa(lambda: vistos.append(tenant_atual()))()
    assert 950 in vistos and 1 in vistos and 951 not in vistos


def test_erro_numa_empresa_nao_para_as_outras():
    vistos = []

    def job():
        vistos.append(tenant_atual())
        raise RuntimeError("falhou")

    scheduler.por_empresa(job)()
    assert len(vistos) >= 2
```

- [ ] **Passo 2:** rode `.venv/Scripts/python.exe -m pytest tests/test_por_empresa.py -q`. O esperado é FALHA (`por_empresa` inexistente).

- [ ] **Passo 3: scheduler.** Em `backend/app/core/scheduler.py`:

```python
from app.core.models import Tenant
from app.core.tenancy import usar_tenant

ESTADOS_COLETA = ("trial", "ativo", "carencia")


def por_empresa(fn):
    """Roda o job uma vez por empresa ativa, com o tenant no contexto. Erro numa empresa não para as outras."""
    def rodar():
        with SessionLocal() as db:
            ids = db.scalars(select(Tenant.id).where(Tenant.estado.in_(ESTADOS_COLETA)).order_by(Tenant.id)).all()
        for tid in ids:
            with usar_tenant(tid):
                try:
                    fn()
                except Exception:
                    log.exception("job %s falhou na empresa %s", getattr(fn, "__name__", fn), tid)
    rodar.__name__ = f"por_empresa_{getattr(fn, '__name__', 'job')}"
    return rodar
```

  Em `start_scheduler`, registre `por_empresa(collect_all)`, `por_empresa(collect_zabbix)` e `por_empresa(analise_ia_diaria)` no lugar das funções diretas.

- [ ] **Passo 4: thread da IA.** Em `ia.py`, `_analisar_em_segundo_plano` precisa levar o tenant para a thread:

```python
import contextvars
...
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(rodar,), daemon=True).start()
```

- [ ] **Passo 5: webhook de incidentes.**
  - Em `incidents.py`, a função `webhook` roda o corpo dentro de `with usar_tenant(settings.tenant_webhook):`, depois da checagem do token.
  - Comentário: `# ponytail: WEBHOOK_TOKEN global cai no Lab; o coletor (plano 2) traz token por empresa`.
  - A sessão só abre a transação na primeira query, então o `after_begin` já vê o tenant.

- [ ] **Passo 6: SSO por empresa com PKCE.** Em `auth.py`:

```python
from app.api.routes.google import pkce
...
@router.get("/sso/login")
def sso_login(request: Request, empresa: str, db: Session = Depends(get_db)):
    t = db.query(Tenant).filter_by(slug=empresa).one_or_none()
    if not t:
        raise HTTPException(404, "empresa não encontrada")
    with usar_tenant(t.id):
        cfg = ler(db, "sso")
    if not cfg or not cfg.get("ativo"):
        raise HTTPException(404, "SSO não configurado")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = pkce()
    url = _descoberta(cfg)["authorization_endpoint"] + "?" + urlencode({
        "client_id": cfg["client_id"], "response_type": "code", "scope": "openid email profile",
        "redirect_uri": _base(request, cfg) + "/api/auth/sso/callback", "state": state, "nonce": nonce,
        "response_mode": "query", "code_challenge": challenge, "code_challenge_method": "S256"})
    resp = RedirectResponse(url)
    resp.set_cookie(COOKIE_SSO, auth.assinar({"s": state, "n": nonce, "v": verifier, "t": t.id}, 600), max_age=600,
                    httponly=True, samesite="lax", secure=sessoes.https(request), path="/")
    return resp
```

  No `sso_callback`:
  - leia o tenant de `pend["t"]` e faça `with usar_tenant(pend["t"]): cfg = ler(db, "sso") or {}` (troque a linha `cfg = ler(db, "sso") or {}` do início pelo bloco depois de validar o `pend`);
  - acrescente `"code_verifier": pend["v"]` no POST do token endpoint;
  - a criação da sessão (Tarefa 4) já usa `tenant_id=pend.get("t")`.

  Remova a função `_https` (substituída por `sessoes.https`).

- [ ] **Passo 7:** rode `.venv/Scripts/python.exe -m pytest -q`. O esperado é que TODOS passem.

- [ ] **Passo 8: commit**

```bash
git add backend/app/api/routes/auth.py backend/app/core/scheduler.py backend/app/api/routes/ia.py backend/app/api/routes/incidents.py backend/tests/test_por_empresa.py
git commit -m "roda coleta e IA por empresa, SSO por empresa com PKCE e webhook no tenant Lab"
```

---

### Tarefa 8: Migration 0007 (schema, Lab, nova cifragem, RLS, papel os_app) + testes no Postgres

**Arquivos:**
- Criar: `backend/alembic/versions/0007_multitenant.py`, `backend/tests/test_pg_rls.py`, `infra/test-pg.sh`
- Modificar: `backend/alembic/env.py`, `backend/app/core/config.py` (`migrate_database_url: str | None = None`, `app_db_password: str | None = None`), `backend/tests/conftest.py` (marcador `pg`)

**Interfaces:**
- Consome: `crypto.nova_dek/embrulhar_dek/cifrar/decifrar_legado`
- Produz:
  - variáveis de ambiente `MIGRATE_DATABASE_URL` e `APP_DB_PASSWORD`;
  - papel `os_app`;
  - policy `tenant_isolamento` nas tabelas de domínio.

- [ ] **Passo 1: `alembic/env.py`** usa a URL de migração (dona do schema) quando existir:

```python
from alembic import context
from sqlalchemy import create_engine

from app.core.config import settings
from app.core.models import Base

engine = create_engine(settings.migrate_database_url or settings.database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
```

- [ ] **Passo 2: `backend/alembic/versions/0007_multitenant.py`**

```python
"""multi-tenant: empresas, usuários, sessões, tokens; tenant_id + RLS; Lab = tenant 1; AES-256-GCM; papel os_app

Revision ID: 0007
Revises: 0006
"""
import json

import sqlalchemy as sa
from alembic import op

from app.core import crypto
from app.core.config import settings

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TABELAS = ["hypervisor_connections", "hosts", "virtual_machines", "metrics", "incidents", "recommendations",
           "app_settings"]
POLICY = "tenant_id = NULLIF(current_setting('app.tenant', true), '')::int"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # ponytail: só Postgres (produção). Em dev com SQLite, apague o .db e rode de novo do zero.
        raise RuntimeError("a migration 0007 exige PostgreSQL")

    op.create_table("tenants",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("nome", sa.String(160), nullable=False),
        sa.Column("slug", sa.String(64), nullable=False, unique=True),
        sa.Column("estado", sa.String(16), nullable=False), sa.Column("trial_ate", sa.DateTime(timezone=True)),
        sa.Column("dek_cifrada", sa.LargeBinary, nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("usuarios",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id", ondelete="CASCADE"), index=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True), sa.Column("nome", sa.String(160)),
        sa.Column("senha_hash", sa.String(255)), sa.Column("google_sub", sa.String(64), unique=True),
        sa.Column("papel", sa.String(16), nullable=False),
        sa.Column("email_confirmado", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("sessoes",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="CASCADE"), index=True),
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id", ondelete="CASCADE"), index=True),
        sa.Column("email", sa.String(255), nullable=False), sa.Column("papel", sa.String(16), nullable=False),
        sa.Column("origem", sa.String(16), nullable=False), sa.Column("ip", sa.String(64)),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ultimo_uso", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("tokens_uso",
        sa.Column("id", sa.Integer, primary_key=True), sa.Column("tipo", sa.String(16), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("tenant_id", sa.Integer, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False), sa.Column("papel", sa.String(16)),
        sa.Column("usuario_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="CASCADE")),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("usado_em", sa.DateTime(timezone=True)))

    # Lab = empresa 1, dona de tudo que já existe
    dek = crypto.nova_dek()
    bind.execute(sa.text("INSERT INTO tenants (id, nome, slug, estado, dek_cifrada) VALUES (1, 'Lab', 'lab', 'ativo', :d)"),
                 {"d": crypto.embrulhar_dek(dek, 1)})
    bind.execute(sa.text("SELECT setval(pg_get_serial_sequence('tenants', 'id'), 1)"))

    for t in TABELAS:
        op.execute(f"ALTER TABLE {t} ADD COLUMN tenant_id integer NOT NULL DEFAULT 1 "
                   f"REFERENCES tenants(id) ON DELETE CASCADE")
        op.execute(f"ALTER TABLE {t} ALTER COLUMN tenant_id DROP DEFAULT")
        if t != "metrics":  # métricas já são filtradas por vm_id/tempo; índice extra só custaria escrita
            op.create_index(f"ix_{t}_tenant_id", t, ["tenant_id"])

    op.drop_constraint("uq_incidents_origem_external_id", "incidents", type_="unique")
    op.create_unique_constraint("uq_incidents_tenant_origem_external_id", "incidents", ["tenant_id", "origem", "external_id"])
    op.execute("ALTER TABLE app_settings DROP CONSTRAINT app_settings_pkey")
    op.create_primary_key("app_settings_pkey", "app_settings", ["tenant_id", "chave"])

    # usuários do JSON antigo -> tabela usuarios (hash scrypt; vira Argon2id no próximo login)
    row = bind.execute(sa.text("SELECT valor_criptografado FROM app_settings WHERE chave = 'usuarios'")).first()
    if row:
        for login, dados in crypto.decifrar_legado(row[0]).items():
            bind.execute(sa.text("INSERT INTO usuarios (tenant_id, email, senha_hash, papel, email_confirmado) "
                                 "VALUES (1, :e, :h, 'admin', true)"), {"e": login.strip().lower(), "h": dados["hash"]})
        bind.execute(sa.text("DELETE FROM app_settings WHERE chave = 'usuarios'"))

    # Fernet -> AES-256-GCM com a DEK do Lab
    for id_, blob in bind.execute(sa.text("SELECT id, credenciais_criptografadas FROM hypervisor_connections")).all():
        bind.execute(sa.text("UPDATE hypervisor_connections SET credenciais_criptografadas = :b WHERE id = :i"),
                     {"b": crypto.cifrar(dek, crypto.decifrar_legado(bytes(blob)), 1, "conexao"), "i": id_})
    for chave, blob in bind.execute(sa.text("SELECT chave, valor_criptografado FROM app_settings")).all():
        bind.execute(sa.text("UPDATE app_settings SET valor_criptografado = :b WHERE tenant_id = 1 AND chave = :c"),
                     {"b": crypto.cifrar(dek, crypto.decifrar_legado(bytes(blob)), 1, f"setting:{chave}"), "c": chave})

    # RLS: o app conecta como os_app (não dono das tabelas), então as policies valem sem FORCE;
    # o dono do schema (migrações) continua enxergando tudo.
    for t in TABELAS:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY tenant_isolamento ON {t} USING ({POLICY}) WITH CHECK ({POLICY})")

    if settings.app_db_password:
        senha = settings.app_db_password.replace("'", "''")
        op.execute(f"""DO $$ BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'os_app') THEN
                CREATE ROLE os_app LOGIN PASSWORD '{senha}' NOSUPERUSER NOBYPASSRLS;
            END IF; END $$""")
        op.execute("GRANT USAGE ON SCHEMA public TO os_app")
        op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO os_app")
        op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO os_app")
        op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO os_app")
        op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO os_app")


def downgrade() -> None:
    raise RuntimeError("0007 não tem volta: restaure o backup feito antes do deploy")
```

- [ ] **Passo 3: teste de Postgres** em `backend/tests/test_pg_rls.py`. Ele só roda com `TEST_PG_URL` (dono) e `TEST_PG_APP_URL` (os_app):

```python
"""RLS de verdade: mesmo SEM o filtro do ORM, o papel os_app não lê nem grava em outra empresa."""
import os

import pytest
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.skipif(not os.environ.get("TEST_PG_APP_URL"), reason="sem Postgres de teste")


def _con(tenant):
    eng = create_engine(os.environ["TEST_PG_APP_URL"])
    c = eng.connect()
    c.execute(text("SELECT set_config('app.tenant', :t, false)"), {"t": str(tenant) if tenant else ""})
    return c


def test_rls_isola_sem_filtro_do_orm():
    dono = create_engine(os.environ["TEST_PG_URL"]).connect()
    dono.execute(text("INSERT INTO tenants (id, nome, slug, estado, dek_cifrada) VALUES (2, 'B', 'b', 'trial', '\\x00') "
                      "ON CONFLICT DO NOTHING"))
    dono.execute(text("INSERT INTO hypervisor_connections (tipo, nome, host, porta, credenciais_criptografadas, "
                      "verificar_ssl, ativo, criado_em, tenant_id) VALUES ('proxmox','da-B','h',1,'\\x00',true,true,now(),2)"))
    dono.commit()

    a = _con(1)
    assert a.execute(text("SELECT count(*) FROM hypervisor_connections WHERE nome='da-B'")).scalar() == 0
    assert a.execute(text("UPDATE hypervisor_connections SET nome='x' WHERE nome='da-B'")).rowcount == 0
    with pytest.raises(Exception):  # WITH CHECK: não grava linha de outra empresa
        a.execute(text("INSERT INTO hypervisor_connections (tipo, nome, host, porta, credenciais_criptografadas, "
                       "verificar_ssl, ativo, criado_em, tenant_id) VALUES ('proxmox','intrusa','h',1,'\\x00',true,true,now(),2)"))
    a.rollback()

    assert _con(None).execute(text("SELECT count(*) FROM hypervisor_connections")).scalar() == 0  # sem tenant: nada
    assert _con(2).execute(text("SELECT count(*) FROM hypervisor_connections WHERE nome='da-B'")).scalar() == 1


def test_metrics_hypertable_tem_rls():
    a = _con(1)
    assert a.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname='metrics'")).scalar() is True
```

- [ ] **Passo 4: `infra/test-pg.sh`.** Sobe um Timescale descartável, roda as migrations como dono e roda o teste como `os_app`. É executado na .202, que tem Docker:

```bash
#!/bin/sh
# Testa migrations + RLS num Postgres/Timescale descartável. Uso (na raiz do repo): sh infra/test-pg.sh
set -e
REDE=os-test-$$
docker network create $REDE >/dev/null
trap 'docker rm -f os-test-db >/dev/null 2>&1; docker network rm $REDE >/dev/null 2>&1' EXIT
docker run -d --name os-test-db --network $REDE -e POSTGRES_PASSWORD=dono -e POSTGRES_DB=os timescale/timescaledb:latest-pg16 >/dev/null
until docker exec os-test-db pg_isready -U postgres >/dev/null 2>&1; do sleep 1; done
sleep 2
CHAVE=$(python3 -c "from base64 import b64encode; import os; print(b64encode(os.urandom(32)).decode())")
docker run --rm --network $REDE -v "$PWD/backend:/app" -w /app \
  -e ENCRYPTION_KEY=$(python3 -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())") \
  -e MASTER_KEYS="1:$CHAVE" -e APP_DB_PASSWORD=app \
  -e DATABASE_URL=postgresql+psycopg://os_app:app@os-test-db/os \
  -e MIGRATE_DATABASE_URL=postgresql+psycopg://postgres:dono@os-test-db/os \
  -e TEST_PG_URL=postgresql+psycopg://postgres:dono@os-test-db/os \
  -e TEST_PG_APP_URL=postgresql+psycopg://os_app:app@os-test-db/os \
  python:3.12-slim sh -c "pip install -q -r requirements.txt && alembic upgrade head && python -m pytest -q tests/test_pg_rls.py"
```

  > O `conftest.py` força `DATABASE_URL` para SQLite. Os testes de Postgres usam só `TEST_PG_*` e motores próprios, então não há conflito.

- [ ] **Passo 5:** rode `.venv/Scripts/python.exe -m pytest -q` localmente. O esperado é que TODOS passem, com `test_pg_rls` em **skip**.

- [ ] **Passo 6: rodar no Postgres de verdade.** Copie o repo para a .202 (`git push` e depois `git pull` lá, ou `scp`) e rode `sh infra/test-pg.sh`. O esperado: a migration aplica sem erro e `2 passed`.
  - **Se o `metrics` (hypertable) recusar RLS:** remova `"metrics"` do laço de RLS (mantenha a coluna) e anote no spec que as métricas dependem do filtro do ORM e da FK para a VM.
  - **Se der certo:** siga em frente.

- [ ] **Passo 7: commit**

```bash
git add backend/alembic/env.py backend/alembic/versions/0007_multitenant.py backend/app/core/config.py backend/tests/test_pg_rls.py infra/test-pg.sh
git commit -m "adiciona migration multi-tenant: Lab como empresa 1, AES-256-GCM, RLS por empresa e papel os_app"
```

---

### Tarefa 9: Frontend: CSRF, cookies novos, CSP com nonce, login, cadastro, convite e usuários

**Arquivos:**
- Modificar: `frontend/src/lib/api.ts`, `frontend/src/proxy.ts`, `frontend/next.config.mjs`, `frontend/src/app/layout.tsx`, `frontend/src/app/login/page.tsx`, `frontend/src/app/settings/page.tsx`
- Criar: `frontend/src/app/cadastro/page.tsx`, `frontend/src/app/cadastro/empresa/page.tsx`, `frontend/src/app/confirmar/page.tsx`, `frontend/src/app/convite/page.tsx`, `frontend/src/app/settings/usuarios.tsx`

**Interfaces:**
- Consome: as rotas das Tarefas 4 a 7 e `GET /api/auth/estado` → `{logado, email, papel, origem, empresa:{nome,slug,estado,trial_ate}, sso:{ativo,nome}, google, cadastro_aberto}`
- Produz: as telas `/login`, `/cadastro`, `/cadastro/empresa`, `/confirmar`, `/convite` e a aba Usuários.

- [ ] **Passo 1: `api.ts`.** Envia o CSRF em toda escrita. Acrescente no topo e use em `api()`:

```ts
function csrf(): Record<string, string> {
  if (typeof document === "undefined") return {};
  const m = document.cookie.match(/(?:^|; )os_csrf=([^;]+)/);
  return m ? { "x-csrf-token": decodeURIComponent(m[1]) } : {};
}
```

  Em `headers`, use: `{ "Content-Type": "application/json", ...(init?.method && init.method !== "GET" ? csrf() : {}), ...init?.headers }`.

- [ ] **Passo 2: `proxy.ts`.** Cookies novos, rotas públicas e CSP com nonce:

```ts
import { NextResponse, type NextRequest } from "next/server";

const SEGUROS = new Set(["GET", "HEAD", "OPTIONS"]);
const PUBLICAS = ["/login", "/cadastro", "/confirmar", "/convite"];

export function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;

  if (pathname.startsWith("/api")) {
    const origem = req.headers.get("origin");
    if (!SEGUROS.has(req.method) && origem && new URL(origem).host !== req.headers.get("host")) {
      return NextResponse.json({ detail: "origem não permitida" }, { status: 403 });
    }
    return;
  }

  const logado = req.cookies.has("__Host-os_sessao") || req.cookies.has("os_sessao");
  if (!logado && !PUBLICAS.some((p) => pathname === p || pathname.startsWith(p + "/"))) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    return NextResponse.redirect(url);
  }

  // CSP estrita: scripts só com o nonce desta resposta (Next aplica o nonce sozinho nos scripts dele)
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV !== "production";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'", // estilos inline do Recharts; não executam código
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self' https://accounts.google.com https://login.microsoftonline.com",
    "object-src 'none'",
  ].join("; ");
  const headers = new Headers(req.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp);
  const res = NextResponse.next({ request: { headers } });
  res.headers.set("Content-Security-Policy", csp);
  return res;
}

export const config = { matcher: ["/((?!_next|icon|favicon).*)"] };
```

- [ ] **Passo 3: `layout.tsx`.** O nonce exige renderização dinâmica. Acrescente no topo do arquivo: `export const dynamic = "force-dynamic";`

- [ ] **Passo 4: `next.config.mjs`.** Complete os cabeçalhos (o HSTS só vale em HTTPS; o navegador ignora em HTTP):

```js
        { key: "X-Frame-Options", value: "DENY" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains; preload" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
        { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
        { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
```

- [ ] **Passo 5: `login/page.tsx`.** Reescreva mantendo o estilo atual (Card, Logo, Input, Senha, Button):
  - **Estado:** `{ email, senha }`. O `empresa` vem de `?empresa=` da URL e vai para `/auth/estado?empresa=...`, para mostrar o botão de SSO da empresa.
  - **Botões:**
    - "Entrar com Google" (`<a href="/api/auth/google/login">`, com o "G" colorido em SVG) quando `estado.google`;
    - "Entrar com {sso.nome}" (`/api/auth/sso/login?empresa=...`) quando `sso.ativo`;
    - formulário de e-mail e senha que faz `POST /auth/login {email, senha}`.
  - **Link:** "Não tem conta? Teste grátis por 30 dias" → `/cadastro`.
  - Remove todo o modo "primeiro acesso" (`precisa_configurar`, `/auth/setup`).
  - O texto da descrição passa a ser "Entre para acessar o painel da sua empresa."

- [ ] **Passo 6: `cadastro/page.tsx`.**
  - Botão "Cadastrar com Google" (`/api/auth/google/login`) e, abaixo de "ou", o formulário com empresa, e-mail, senha e confirmação. A dica da senha diz "Mínimo de 12 caracteres".
  - Faz `POST /cadastro {empresa, email, senha}`. Quando dá certo, troca o formulário pela mensagem retornada ("Enviamos um link de confirmação para o seu e-mail.").
  - As senhas diferentes são barradas no cliente.

- [ ] **Passo 7: `cadastro/empresa/page.tsx`.**
  - Formulário de uma linha: "Nome da empresa".
  - Faz `POST /cadastro/google {empresa}` e então `window.location.href = "/dashboard"`.
  - Em erro 400, mostra a mensagem e o link "Entrar com Google de novo" → `/api/auth/google/login`.

- [ ] **Passo 8: `confirmar/page.tsx`.** No `useEffect`, lê `token` da URL, faz `POST /cadastro/confirmar {token}` e então `window.location.href = "/dashboard"`. Em erro, mostra "Link inválido ou expirado" e um link para `/login`.

- [ ] **Passo 9: `convite/page.tsx`.**
  - `GET /cadastro/convite?token=` mostra "Você foi convidado para **{empresa}** ({email})".
  - Dá duas opções:
    - "Aceitar com Google" → `/api/auth/google/login?convite={token}`;
    - formulário de nome e senha que faz `POST /cadastro/convite {token, nome, senha}` e depois vai para `/dashboard`.

- [ ] **Passo 10: `settings/usuarios.tsx`.** Card "Usuários" no padrão de `settings/acesso.tsx`:
  - **Lista** (`GET /usuarios`): e-mail, papel e o selo "Google" quando for o caso.
  - **Por linha:**
    - select de papel (`PATCH /usuarios/{id} {papel}`);
    - botão remover (`DELETE /usuarios/{id}`), sem `confirm()` do navegador: o botão pede um segundo clique, "Clique de novo para remover".
  - **Formulário "Convidar":** e-mail + papel (admin | leitura), que faz `POST /usuarios/convites` e mostra "Convite enviado".
  - Em `settings/page.tsx`, renderize `<Usuarios />` só quando `estado.papel === "admin"`. Use o `GET /auth/estado` que a página já faz ou acrescente essa chamada.
  - No card de acesso existente, troque qualquer menção a "primeiro acesso" ou `/auth/setup` pelo botão "Sair de todos os dispositivos" (`POST /auth/sair-todos` e depois vai para `/login`).

- [ ] **Passo 11: verificar.** Rode `cd frontend && npm run lint && npm run build`. O esperado é passar sem erro.

- [ ] **Passo 12: teste manual.** Suba backend + frontend em dev:
  - `cd backend && .venv/Scripts/python.exe -m uvicorn app.main:app --port 8000` (com `.env` de dev, SQLite apagado e recriado por `Base.metadata.create_all`, rodando `python -c "from app.core.db import engine; from app.core.models import Base; Base.metadata.create_all(engine)"`);
  - `cd frontend && npm run dev`.

  Faça o cadastro por e-mail (o link aparece no log do backend porque não há SMTP), confirme, veja o dashboard vazio da empresa nova, convide um usuário de leitura, aceite em janela anônima e confira que ele não consegue salvar nada. Confira também que a página carrega sem erro de CSP no console.

- [ ] **Passo 13: commit**

```bash
git add frontend/src frontend/next.config.mjs
git commit -m "adiciona telas de cadastro, Google, confirmação, convite e usuários; CSRF no cliente e CSP com nonce"
```

---

### Tarefa 10: Deploy, variáveis e documentação

**Arquivos:**
- Modificar: `infra/docker-compose.prod.yml`, `infra/docker-compose.yml`, `infra/.env.example`, `docs/ARCHITECTURE.md`, `docs/PASSO-A-PASSO.md`, `README.md`, `docs/superpowers/specs/2026-12-17-saas-multitenant-design.md` (só se a Tarefa 8 mudou o RLS das métricas)

- [ ] **Passo 1: compose de produção.** No serviço `backend`:

```yaml
    environment:
      DATABASE_URL: postgresql+psycopg://os_app:${APP_DB_PASSWORD:?defina no .env}@db:5432/${POSTGRES_DB:-optsentinel}
      MIGRATE_DATABASE_URL: postgresql+psycopg://${POSTGRES_USER:-optsentinel}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB:-optsentinel}
```

  Faça o mesmo em `infra/docker-compose.yml` (dev), com o valor padrão `APP_DB_PASSWORD:-app-dev`.

- [ ] **Passo 2: `.env.example`.** Acrescente com comentários:

```bash
# Senha do papel os_app (o app conecta com ele; RLS vale). Gere: python -c "import secrets;print(secrets.token_hex(24))"
APP_DB_PASSWORD=
# KEKs (chaves mestras) versionadas. Gere uma: python -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"
# Para rotacionar: acrescente "2:<nova>", reinicie e rode: python -c "from app.core.db import SessionLocal; from app.core.crypto import rotacionar_kek; rotacionar_kek(SessionLocal())"
MASTER_KEYS=1:
# URL pública (links de e-mail e redirect do Google). Em produção: https://optsentinel.seudominio
PUBLIC_URL=http://localhost:3000
# Google OAuth (console.cloud.google.com -> Credenciais -> ID do cliente OAuth -> Aplicativo da Web)
# URI de redirecionamento autorizado: <PUBLIC_URL>/api/auth/google/callback
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
# E-mail (Brevo: smtp-relay.brevo.com:587, usuário e chave SMTP do painel). Vazio = links só no log.
SMTP_HOST=
SMTP_PORT=587
SMTP_USUARIO=
SMTP_SENHA=
SMTP_REMETENTE=OptSentinel <nao-responda@seudominio>
TRIAL_DIAS=30
```

- [ ] **Passo 3: documentação.**
  - **`docs/ARCHITECTURE.md`:** acrescente a seção "Multi-tenant e segurança" com:
    - as duas travas (ORM + RLS);
    - `os_app` × dono;
    - o envelope AES-GCM com o formato dos bytes;
    - as sessões no servidor;
    - o CSRF double-submit;
    - a CSP com nonce;
    - o Lab como tenant 1.
  - **`docs/PASSO-A-PASSO.md`:** troque o "primeiro acesso cria o admin" pelo fluxo de cadastro e acrescente:
    - criar o cliente OAuth no Google;
    - configurar o SMTP do Brevo;
    - gerar `APP_DB_PASSWORD` e `MASTER_KEYS`;
    - **fazer backup do banco antes do deploy da 0007** (`docker compose exec db pg_dump -U optsentinel optsentinel > backup-pre-0007.sql`).
  - **`README.md`:** uma linha dizendo que o produto é multi-empresa, com link para o spec.

- [ ] **Passo 4: verificação final.** Rode:
  - `cd backend && .venv/Scripts/python.exe -m pytest -q`;
  - `cd frontend && npm run build`.

  O esperado é que tudo passe.

- [ ] **Passo 5: commit**

```bash
git add infra docs README.md
git commit -m "documenta deploy multi-tenant: papel os_app, chaves mestras, Google, SMTP e backup antes da 0007"
```

> **Deploy no lab (.202) fica fora deste plano.** Ele exige o backup, as variáveis novas no `.env` do servidor e, para o Google, HTTPS num subdomínio público. Fazer junto com o usuário depois da Tarefa 10.
