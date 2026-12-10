import os
import tempfile

from cryptography.fernet import Fernet

# precisa rodar antes de importar app.* (settings é lido no import)
os.environ["ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["AUTH_ENABLED"] = "false"  # test_auth.py liga de novo
os.environ["WEBHOOK_TOKEN"] = "segredo-teste"

import pytest  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    from app.core.db import engine
    from app.core.models import Base
    Base.metadata.create_all(engine)
