"""Conector Microsoft Hyper-V via PowerShell remoto (WinRM / pywinrm)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import winrm

from app.connectors.base import HostData, HypervisorConnector, MetricPoint, VMData
from app.core.models import agora

GB = 1024**3
STATUS = {"Running": "ligada", "Off": "desligada", "Paused": "suspensa", "Saved": "suspensa"}

PS_HOST = r"""
$h = Get-VMHost; $p = @(Get-CimInstance Win32_Processor)
ConvertTo-Json -Compress -InputObject @{
  Nome = $h.ComputerName; Mhz = $p[0].MaxClockSpeed
  Cores = ($p | Measure-Object NumberOfCores -Sum).Sum; Ram = $h.MemoryCapacity }
"""

PS_VMS = r"""
ConvertTo-Json -Compress -Depth 3 -InputObject @(Get-VM | ForEach-Object { @{
  Id = $_.VMId.ToString(); Nome = $_.Name; HostName = $_.ComputerName; Cpu = $_.ProcessorCount
  RamStartup = $_.MemoryStartup; RamAssigned = $_.MemoryAssigned; RamDemand = $_.MemoryDemand
  CpuUso = $_.CPUUsage; Estado = $_.State.ToString()
  Ip = @($_.NetworkAdapters.IPAddresses | Where-Object { $_ -match '^\d+\.\d+\.\d+\.\d+$' })[0]
  Disco = (Get-VHD -VMId $_.VMId -ErrorAction SilentlyContinue | Measure-Object Size -Sum).Sum } })
"""


class HyperVConnector(HypervisorConnector):
    """Um host Hyper-V por conexão (WinRM 5986 HTTPS ou 5985 HTTP).
    Hyper-V não guarda histórico: cada coleta grava o valor do momento (CPUUsage / MemoryDemand do Get-VM)."""

    # ponytail: sem disco/rede por VM (exige Enable-VMResourceMetering ou Get-Counter); sem failover cluster

    def __init__(self, host: str, porta: int, usuario: str, senha: str, verificar_ssl: bool = True):
        esquema = "http" if porta == 5985 else "https"
        self._s = winrm.Session(f"{esquema}://{host}:{porta}/wsman", auth=(usuario, senha), transport="ntlm",
                                server_cert_validation="validate" if verificar_ssl else "ignore")
        self._uso: dict[str, tuple[float | None, float | None]] = {}

    def _ps(self, script: str):
        r = self._s.run_ps(script)
        if r.status_code != 0:
            raise RuntimeError(r.std_err.decode(errors="replace")[:500])
        out = r.std_out.decode(errors="replace").strip()
        return json.loads(out) if out else None

    def test_connection(self) -> bool:
        self._ps("Get-VMHost | Out-Null")
        return True

    def list_hosts(self) -> list[HostData]:
        h = self._ps(PS_HOST)
        return [HostData(external_id=h["Nome"], nome=h["Nome"], cluster=None,
                         cpu_total=h["Cores"] * h["Mhz"] / 1000, ram_total_gb=h["Ram"] / GB, status="green",
                         cpu_cores=h["Cores"])]

    def list_vms(self) -> list[VMData]:
        out = []
        for v in self._ps(PS_VMS) or []:
            ram_pct = v["RamDemand"] / v["RamAssigned"] * 100 if v.get("RamAssigned") else None
            self._uso[v["Id"]] = (v.get("CpuUso"), ram_pct)
            out.append(VMData(
                external_id=v["Id"], nome=v["Nome"], host_external_id=v["HostName"], vcpu=v["Cpu"],
                ram_gb=v["RamStartup"] / GB, disco_gb=v["Disco"] / GB if v.get("Disco") else None,
                so=None, status=STATUS.get(v["Estado"], v["Estado"].lower()), ip=v.get("Ip"),
            ))
        return out

    def reconfigure(self, vm_external_id: str, novo_vcpu: int | None, nova_ram_gb: float | None) -> bool:
        # Set-VMProcessor exige VM desligada; memória estática muda ligada no Windows Server 2016+
        ps = [f"$vm = Get-VM -Id '{uuid.UUID(vm_external_id)}'"]  # UUID valida o id (vai dentro do script)
        if novo_vcpu:
            ps.append(f"Set-VMProcessor -VM $vm -Count {int(novo_vcpu)}")
        if nova_ram_gb:
            ps.append(f"Set-VMMemory -VM $vm -StartupBytes {int(nova_ram_gb * 1024) * 1024 * 1024}")
        self._ps("; ".join(ps))
        return False

    def get_vm_metrics(self, vm_external_id: str, since: datetime) -> list[MetricPoint]:
        if vm_external_id not in self._uso:
            self.list_vms()
        cpu, ram = self._uso.get(vm_external_id, (None, None))
        now = agora()
        return [MetricPoint(now, t, v) for t, v in (("cpu_pct", cpu), ("ram_pct", ram)) if v is not None]
