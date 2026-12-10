"""ProxmoxConnector com a API REST do Proxmox mockada (mesma interface encadeada do proxmoxer)."""
from datetime import datetime, timezone

from app.connectors import proxmox

GB = 1024**3
T0 = 1_800_000_000

ROTAS = {
    "version": {"version": "8.2"},
    "cluster/status": [{"type": "cluster", "name": "lab"}, {"type": "node", "name": "pve1"}],
    "nodes": [{"node": "pve1", "status": "online", "maxmem": 64 * GB}, {"node": "pve2", "status": "offline"}],
    "nodes/pve1/status": {"cpuinfo": {"cpus": 8, "cores": 4, "sockets": 1, "mhz": "2500.000"}},
    "cluster/resources": [
        {"type": "qemu", "vmid": 100, "name": "web01", "node": "pve1", "maxcpu": 4, "maxmem": 8 * GB,
         "maxdisk": 32 * GB, "status": "running"},
        {"type": "lxc", "vmid": 101, "name": "dns", "node": "pve1", "maxcpu": 1, "maxmem": GB,
         "maxdisk": 8 * GB, "status": "stopped"},
        {"type": "qemu", "vmid": 900, "name": "tpl", "node": "pve1", "template": 1, "status": "stopped"},
    ],
    "nodes/pve1/qemu/100/config": {"sockets": 2, "cores": 2, "memory": 8192, "balloon": 8192},
    "nodes/pve1/qemu/100/pending": [{"key": "memory", "value": 8192, "pending": 4096}],
    "nodes/pve1/qemu/100/rrddata": [
        {"time": T0 - 60},  # ponto vazio
        {"time": T0, "cpu": 0.255, "mem": 2 * GB, "maxmem": 8 * GB, "diskread": 1e6, "diskwrite": 1e6,
         "netin": 125_000, "netout": 125_000},
    ],
}


PUTS = []


class FakeAPI:
    def __init__(self, caminho="", **_):
        self.caminho = caminho

    def __getattr__(self, nome):
        return FakeAPI(f"{self.caminho}/{nome}".strip("/"))

    def __call__(self, *partes):
        return FakeAPI("/".join([self.caminho, *map(str, partes)]).strip("/"))

    def get(self, **_):
        return ROTAS[self.caminho]

    def put(self, **kw):
        PUTS.append((self.caminho, kw))


def test_proxmox_connector(monkeypatch):
    criado = {}
    monkeypatch.setattr(proxmox, "ProxmoxAPI", lambda **kw: criado.update(kw) or FakeAPI())
    c = proxmox.ProxmoxConnector("pve", 8006, "monitor@pve!optsentinel", "segredo", verificar_ssl=False)

    assert c.test_connection()
    assert criado["token_name"] == "optsentinel" and criado["user"] == "monitor@pve"

    hosts = c.list_hosts()
    assert [(h.nome, h.cluster, h.cpu_total, h.ram_total_gb) for h in hosts] == [
        ("pve1", "lab", 20.0, 64.0), ("pve2", "lab", None, 0.0)]

    vms = c.list_vms()
    assert [(v.external_id, v.status, v.vcpu, v.ram_gb) for v in vms] == [
        ("qemu/100", "ligada", 4, 8.0), ("lxc/101", "desligada", 1, 1.0)]

    pts = {p.tipo: round(p.valor, 2) for p in c.get_vm_metrics("qemu/100", datetime(2000, 1, 1, tzinfo=timezone.utc))}
    assert pts == {"cpu_pct": 25.5, "ram_pct": 25.0, "disk_mbs": 2.0, "net_mbps": 2.0}
    # nada novo depois do último ponto
    assert c.get_vm_metrics("qemu/100", datetime.fromtimestamp(T0, timezone.utc)) == []

    # reconfigure: 3 vCPU não divide em 2 sockets -> 1x3; balloon acompanha a RAM; VM ligada fica "pending"
    assert c.reconfigure("qemu/100", 3, 4) is True
    assert PUTS[-1] == ("nodes/pve1/qemu/100/config", {"memory": 4096, "sockets": 1, "cores": 3, "balloon": 4096})
    assert c.reconfigure("lxc/101", 2, None) is False
    assert PUTS[-1] == ("nodes/pve1/lxc/101/config", {"cores": 2})
