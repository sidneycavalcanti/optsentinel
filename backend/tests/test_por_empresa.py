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
    assert len(vistos) == len(set(vistos))


def test_erro_numa_empresa_nao_para_as_outras():
    vistos = []

    def job():
        vistos.append(tenant_atual())
        raise RuntimeError("falhou")

    scheduler.por_empresa(job)()
    assert len(vistos) >= 2
