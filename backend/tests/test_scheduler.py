"""Sincronização de inventário + métricas e a rota /api/vms, com conector falso e SQLite."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.connectors.base import HostData, HypervisorConnector, MetricPoint, VMData
from app.core.crypto import encrypt_json
from app.core.db import SessionLocal
from app.core.models import HypervisorConnection, Metric, VirtualMachine, agora
from app.core.scheduler import sync_connection
from app.main import app


class FakeConnector(HypervisorConnector):
    def __init__(self, cpu):
        self.cpu, self.t0 = cpu, agora()

    def test_connection(self): return True
    def list_hosts(self): return [HostData("h1", "esx01", "cl1", 32.0, 256.0, "green")]

    def list_vms(self):
        return [VMData("vm-1", "web01", "h1", 4, 8.0, 50.0, "Ubuntu", "ligada"),
                VMData("vm-2", "db01", "h1", 8, 32.0, 200.0, "Windows", "desligada")]

    def get_vm_metrics(self, vm_external_id, since):
        return [MetricPoint(self.t0 - timedelta(minutes=m), t, v)
                for m in (2, 1) for t, v in (("cpu_pct", self.cpu), ("ram_pct", 40.0))]


def test_sync_e_listagem():
    with SessionLocal() as db:
        conn = HypervisorConnection(tipo="vmware", nome="vc-lab", host="vc", porta=443, site="Hotel A",
                                    credenciais_criptografadas=encrypt_json({"usuario": "u", "senha": "p"}))
        db.add(conn)
        db.commit()

        fake = FakeConnector(cpu=95.0)
        sync_connection(db, conn, fake)
        sync_connection(db, conn, fake)  # repetir não duplica pontos
        assert conn.ultimo_erro is None
        vm_ids = [v.id for v in db.query(VirtualMachine).filter_by(connection_id=conn.id)]
        assert db.query(Metric).filter(Metric.vm_id.in_(vm_ids)).count() == 4

        class Quebrado(FakeConnector):
            def list_hosts(self): raise RuntimeError("vCenter fora")
        sync_connection(db, conn, Quebrado(0))
        assert conn.ultimo_erro == "vCenter fora"

    vms = {v["nome"]: v for v in TestClient(app).get("/api/vms").json()}
    assert vms["web01"]["saude"] == "critico"
    assert vms["web01"]["metricas"] == {"cpu_pct": 95.0, "ram_pct": 40.0}
    assert vms["web01"]["site"] == "Hotel A"
    assert vms["db01"]["saude"] == "sem_dados"
