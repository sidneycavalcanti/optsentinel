"""Consolidação N+1 com economia, sazonalidade na redução e previsão de capacidade."""
from datetime import timedelta

from fastapi.testclient import TestClient

from app.core.crypto import encrypt_json
from app.core.db import SessionLocal
from app.core.models import Host, HypervisorConnection, Metric, VirtualMachine, agora
from app.main import app


def test_planejamento():
    with SessionLocal() as db:
        conn = HypervisorConnection(tipo="vmware", nome="vc-plan", host="vc", porta=443, site="Hotel Praia",
                                    credenciais_criptografadas=encrypt_json({"usuario": "u", "senha": "p"}))
        db.add(conn)
        db.flush()
        hs = [Host(connection_id=conn.id, external_id=f"p{i}", nome=f"plan{i}", cluster="cl-plan", status="green",
                   cpu_cores=16, ram_total_gb=128) for i in range(3)]
        db.add_all(hs)
        db.flush()
        # 1 VM pequena por host: cabe tudo em 1 host; com N+1 ficam 2 e 1 sai
        vms = [VirtualMachine(connection_id=conn.id, host_id=h.id, external_id=f"v{i}", nome=f"plan-vm{i}",
                              vcpu=8, ram_gb=16, status="ligada") for i, h in enumerate(hs)]
        db.add_all(vms)
        db.flush()
        now = agora()
        for d in range(20):  # 20 dias; vm0 cresce 1 GB/dia de RAM usada
            for hora in range(0, 24, 6):
                t = now - timedelta(days=d, hours=hora)
                db.add_all([Metric(timestamp=t, vm_id=vms[0].id, tipo="ram_pct", valor=(16 - d * 0.5) / 16 * 100),
                            Metric(timestamp=t, vm_id=vms[0].id, tipo="cpu_pct", valor=10)])
                for v in vms[1:]:
                    db.add_all([Metric(timestamp=t, vm_id=v.id, tipo="cpu_pct", valor=10),
                                Metric(timestamp=t, vm_id=v.id, tipo="ram_pct", valor=20)])
        # vm1: alta temporada de 200 dias atrás com CPU a 85% -> não pode reduzir CPU
        for m in range(8):
            db.add(Metric(timestamp=now - timedelta(days=200, minutes=m), vm_id=vms[1].id, tipo="cpu_pct", valor=85))
        db.commit()

    c = TestClient(app)
    c.put("/api/settings/custos", json={"nucleo_ano": 500, "host_ano": 3000, "moeda": "R$"})
    r = c.get("/api/capacity?dias=30").json()
    g = next(g for g in r["consolidacao"]["grupos"] if g["grupo"] == "cl-plan")
    assert (g["hosts"], g["necessarios_hoje"], g["necessarios_depois"], g["reserva"]) == (3, 2, 2, 1)
    assert len(g["liberaveis"]) == 1 and g["economia_ano"] == 16 * 500 + 3000 and g["site"] == "Hotel Praia"

    v = {x["nome"]: x for x in r["vms"]}
    assert v["plan-vm2"]["cpu"]["recomendado"] == 4  # ocioso, sem pico no ano
    assert v["plan-vm1"]["cpu"]["recomendado"] == 8 and v["plan-vm1"]["cpu"]["acao"] == "manter"  # pico 85% no ano
    assert any("pico de 85%" in a for a in v["plan-vm1"]["avisos"])
    assert any("alta temporada" in a for a in v["plan-vm2"]["avisos"])  # só 20 dias de histórico

    p = next(p for p in r["previsao"] if p["nome"] == "plan0")
    assert p["dias_dados"] >= 14 and p["ram"]["crescimento_mes"] > 10 and p["ram"]["meses_ate_limite"] is not None
    assert next(p for p in r["previsao"] if p["nome"] == "plan1")["ram"]["meses_ate_limite"] is None  # estável

    s = c.get("/api/capacity", params={"site": "Hotel Praia"}).json()
    assert {h["nome"] for h in s["hosts"]} == {"plan0", "plan1", "plan2"} and "Hotel Praia" in s["sites"]
    assert {v["nome"] for v in s["vms"]} == {"plan-vm0", "plan-vm1", "plan-vm2"}
