"""Modelos do banco. Ver docs/ARCHITECTURE.md -> "Modelo de dados"."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def agora() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class HypervisorConnection(Base):
    __tablename__ = "hypervisor_connections"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(16))  # vmware | hyperv | proxmox
    nome: Mapped[str] = mapped_column(String(128))
    host: Mapped[str] = mapped_column(String(255))
    porta: Mapped[int]
    credenciais_criptografadas: Mapped[bytes] = mapped_column(LargeBinary)
    verificar_ssl: Mapped[bool] = mapped_column(default=True)
    site: Mapped[str | None] = mapped_column(String(128))
    ativo: Mapped[bool] = mapped_column(default=True)
    ultima_sincronizacao: Mapped[datetime | None]
    ultimo_erro: Mapped[str | None] = mapped_column(Text)
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class Host(Base):
    __tablename__ = "hosts"
    __table_args__ = (UniqueConstraint("connection_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("hypervisor_connections.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(128))
    nome: Mapped[str] = mapped_column(String(255))
    cluster: Mapped[str | None] = mapped_column(String(255))
    cpu_total: Mapped[float | None]  # GHz
    cpu_cores: Mapped[int | None]  # núcleos físicos
    ram_total_gb: Mapped[float | None]
    status: Mapped[str] = mapped_column(String(32))


class VirtualMachine(Base):
    __tablename__ = "virtual_machines"
    __table_args__ = (UniqueConstraint("connection_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(ForeignKey("hypervisor_connections.id", ondelete="CASCADE"))
    host_id: Mapped[int] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"))
    external_id: Mapped[str] = mapped_column(String(128))
    nome: Mapped[str] = mapped_column(String(255))
    vcpu: Mapped[int]
    ram_gb: Mapped[float]
    disco_gb: Mapped[float | None]
    so: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32))  # ligada | desligada | suspensa
    ip: Mapped[str | None] = mapped_column(String(64))
    ultima_sincronizacao: Mapped[datetime | None]


class Metric(Base):
    """Hypertable do TimescaleDB (criada na migration). PK composta inclui o tempo, como o Timescale exige."""
    __tablename__ = "metrics"

    timestamp: Mapped[datetime] = mapped_column(primary_key=True)
    vm_id: Mapped[int] = mapped_column(ForeignKey("virtual_machines.id", ondelete="CASCADE"), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(16), primary_key=True)  # cpu_pct | ram_pct | disk_iops | net_mbps
    valor: Mapped[float]


class Incident(Base):
    __tablename__ = "incidents"
    # external_id = id do evento na origem (ex.: eventid do Zabbix); permite resolver/atualizar sem duplicar
    __table_args__ = (UniqueConstraint("origem", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    vm_id: Mapped[int | None] = mapped_column(ForeignKey("virtual_machines.id", ondelete="SET NULL"))
    host_id: Mapped[int | None] = mapped_column(ForeignKey("hosts.id", ondelete="SET NULL"))
    origem: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str | None] = mapped_column(String(128))
    alvo: Mapped[str] = mapped_column(String(255))  # nome/IP como veio da origem (útil quando não casou)
    severidade: Mapped[str] = mapped_column(String(16))  # info | atencao | critico
    titulo: Mapped[str] = mapped_column(String(255))
    descricao: Mapped[str | None] = mapped_column(Text)
    aberto_em: Mapped[datetime]
    resolvido_em: Mapped[datetime | None]


class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[int] = mapped_column(primary_key=True)
    vm_id: Mapped[int] = mapped_column(ForeignKey("virtual_machines.id", ondelete="CASCADE"))
    acao: Mapped[str] = mapped_column(String(32))
    justificativa: Mapped[str] = mapped_column(Text)
    confianca: Mapped[float]
    gerado_por_provider: Mapped[str] = mapped_column(String(32))
    criado_em: Mapped[datetime] = mapped_column(default=agora)
    status: Mapped[str] = mapped_column(String(32), default="pendente")
    impacto_resumo: Mapped[str | None] = mapped_column(Text)
    nivel_risco: Mapped[str | None] = mapped_column(String(8))
    requer_reboot: Mapped[bool | None]
    aprovado_por: Mapped[str | None] = mapped_column(String(64))
    aprovado_em: Mapped[datetime | None]
    aplicado_em: Mapped[datetime | None]
    # auditoria: tamanho antes/depois e erro do hypervisor, se a execução falhou
    vcpu_antes: Mapped[int | None]
    ram_antes_gb: Mapped[float | None]
    vcpu_novo: Mapped[int | None]
    ram_nova_gb: Mapped[float | None]
    erro: Mapped[str | None] = mapped_column(Text)


class AppSetting(Base):
    """Configurações editáveis pela interface (Zabbix, provedor de IA...). Valor JSON criptografado."""
    __tablename__ = "app_settings"

    chave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valor_criptografado: Mapped[bytes] = mapped_column(LargeBinary)
    atualizado_em: Mapped[datetime] = mapped_column(default=agora, onupdate=agora)
