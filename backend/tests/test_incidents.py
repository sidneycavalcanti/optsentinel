"""Webhook de incidentes, associação VM/host, resolução, pull do Zabbix e histórico agregado."""
import json
from datetime import timedelta

import httpx
from fastapi.testclient import TestClient

from app.core.alerts_ingest import sync_zabbix
from app.core.crypto import encrypt_json
from app.core.db import SessionLocal
from app.core.models import Host, HypervisorConnection, Incident, Metric, VirtualMachine, agora
from app.core.zabbix_client import ZabbixClient
from app.main import app

api = TestClient(app)
TOKEN = {"X-Webhook-Token": "segredo-teste"}


def _ambiente():
    with SessionLocal() as db:
        conn = HypervisorConnection(tipo="proxmox", nome="pve-inc", host="pve", porta=8006,
                                    credenciais_criptografadas=encrypt_json({"usuario": "u", "senha": "p"}))
        db.add(conn)
        db.flush()
        host = Host(connection_id=conn.id, external_id="pve9", nome="pve9", status="online")
        db.add(host)
        db.flush()
        vm = VirtualMachine(connection_id=conn.id, host_id=host.id, external_id="qemu/1", nome="ERP-Hotel",
                            vcpu=2, ram_gb=4, status="ligada", ip="10.9.9.9")
        db.add(vm)
        db.flush()
        now = agora()
        db.add_all(Metric(timestamp=now - timedelta(minutes=m), vm_id=vm.id, tipo="cpu_pct", valor=v)
                   for m, v in ((1, 20.0), (2, 40.0), (3, 30.0)))
        db.commit()
        return vm.id, host.id


def test_webhook_associa_resolve_e_afeta_saude():
    vm_id, host_id = _ambiente()

    assert api.post("/api/incidents/webhook", json={"vm": "erp-hotel", "titulo": "x"}).status_code == 401
    assert api.post("/api/incidents/webhook", json={"titulo": "sem alvo"}, headers=TOKEN).status_code == 422

    r = api.post("/api/incidents/webhook", headers=TOKEN, json={
        "vm": "erp-hotel", "severidade": "High", "titulo": "CPU alta", "id_externo": "ev1", "origem": "zabbix"})
    assert r.json() == {"id": r.json()["id"], "vm_id": vm_id, "host_id": None, "associado": True}
    assert api.post("/api/incidents/webhook", headers=TOKEN, json={"vm": "10.9.9.9", "titulo": "ping"}).json()["vm_id"] == vm_id
    assert api.post("/api/incidents/webhook", headers=TOKEN, json={"host": "PVE9", "titulo": "disco"}).json()["host_id"] == host_id
    assert api.post("/api/incidents/webhook", headers=TOKEN, json={"vm": "nao-existe", "titulo": "?"}).json()["associado"] is False

    vm = api.get(f"/api/vms/{vm_id}").json()
    assert (vm["saude"], vm["incidentes_abertos"]) == ("critico", 2)  # CPU baixa, mas incidente crítico aberto

    api.post("/api/incidents/webhook", headers=TOKEN, json={
        "vm": "erp-hotel", "titulo": "CPU alta", "id_externo": "ev1", "origem": "zabbix", "resolvido": True})
    timeline = api.get(f"/api/incidents?vm_id={vm_id}").json()
    assert len(timeline) == 2 and next(i for i in timeline if i["titulo"] == "CPU alta")["resolvido_em"]

    serie = api.get(f"/api/vms/{vm_id}/metrics?horas=24").json()
    assert sum(1 for p in serie if "cpu_pct" in p) >= 1
    assert max(p["cpu_pct_pico"] for p in serie if "cpu_pct" in p) == 40.0


