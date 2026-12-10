"""Conector VMware vCenter/ESXi via pyvmomi (API SOAP do vSphere)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pyVim.connect import Disconnect, SmartConnect
from pyVim.task import WaitForTask
from pyVmomi import vim, vmodl

from app.connectors.base import HostData, HypervisorConnector, MetricPoint, VMData

# contador do vSphere -> (tipo interno, fator de conversão)
CONTADORES = {
    "cpu.usage.average": ("cpu_pct", 0.01),  # vem em centésimos de %
    "mem.usage.average": ("ram_pct", 0.01),
    "disk.commandsAveraged.average": ("disk_iops", 1.0),
    "net.usage.average": ("net_mbps", 8 / 1000),  # KBps -> Mbps
}

POWER_STATE = {"poweredOn": "ligada", "poweredOff": "desligada", "suspended": "suspensa"}


class VMwareConnector(HypervisorConnector):
    def __init__(self, host: str, porta: int, usuario: str, senha: str, verificar_ssl: bool = True):
        self._args = dict(host=host, port=porta, user=usuario, pwd=senha,
                          disableSslCertValidation=not verificar_ssl)
        self._si = None
        self._counter_ids: dict[int, tuple[str, float]] | None = None

    @property
    def si(self):
        if self._si is None:
            self._si = SmartConnect(**self._args)
        return self._si

    def close(self) -> None:
        if self._si is not None:
            Disconnect(self._si)
            self._si = None

    def _propriedades(self, tipo, caminhos: list[str]) -> list[tuple]:
        """Busca só as propriedades pedidas de todos os objetos do tipo, em uma ida ao vCenter."""
        pc = vmodl.query.PropertyCollector
        content = self.si.RetrieveContent()
        view = content.viewManager.CreateContainerView(content.rootFolder, [tipo], True)
        try:
            spec = pc.FilterSpec(
                objectSet=[pc.ObjectSpec(obj=view, skip=True, selectSet=[
                    pc.TraversalSpec(name="v", path="view", skip=False, type=vim.view.ContainerView)])],
                propSet=[pc.PropertySpec(type=tipo, pathSet=caminhos)],
            )
            return [(o.obj, {p.name: p.val for p in o.propSet}) for o in content.propertyCollector.RetrieveContents([spec])]
        finally:
            view.Destroy()

    def test_connection(self) -> bool:
        self.si.CurrentTime()
        return True

    def list_hosts(self) -> list[HostData]:
        out = []
        for h, p in self._propriedades(vim.HostSystem, ["name", "parent", "overallStatus", "summary.hardware"]):
            hw = p["summary.hardware"]
            out.append(HostData(
                external_id=h._moId,
                nome=p["name"],
                cluster=p["parent"].name if isinstance(p["parent"], vim.ClusterComputeResource) else None,
                cpu_total=hw.cpuMhz * hw.numCpuCores / 1000,
                ram_total_gb=hw.memorySize / 1024**3,
                status=str(p["overallStatus"]),
                cpu_cores=hw.numCpuCores,
            ))
        return out

    def list_vms(self) -> list[VMData]:
        caminhos = ["name", "config.template", "config.hardware.numCPU", "config.hardware.memoryMB",
                    "config.guestFullName", "runtime.host", "runtime.powerState", "summary.storage",
                    "guest.ipAddress"]
        out = []
        for vm, p in self._propriedades(vim.VirtualMachine, caminhos):
            # VM inacessível não tem config; template não é VM rodando
            if p.get("config.template", True) or p.get("runtime.host") is None:
                continue
            st = p.get("summary.storage")
            power = str(p["runtime.powerState"])
            out.append(VMData(
                external_id=vm._moId,
                nome=p["name"],
                host_external_id=p["runtime.host"]._moId,
                vcpu=p["config.hardware.numCPU"],
                ram_gb=p["config.hardware.memoryMB"] / 1024,
                disco_gb=((st.committed or 0) + (st.uncommitted or 0)) / 1024**3 if st else None,
                so=p.get("config.guestFullName"),
                status=POWER_STATE.get(power, power),
                ip=p.get("guest.ipAddress"),
            ))
        return out

    def reconfigure(self, vm_external_id: str, novo_vcpu: int | None, nova_ram_gb: float | None) -> bool:
        # sem hot-add habilitado o vCenter recusa com a VM ligada; o erro volta para a tela
        spec = vim.vm.ConfigSpec()
        if novo_vcpu:
            spec.numCPUs = novo_vcpu
        if nova_ram_gb:
            spec.memoryMB = int(nova_ram_gb * 1024)
        WaitForTask(vim.VirtualMachine(vm_external_id, self.si._stub).ReconfigVM_Task(spec=spec))
        return False

    def get_vm_metrics(self, vm_external_id: str, since: datetime) -> list[MetricPoint]:
        pm = self.si.RetrieveContent().perfManager
        if self._counter_ids is None:
            por_nome = {f"{c.groupInfo.key}.{c.nameInfo.key}.{c.rollupType}": c.key for c in pm.perfCounter}
            self._counter_ids = {por_nome[k]: v for k, v in CONTADORES.items() if k in por_nome}

        # ponytail: intervalo realtime (20s) só fica ~1h no vCenter; coleta com intervalo > 1h perde pontos
        since = max(since, datetime.now(timezone.utc) - timedelta(minutes=59))
        spec = vim.PerformanceManager.QuerySpec(
            entity=vim.VirtualMachine(vm_external_id, self.si._stub),
            metricId=[vim.PerformanceManager.MetricId(counterId=i, instance="") for i in self._counter_ids],
            intervalId=20,
            startTime=since,
        )
        out = []
        for ent in pm.QueryPerf([spec]) or []:
            for serie in ent.value:
                tipo, fator = self._counter_ids[serie.id.counterId]
                for info, v in zip(ent.sampleInfo, serie.value):
                    if v >= 0:  # -1 = amostra ausente
                        out.append(MetricPoint(info.timestamp, tipo, v * fator))
        return out
