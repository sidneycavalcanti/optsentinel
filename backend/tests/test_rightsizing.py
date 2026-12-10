"""Dimensionamento: sub/superdimensionada, limites graduais, razão vCPU:pCPU do host."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.crypto import encrypt_json
from app.core.db import SessionLocal
from app.core.models import Host, HypervisorConnection, Metric, VirtualMachine, agora
from app.core.rightsizing import _recurso
from app.main import app


def test_regras_de_recurso():
    assert _recurso(8, 10, 70, 80, 30, 1, 1) == ("reduzir", 4)  # no máx metade por ciclo
    assert _recurso(4, 20, 70, 80, 30, 1, 1) == ("reduzir", 2)  # ceil(4*20/70)=2
    assert _recurso(4, 95, 70, 80, 30, 1, 1) == ("aumentar", 6)  # ceil(4*95/70)=6
    assert _recurso(2, 50, 70, 80, 30, 1, 1) == ("manter", 2)
    assert _recurso(1, 5, 70, 80, 30, 1, 1) == ("manter", 1)  # mínimo 1


def test_capacidade_endpoint():
    with SessionLocal() as db:
        conn = HypervisorConnection(tipo="proxmox", nome="pve-cap", host="pve", porta=8006,
                                    credenciais_criptografadas=encrypt_json({"usuario": "u", "senha": "p"}))
        db.add(conn)
        db.flush()
        host = Host(connection_id=conn.id, external_id="cap1", nome="cap1", status="online", cpu_cores=4, ram_total_gb=32)
        db.add(host)
        db.flush()
        ocioso = VirtualMachine(connection_id=conn.id, host_id=host.id, external_id="qemu/1", nome="cap-ociosa",
                                vcpu=8, ram_gb=16, status="ligada")
        cheio = VirtualMachine(connection_id=conn.id, host_id=host.id, external_id="qemu/2", nome="cap-cheia",
                               vcpu=2, ram_gb=4, status="ligada")
        db.add_all([ocioso, cheio])
        db.flush()
        now = agora()
        for h in range(0, 3 * 24):  # 3 dias, de hora em hora
            t = now - timedelta(hours=h)
            db.add_all([Metric(timestamp=t, vm_id=ocioso.id, tipo="cpu_pct", valor=5),
                        Metric(timestamp=t, vm_id=ocioso.id, tipo="ram_pct", valor=20),
                        Metric(timestamp=t, vm_id=cheio.id, tipo="cpu_pct", valor=92),
                        Metric(timestamp=t, vm_id=cheio.id, tipo="ram_pct", valor=60),
                        Metric(timestamp=t, vm_id=cheio.id, tipo="ram_pct_agente", valor=95)])  # agente Zabbix
        db.commit()

    r = TestClient(app).get("/api/capacity?dias=30").json()
    vms = {v["nome"]: v for v in r["vms"]}
    assert vms["cap-cheia"]["acao"] == "aumentar" and vms["cap-cheia"]["cpu"]["recomendado"] == 3
    assert vms["cap-ociosa"]["acao"] == "reduzir"
    assert vms["cap-cheia"]["fontes"] == {"cpu": "hypervisor", "ram": "agente"}  # agente tem prioridade
    assert vms["cap-cheia"]["ram"]["p95"] == 95 and vms["cap-cheia"]["ram"]["acao"] == "aumentar"
    assert vms["cap-ociosa"]["cpu"]["recomendado"] == 4 and vms["cap-ociosa"]["ram"]["recomendado"] == 8
    assert vms["cap-ociosa"]["confianca"] == "baixa"
    assert any("Proxmox" in a for a in vms["cap-ociosa"]["avisos"])
    h = next(h for h in r["hosts"] if h["nome"] == "cap1")
    assert h["razao_vcpu"] == 2.5 and h["nivel_cpu"] == "ok" and h["razao_vcpu_depois"] == 1.75
    assert r["vms"][0]["acao"] == "aumentar"  # risco primeiro
