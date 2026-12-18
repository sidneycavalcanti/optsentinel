"""Isolamento entre empresas na camada ORM (o RLS do Postgres é testado em test_pg_rls.py)."""
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core import crypto
from app.core.db import SessionLocal
from app.core.models import HypervisorConnection, Tenant
from app.core.tenancy import usar_tenant, visao_global


def _conn(nome):
    return HypervisorConnection(tipo="proxmox", nome=nome, host="h", porta=8006, credenciais_criptografadas=b"x")


def test_tenant_a_nao_ve_b():
    with SessionLocal() as db:
        db.add(Tenant(id=901, nome="A", slug="a-901", dek_cifrada=b""))
        db.add(Tenant(id=902, nome="B", slug="b-902", dek_cifrada=b""))
        db.commit()
    with usar_tenant(901), SessionLocal() as db:
        db.add(_conn("so-do-a"))
        db.commit()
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
        db.add(Tenant(id=903, nome="C", slug="c-903", dek_cifrada=crypto.embrulhar_dek(crypto.nova_dek(), 903)))
        db.commit()
    with usar_tenant(1), SessionLocal() as db:
        gravar(db, "teste_iso", {"v": 1})
    with usar_tenant(903), SessionLocal() as db:
        assert ler(db, "teste_iso") is None
        gravar(db, "teste_iso", {"v": 2})
    with usar_tenant(1), SessionLocal() as db:
        assert ler(db, "teste_iso") == {"v": 1}
