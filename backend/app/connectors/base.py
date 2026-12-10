"""
Interface comum que todo conector de hypervisor deve implementar.
Ver docs/ARCHITECTURE.md -> "Interface comum de conector".

Implementações concretas (Fase 1: vmware.py; Fase 2: proxmox.py, hyperv.py)
devem herdar desta classe e preencher os métodos abaixo. Nada no resto do
sistema (scheduler, API, motor de IA) deve depender de um hypervisor
específico -- sempre programar contra esta interface.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass
class HostData:
    external_id: str
    nome: str
    cluster: str | None
    cpu_total: float | None
    ram_total_gb: float | None
    status: str
    cpu_cores: int | None = None  # núcleos físicos (base da razão vCPU:pCPU)


@dataclass
class VMData:
    external_id: str
    nome: str
    host_external_id: str
    vcpu: int
    ram_gb: float
    disco_gb: float | None
    so: str | None
    status: str  # normalizado entre hypervisors: ligada | desligada | suspensa
    ip: str | None = None  # usado para casar incidentes externos com a VM


@dataclass
class MetricPoint:
    timestamp: datetime
    tipo: str  # "cpu_pct" | "ram_pct" | "disk_iops" | "disk_mbs" (MB/s) | "net_mbps"
    valor: float


@dataclass
class HostCapacity:
    """Usado pelo impact_calculator (Fase 3.5) antes de qualquer execução automática."""
    cpu_livre_ghz: float | None
    ram_livre_gb: float
    ram_alocada_pct: float  # overcommit atual do host, pra avaliar efeito em VMs vizinhas


class HypervisorConnector(ABC):
    """Contrato comum para VMware, Hyper-V e Proxmox."""

    @abstractmethod
    def test_connection(self) -> bool:
        ...

    @abstractmethod
    def list_hosts(self) -> list[HostData]:
        ...

    @abstractmethod
    def list_vms(self) -> list[VMData]:
        ...

    @abstractmethod
    def get_vm_metrics(self, vm_external_id: str, since: datetime) -> list[MetricPoint]:
        ...

    def close(self) -> None:
        """Libera a sessão com o hypervisor, se houver."""

    def get_host_capacity(self, host_external_id: str) -> HostCapacity:
        """Fase 3.5 — implementar por hypervisor quando a execução automática for construída."""
        raise NotImplementedError

    def reconfigure(self, vm_external_id: str, novo_vcpu: int | None, nova_ram_gb: float | None) -> bool:
        """Aplica o redimensionamento de verdade (None = não muda). Nunca chamar sem aprovação registrada
        (manual ou de política automática) e sem o impacto já calculado: só core/recomendacoes.aprovar chama.
        Nunca reinicia a VM. Devolve True se a mudança ficou pendente até o próximo reinício."""
        raise NotImplementedError
