"""Modelos do banco. Ver docs/ARCHITECTURE.md -> "Modelo de dados"."""
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.tenancy import TenantMixin, tenant_atual


def agora() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class HypervisorConnection(TenantMixin, Base):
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


class Host(TenantMixin, Base):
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


class VirtualMachine(TenantMixin, Base):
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


class Metric(TenantMixin, Base):
    """Hypertable do TimescaleDB (criada na migration). PK composta inclui o tempo, como o Timescale exige."""
    __tablename__ = "metrics"

    timestamp: Mapped[datetime] = mapped_column(primary_key=True)
    vm_id: Mapped[int] = mapped_column(ForeignKey("virtual_machines.id", ondelete="CASCADE"), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(16), primary_key=True)  # cpu_pct | ram_pct | disk_iops | net_mbps
    valor: Mapped[float]


class Incident(TenantMixin, Base):
    __tablename__ = "incidents"
    # external_id = id do evento na origem (ex.: eventid do Zabbix); permite resolver/atualizar sem duplicar
    __table_args__ = (UniqueConstraint("tenant_id", "origem", "external_id"),)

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


class Recommendation(TenantMixin, Base):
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


class AppSetting(TenantMixin, Base):
    """Configurações editáveis pela interface (Zabbix, IA, SSO...), por empresa. Valor JSON criptografado."""
    __tablename__ = "app_settings"

    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True,
                                           default=tenant_atual)
    chave: Mapped[str] = mapped_column(String(64), primary_key=True)
    valor_criptografado: Mapped[bytes] = mapped_column(LargeBinary)
    atualizado_em: Mapped[datetime] = mapped_column(default=agora, onupdate=agora)


class Tenant(Base):
    """Empresa cliente. Sem TenantMixin: o login precisa achar a empresa antes de existir tenant no contexto."""
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    estado: Mapped[str] = mapped_column(String(16), default="trial")  # trial|ativo|carencia|bloqueado|cancelado
    trial_ate: Mapped[datetime | None]
    dek_cifrada: Mapped[bytes] = mapped_column(LargeBinary)  # chave de dados da empresa, cifrada pela KEK
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)  # None = dono
    email: Mapped[str] = mapped_column(String(255), unique=True)  # sempre minúsculo; no Lab migrado pode ser o login antigo
    nome: Mapped[str | None] = mapped_column(String(160))
    senha_hash: Mapped[str | None] = mapped_column(String(255))  # None = só entra pelo Google
    google_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    papel: Mapped[str] = mapped_column(String(16), default="admin")  # admin | leitura | dono
    email_confirmado: Mapped[bool] = mapped_column(default=False)
    criado_em: Mapped[datetime] = mapped_column(default=agora)


class Sessao(Base):
    __tablename__ = "sessoes"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    papel: Mapped[str] = mapped_column(String(16))
    origem: Mapped[str] = mapped_column(String(16))  # local | google | sso
    ip: Mapped[str | None] = mapped_column(String(64))
    criado_em: Mapped[datetime] = mapped_column(default=agora)
    ultimo_uso: Mapped[datetime] = mapped_column(default=agora)


class TokenUso(Base):
    """Token de uso único (confirmar e-mail, convite). Só o hash SHA-256 fica no banco."""
    __tablename__ = "tokens_uso"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo: Mapped[str] = mapped_column(String(16))  # confirmar | convite
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    email: Mapped[str] = mapped_column(String(255))
    papel: Mapped[str | None] = mapped_column(String(16))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"))
    expira_em: Mapped[datetime]
    usado_em: Mapped[datetime | None]
