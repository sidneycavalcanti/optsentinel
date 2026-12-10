"""Teste do VMwareConnector com a API do vSphere mockada (o plumbing do PropertyCollector é
exercitado de verdade contra o vcsim: docker compose --profile sim up)."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

from pyVmomi import vim

from app.connectors import vmware

GB = 1024**3
TS = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _vm(moid, nome, power, template=False):
    return NS(_moId=moid), {
        "name": nome, "config.template": template, "config.hardware.numCPU": 4,
        "config.hardware.memoryMB": 8192, "config.guestFullName": "Ubuntu",
        "runtime.host": NS(_moId="host-1"), "runtime.powerState": power,
        "summary.storage": NS(committed=40 * GB, uncommitted=10 * GB),
    }


PROPS = {
    vim.HostSystem: [(NS(_moId="host-1"), {
        "name": "esx01", "parent": NS(name="pasta"), "overallStatus": "green",
        "summary.hardware": NS(cpuMhz=2000, numCpuCores=16, memorySize=256 * GB)})],
    vim.VirtualMachine: [_vm("vm-1", "web01", "poweredOn"), _vm("vm-2", "db01", "poweredOff"),
                         _vm("vm-3", "tpl", "poweredOff", template=True),
                         (NS(_moId="vm-4"), {"name": "inacessivel", "runtime.powerState": "poweredOff"})],
}


def _fake_si(perf_calls):
    def query_perf(specs):
        perf_calls.append(specs)
        return [NS(sampleInfo=[NS(timestamp=TS)], value=[
            NS(id=NS(counterId=1), value=[2550]),  # cpu 25.5%
            NS(id=NS(counterId=4), value=[1000]),  # 1000 KBps = 8 Mbps
            NS(id=NS(counterId=2), value=[-1]),    # amostra ausente
        ])]

    counters = [NS(key=k, groupInfo=NS(key=g), nameInfo=NS(key=n), rollupType="average")
                for k, g, n in [(1, "cpu", "usage"), (2, "mem", "usage"), (4, "net", "usage"), (9, "x", "y")]]
    content = NS(perfManager=NS(perfCounter=counters, QueryPerf=query_perf))
    return NS(RetrieveContent=lambda: content, CurrentTime=lambda: TS, _stub=None)


def test_vmware_connector(monkeypatch):
    calls = []
    monkeypatch.setattr(vmware, "SmartConnect", lambda **kw: _fake_si(calls))
    monkeypatch.setattr(vmware, "Disconnect", lambda si: None)
    monkeypatch.setattr(vmware.VMwareConnector, "_propriedades", lambda self, tipo, caminhos: PROPS[tipo])
    c = vmware.VMwareConnector("vc", 443, "u", "p", verificar_ssl=False)

    assert c.test_connection()
    [h] = c.list_hosts()
    assert (h.external_id, h.cluster, h.cpu_total, h.ram_total_gb) == ("host-1", None, 32.0, 256.0)

    vms = c.list_vms()
    assert [(v.nome, v.status, v.disco_gb, v.ram_gb) for v in vms] == [
        ("web01", "ligada", 50.0, 8.0), ("db01", "desligada", 50.0, 8.0)]

    pts = c.get_vm_metrics("vm-1", datetime(2000, 1, 1, tzinfo=timezone.utc))
    assert sorted((p.tipo, p.valor) for p in pts) == [("cpu_pct", 25.5), ("net_mbps", 8.0)]
    assert calls[0][0].entity._moId == "vm-1"
    c.close()
