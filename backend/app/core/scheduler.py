"""Coleta periódica: varre conexões ativas, sincroniza inventário e grava métricas novas."""
import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.connectors import CONNECTORS
from app.connectors.base import HypervisorConnector
from app.core.alerts_ingest import sync_zabbix, sync_zabbix_metricas
from app.core.app_settings import gravar, zabbix_config
from app.core.config import settings
from app.core.crypto import decrypt_json
from app.core.db import SessionLocal
from app.core.models import Host, HypervisorConnection, Metric, Tenant, VirtualMachine, agora
from app.core.tenancy import usar_tenant
from app.core.zabbix_client import ZabbixClient

log = logging.getLogger(__name__)
ESTADOS_COLETA = ("trial", "ativo", "carencia")


def por_empresa(fn):
    """Roda o job uma vez por empresa ativa, com o tenant no contexto. Erro numa empresa não para as outras."""
    def rodar():
        with SessionLocal() as db:
            ids = db.scalars(select(Tenant.id).where(Tenant.estado.in_(ESTADOS_COLETA)).order_by(Tenant.id)).all()
        for tid in ids:
            with usar_tenant(tid):
                try:
                    fn()
                except Exception:
                    log.exception("job %s falhou na empresa %s", getattr(fn, "__name__", fn), tid)
    rodar.__name__ = f"por_empresa_{getattr(fn, '__name__', 'job')}"
    return rodar


def build_connector(conn: HypervisorConnection) -> HypervisorConnector:
    cred = decrypt_json(conn.credenciais_criptografadas)
    return CONNECTORS[conn.tipo](conn.host, conn.porta, cred["usuario"], cred["senha"], conn.verificar_ssl)


def _utc(dt: datetime | None) -> datetime | None:
    # SQLite devolve datetime sem fuso; Postgres devolve com.
    return dt.replace(tzinfo=timezone.utc) if dt and dt.tzinfo is None else dt


def _upsert(db: Session, model, connection_id: int, external_id: str, **campos):
    row = db.scalar(select(model).where(model.connection_id == connection_id, model.external_id == external_id))
    if row is None:
        row = model(connection_id=connection_id, external_id=external_id)
        db.add(row)
    for k, v in campos.items():
        setattr(row, k, v)
    db.flush()
    return row


def sync_connection(db: Session, conn: HypervisorConnection, connector: HypervisorConnector | None = None) -> None:
    """Sincroniza uma conexão. Erros ficam gravados em conn.ultimo_erro (não propaga)."""
    try:
        connector = connector or build_connector(conn)
        now = agora()
        hosts = {h.external_id: _upsert(db, Host, conn.id, h.external_id, nome=h.nome, cluster=h.cluster,
                                        cpu_total=h.cpu_total, ram_total_gb=h.ram_total_gb, status=h.status,
                                        cpu_cores=h.cpu_cores)
                 for h in connector.list_hosts()}

        # ponytail: VMs removidas do hypervisor continuam no banco; limpar quando virar problema
        for v in connector.list_vms():
            vm = _upsert(db, VirtualMachine, conn.id, v.external_id, host_id=hosts[v.host_external_id].id,
                         nome=v.nome, vcpu=v.vcpu, ram_gb=v.ram_gb, disco_gb=v.disco_gb, so=v.so,
                         status=v.status, ip=v.ip, ultima_sincronizacao=now)
            if v.status != "ligada":
                continue
            ultimo = _utc(db.scalar(select(func.max(Metric.timestamp)).where(Metric.vm_id == vm.id)))
            try:
                pontos = connector.get_vm_metrics(v.external_id, ultimo or now - timedelta(days=30))  # 1ª coleta: o histórico que o hypervisor tiver
            except Exception:
                log.exception("falha ao coletar métricas da VM %s", v.nome)
                continue
            db.add_all(Metric(timestamp=p.timestamp, vm_id=vm.id, tipo=p.tipo, valor=p.valor)
                       for p in pontos if ultimo is None or p.timestamp > ultimo)

        conn.ultima_sincronizacao, conn.ultimo_erro = now, None
        db.commit()
    except Exception as e:
        log.exception("falha ao sincronizar conexão %s", conn.nome)
        db.rollback()
        conn.ultimo_erro = str(e) or e.__class__.__name__
        db.commit()
    finally:
        if connector:
            connector.close()


def collect_all() -> None:
    with SessionLocal() as db:
        for conn in db.scalars(select(HypervisorConnection).where(HypervisorConnection.ativo)).all():
            sync_connection(db, conn)
        try:
            from app.core.recomendacoes import sincronizar
            sincronizar(db)
        except Exception:
            db.rollback()
            log.exception("falha ao gerar recomendações")


def collect_zabbix() -> None:
    with SessionLocal() as db:
        cfg = zabbix_config(db)
        if cfg and cfg.get("ativo", True):
            sync_zabbix_config(db, cfg)


def sync_zabbix_config(db, cfg: dict) -> int:
    """Puxa do Zabbix e guarda última sincronização/erro (mostrados em /settings). Não levanta."""
    status = {"ultima_sincronizacao": None, "ultimo_erro": None, "eventos": 0}
    try:
        client = ZabbixClient(cfg["url"], cfg["token"], cfg.get("verificar_ssl", True))
        status["eventos"] = sync_zabbix(db, client, cfg.get("mapa"))
        status["pontos_agente"] = sync_zabbix_metricas(db, client, cfg.get("mapa"))
        status["ultima_sincronizacao"] = datetime.now(timezone.utc).isoformat()
    except Exception as e:
        db.rollback()
        log.exception("falha ao puxar incidentes do Zabbix")
        status["ultimo_erro"] = str(e)[:500]
    gravar(db, "zabbix_status", status)
    return status["eventos"]


def analise_ia_diaria() -> None:
    from app.ai.assistente import config, gerar_analise
    with SessionLocal() as db:
        if config(db):
            gerar_analise(db)


def start_scheduler() -> BackgroundScheduler:
    sched = BackgroundScheduler()
    opts = dict(trigger="interval", minutes=settings.metrics_poll_interval_minutes,
                next_run_time=datetime.now(timezone.utc), max_instances=1, coalesce=True)
    sched.add_job(por_empresa(collect_all), **opts)
    sched.add_job(por_empresa(collect_zabbix), **opts)  # sem config (interface ou .env) não faz nada
    # Análise da IA: todo dia (cron em UTC; padrão 9h UTC = 6h de Brasília). Sem IA configurada, não faz nada.
    sched.add_job(por_empresa(analise_ia_diaria), CronTrigger.from_crontab(settings.ia_analise_cron, timezone="UTC"),
                  max_instances=1, coalesce=True)
    sched.start()
    return sched