def test_zabbix_pull():
    chamadas = []

    def zabbix(req: httpx.Request):
        body = json.loads(req.content)
        chamadas.append((body["method"], req.headers.get("authorization"), body.get("auth")))
        if body["method"] == "apiinfo.version":
            return httpx.Response(200, json={"result": "7.0.5"})
        p = body["params"]
        if p.get("eventids") == ["501"]:  # eventos de recuperação
            return httpx.Response(200, json={"result": [{"eventid": "501", "clock": "1800000600"}]})
        return httpx.Response(200, json={"result": [
            {"eventid": "500", "clock": "1800000000", "name": "Memória baixa", "severity": "4", "r_eventid": "501",
             "hosts": [{"host": "zbx-pve9", "name": "pve9"}]},
            {"eventid": "502", "clock": "1800000100", "name": "Serviço parado", "severity": "2", "r_eventid": "0",
             "hosts": [{"host": "ERP-Hotel", "name": "ERP Hotel"}]},
        ]})

    client = ZabbixClient("https://zbx.local", "tok")
    client.http = httpx.Client(transport=httpx.MockTransport(zabbix))
    with SessionLocal() as db:
        sync_zabbix(db, client)
        sync_zabbix(db, client)  # idempotente
        incs = {i.external_id: i for i in db.query(Incident).filter(Incident.external_id.in_(["500", "502"]))}
        assert incs["500"].host_id and incs["500"].severidade == "critico" and incs["500"].resolvido_em
        assert incs["502"].vm_id and incs["502"].severidade == "atencao" and incs["502"].resolvido_em is None
    assert chamadas[1][1] == "Bearer tok" and chamadas[1][2] is None  # 7.x usa header, não "auth"


def test_zabbix_mapa_de_nomes():
    def zabbix(req: httpx.Request):
        if json.loads(req.content)["method"] == "apiinfo.version":
            return httpx.Response(200, json={"result": "7.0.5"})
        return httpx.Response(200, json={"result": [{"eventid": "600", "clock": "1800000000", "name": "Disco cheio",
                                                     "severity": "3", "r_eventid": "0",
                                                     "hosts": [{"host": "app-202", "name": "app-202"}]}]})

    client = ZabbixClient("https://zbx.local", "tok")
    client.http = httpx.Client(transport=httpx.MockTransport(zabbix))
    with SessionLocal() as db:
        sync_zabbix(db, client)
        inc = db.query(Incident).filter_by(external_id="600").one()
        assert inc.vm_id is None  # nome diferente da VM
        sync_zabbix(db, client, {"app-202": "ERP-Hotel"})  # mapa definido depois: re-associa
        db.refresh(inc)
        assert inc.vm_id


def test_zabbix_metricas_do_agente():
    from datetime import datetime, timezone
    from app.core.alerts_ingest import sync_zabbix_metricas
    from app.core.models import Metric
    agora_s = int(datetime.now(timezone.utc).timestamp())

    def zabbix(req: httpx.Request):
        b = json.loads(req.content)
        if b["method"] == "apiinfo.version":
            return httpx.Response(200, json={"result": "7.0.5"})
        if b["method"] == "item.get":
            return httpx.Response(200, json={"result": [
                {"itemid": "9", "key_": "vm.memory.util", "value_type": "0", "hosts": [{"host": "app-202", "name": "app-202"}]},
                {"itemid": "8", "key_": "system.cpu.util", "value_type": "0", "hosts": [{"host": "sem-vm", "name": "sem-vm"}]}]})
        base = (agora_s - 3600) // 300 * 300  # 2 pontos no mesmo balde de 5 min + 1 no balde aberto (ignorado)
        return httpx.Response(200, json={"result": [{"clock": str(base + 10), "value": "40"}, {"clock": str(base + 70), "value": "60"},
                                                    {"clock": str(agora_s), "value": "99"}]})

    client = ZabbixClient("https://zbx.local", "tok")
    client.http = httpx.Client(transport=httpx.MockTransport(zabbix))
    with SessionLocal() as db:
        assert sync_zabbix_metricas(db, client, {"app-202": "ERP-Hotel"}) == 1
        m = db.query(Metric).filter_by(tipo="ram_pct_agente").one()
        assert m.valor == 50
