"""HyperVConnector com o PowerShell remoto mockado."""
from datetime import datetime, timezone

from app.connectors import hyperv

GB = 1024**3


def fake_ps(self, script):
    if "Get-VMHost |" in script:
        return None
    if "Win32_Processor" in script:
        return {"Nome": "HV01", "Mhz": 3000, "Cores": 16, "Ram": 128 * GB}
    return [
        {"Id": "aaa", "Nome": "sql01", "HostName": "HV01", "Cpu": 8, "RamStartup": 16 * GB,
         "RamAssigned": 16 * GB, "RamDemand": 12 * GB, "CpuUso": 37, "Estado": "Running",
         "Ip": "10.0.0.5", "Disco": 200 * GB},
        {"Id": "bbb", "Nome": "old01", "HostName": "HV01", "Cpu": 2, "RamStartup": 4 * GB,
         "RamAssigned": 0, "RamDemand": 0, "CpuUso": 0, "Estado": "Off", "Ip": None, "Disco": None},
    ]


def test_hyperv_connector(monkeypatch):
    monkeypatch.setattr(hyperv.HyperVConnector, "_ps", fake_ps)
    c = hyperv.HyperVConnector("hv01", 5986, "DOM\\svc", "x", verificar_ssl=False)

    assert c.test_connection()
    [h] = c.list_hosts()
    assert (h.nome, h.cpu_total, h.ram_total_gb) == ("HV01", 48.0, 128.0)

    vms = c.list_vms()
    assert [(v.nome, v.status, v.ip, v.disco_gb) for v in vms] == [
        ("sql01", "ligada", "10.0.0.5", 200.0), ("old01", "desligada", None, None)]

    pts = {p.tipo: p.valor for p in c.get_vm_metrics("aaa", datetime(2000, 1, 1, tzinfo=timezone.utc))}
    assert pts == {"cpu_pct": 37, "ram_pct": 75.0}
