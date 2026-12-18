import base64
import os
import tempfile

from cryptography.fernet import Fernet

# precisa rodar antes de importar app.* (settings é lido no import)
os.environ.setdefault("MASTER_KEYS", "1:" + base64.b64encode(os.urandom(32)).decode())
os.environ.setdefault("ENCRYPTION_KEY", Fernet.generate_key().decode())  # test-pg.sh passa as da migration
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["AUTH_ENABLED"] = "false"  # test_auth.py liga de novo
os.environ["WEBHOOK_TOKEN"] = "segredo-teste"
os.environ["HIBP_ENABLED"] = "false"

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    from app.core.db import SessionLocal, engine
    from app.core import crypto
    from app.core.models import Base, Tenant
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.add(Tenant(id=1, nome="Lab", slug="lab", estado="ativo", dek_cifrada=crypto.embrulhar_dek(crypto.nova_dek(), 1)))
        db.commit()


@pytest.fixture(autouse=True)
def tenant1():
    from app.core.tenancy import usar_tenant
    with usar_tenant(1):
        yield 1
