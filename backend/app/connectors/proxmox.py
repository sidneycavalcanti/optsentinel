"""Conector Proxmox VE via proxmoxer (API REST)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from proxmoxer import ProxmoxAPI

from app.connectors.base import HostData, HypervisorConnector, MetricPoint, VMData

GB = 1024**3
STATUS = {"running": "ligada", "stopped": "desligada", "paused": "suspensa"}


class ProxmoxConnector(HypervisorConnector):
    """external_id da VM = "qemu/100" ou "lxc/101" (vmid é único no cluster e sobrevive a migração)."""

    def __init__(self, host: str, porta: int, usuario: str, senha: str, verificar_ssl: bool = True):
        # usuário "user@realm!token" = API token (recomendado; senha = segredo do token). Senão, user/senha.
        if "!" in usuario:
            user, token = usuario.split("!", 1)
            auth = dict(user=user, token_name=token, token_value=senha)
        else:
            auth = dict(user=usuario, password=senha)
        # timeout alto: via Cloudflare/proxy reverso o login passa fácil de 5s (default do proxmoxer)
        self._args = dict(host=host, port=porta, verify_ssl=verificar_ssl, timeout=30, **auth)
        self._api = None
        self._node_da_vm: dict[str, str] = {}

    @property
    def api(self):
        if self._api is None:
            self._api = ProxmoxAPI(**self._args)
        return self._api

    def test_connection(self) -> bool:
        self.api.version.get()
        return True

    def list_hosts(self) -> list[HostData]:
        cluster = next((c["name"] for c in self.api.cluster.status.get() if c.get("type") == "cluster"), None)
        out = []
        for n in self.api.nodes.get():
            ghz = cores = None
            if n.get("status") == "online":
                cpu = self.api.nodes(n["node"]).status.get()["cpuinfo"]
                ghz = cpu["cpus"] * float(cpu["mhz"]) / 1000
                cores = cpu["cores"] * cpu["sockets"]
            out.append(HostData(external_id=n["node"], nome=n["node"], cluster=cluster, cpu_total=ghz,
                                ram_total_gb=n.get("maxmem", 0) / GB, status=n.get("status", "unknown"), cpu_cores=cores))
        return out

    def list_vms(self) -> list[VMData]:
        # ponytail: sem IP (exige qemu-guest-agent por VM); match de incidente no Proxmox é só por nome
        out = []
        for r in self.api.cluster.resources.get(type="vm"):
            if r.get("template"):
                continue
            ext = f"{r['type']}/{r['vmid']}"
            self._node_da_vm[ext] = r["node"]
            out.append(VMData(
                external_id=ext,
                nome=r.get("name") or ext,
                host_external_id=r["node"],
                vcpu=int(r.get("maxcpu", 0)),
                ram_gb=r.get("maxmem", 0) / GB,
                disco_gb=r.get("maxdisk", 0) / GB or None,
                so="LXC" if r["type"] == "lxc" else None,
                status=STATUS.get(r.get("status"), r.get("status", "desconhecido")),
            ))
        return out

    def reconfigure(self, vm_external_id: str, novo_vcpu: int | None, nova_ram_gb: float | None) -> bool:
        if vm_external_id not in self._node_da_vm:
            self.list_vms()
        base = f"nodes/{self._node_da_vm[vm_external_id]}/{vm_external_id}"
        params: dict = {}
        if nova_ram_gb:
            params["memory"] = int(nova_ram_gb * 1024)  # MiB
        if vm_external_id.startswith("lxc/"):  # container muda a quente
            if novo_vcpu:
                params["cores"] = novo_vcpu
            self.api(f"{base}/config").put(**params)
            return False
        cfg = self.api(f"{base}/config").get()
        if novo_vcpu:
            sockets = int(cfg.get("sockets", 1))
            sockets = sockets if novo_vcpu % sockets == 0 else 1
            params.update(sockets=sockets, cores=novo_vcpu // sockets)
        if nova_ram_gb and int(cfg.get("balloon", 0)) > params["memory"]:
            params["balloon"] = params["memory"]
        # VM ligada sem hotplug de cpu/memory: o Proxmox guarda como "pending" e aplica no próximo boot
        self.api(f"{base}/config").put(**params)
        return any("pending" in i for i in self.api(f"{base}/pending").get())

    def get_vm_metrics(self, vm_external_id: str, since: datetime) -> list[MetricPoint]:
        if vm_external_id not in self._node_da_vm:
            self.list_vms()
        node = self._node_da_vm[vm_external_id]
        # RRD do Proxmox: hour = pontos de 60s (~70 min); day = 60s (24h); month = 30 min (~30 dias).
        # Na primeira coleta isso traz o histórico que o Proxmox já tinha, sem esperar dias.
        idade = datetime.now(timezone.utc) - since
        tf = "hour" if idade <= timedelta(hours=1) else "day" if idade <= timedelta(days=1) else "month"
        rrd = self.api(f"nodes/{node}/{vm_external_id}/rrddata").get(timeframe=tf, cf="AVERAGE")
        out = []
        for p in rrd:
            if "cpu" not in p or p["time"] <= since.timestamp():  # ponto vazio ou já coletado
                continue
            ts = datetime.fromtimestamp(p["time"], timezone.utc)
            out.append(MetricPoint(ts, "cpu_pct", p["cpu"] * 100))
            if p.get("maxmem"):
                out.append(MetricPoint(ts, "ram_pct", p["mem"] / p["maxmem"] * 100))
            out.append(MetricPoint(ts, "disk_mbs", (p.get("diskread", 0) + p.get("diskwrite", 0)) / 1e6))
            out.append(MetricPoint(ts, "net_mbps", (p.get("netin", 0) + p.get("netout", 0)) * 8 / 1e6))
        return out
