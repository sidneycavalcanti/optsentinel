"""Ingestão de incidentes externos (webhook genérico, Zabbix) -> tabela Incident, associados à VM/host."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.models import Host, Incident, Metric, VirtualMachine, agora

# Vocabulário de várias ferramentas -> info | atencao | critico (mesmas cores de status do app)
_CRITICO = {"critico", "crítico", "critical", "disaster", "desastre", "high", "alta", "5", "4"}
_ATENCAO = {"atencao", "atenção", "warning", "aviso", "average", "media", "média", "medium", "3", "2"}
RANK = {"info": 0, "atencao": 1, "critico": 2}


def normalizar_severidade(s: str | int | None) -> str:
    s = str(s or "").strip().lower()
    return "critico" if s in _CRITICO else "atencao" if s in _ATENCAO else "info"


def associar(db: Session, alvos: list[str]) -> tuple[int | None, int | None]:
    """Casa nome/IP vindo da origem com uma VM (nome ou IP) ou, se não achar, com um host (nome)."""
    for alvo in filter(None, (a.strip() for a in alvos)):
        vm_id = db.scalar(select(VirtualMachine.id).where(
            or_(func.lower(VirtualMachine.nome) == alvo.lower(), VirtualMachine.ip == alvo)).limit(1))
        if vm_id:
            return vm_id, None
        host_id = db.scalar(select(Host.id).where(func.lower(Host.nome) == alvo.lower()).limit(1))
        if host_id:
            return None, host_id
    return None, None


def registrar(db: Session, *, origem: str, alvos: list[str], severidade: str | int | None, titulo: str,
              descricao: str | None = None, aberto_em: datetime | None = None,
              resolvido_em: datetime | None = None, external_id: str | None = None) -> Incident:
    """Cria o incidente, ou atualiza o existente com mesmo (origem, external_id) — ex.: evento de recuperação."""
    inc = None
    if external_id:
        inc = db.scalar(select(Incident).where(Incident.origem == origem, Incident.external_id == external_id))
    if inc is None:
        vm_id, host_id = associar(db, alvos)
        inc = Incident(origem=origem, external_id=external_id, alvo=next(filter(None, alvos), "?"),
                       vm_id=vm_id, host_id=host_id, aberto_em=aberto_em or agora())
        db.add(inc)
    inc.severidade = normalizar_severidade(severidade)
    inc.titulo = titulo[:255]
    inc.descricao = descricao or inc.descricao
    inc.resolvido_em = resolvido_em or inc.resolvido_em
    db.flush()
    return inc


def sync_zabbix(db: Session, client, mapa: dict[str, str] | None = None) -> int:
    """Puxa eventos novos do Zabbix e atualiza os que estavam abertos aqui (resolução).
    `mapa` (host do Zabbix em minúsculas -> nome da VM/host) cobre nomes diferentes nos dois lados."""
    mapa = mapa or {}
    trocar = lambda alvos: [mapa.get(a.lower(), a) for a in alvos] + alvos
    ultimo = db.scalar(select(func.max(Incident.aberto_em)).where(Incident.origem == "zabbix"))
    desde = ultimo or agora() - timedelta(days=7)
    abertos = db.scalars(select(Incident.external_id).where(
        Incident.origem == "zabbix", Incident.resolvido_em.is_(None), Incident.external_id.is_not(None))).all()
    eventos = client.eventos(desde=desde) + (client.eventos(ids=list(abertos)) if abertos else [])
    for ev in eventos:
        registrar(db, origem="zabbix", **{**ev, "alvos": trocar(ev["alvos"])})
    # incidentes que não casaram antes (ex.: mapa editado depois) tentam de novo
    for inc in db.scalars(select(Incident).where(
            Incident.origem == "zabbix", Incident.vm_id.is_(None), Incident.host_id.is_(None))):
        inc.vm_id, inc.host_id = associar(db, trocar([inc.alvo]))
    db.commit()
    return len(eventos)


def sync_zabbix_metricas(db: Session, client, mapa: dict[str, str] | None = None, dias: int = 30) -> int:
    """CPU/RAM medidas pelo agente Zabbix dentro das VMs -> Metric (tipos *_agente). Devolve pontos gravados."""
    mapa = mapa or {}
    total = 0
    for it in client.itens_agente():
        vm_id, _ = associar(db, [mapa.get(a.lower(), a) for a in it["alvos"]] + it["alvos"])
        if not vm_id:
            continue
        ultimo = db.scalar(select(func.max(Metric.timestamp)).where(Metric.vm_id == vm_id, Metric.tipo == it["tipo"]))
        if ultimo and ultimo.tzinfo is None:
            ultimo = ultimo.replace(tzinfo=timezone.utc)
        desde = ultimo + timedelta(minutes=5) if ultimo else agora() - timedelta(days=dias)
        pts = client.historico(it["itemid"], it["value_type"], desde)
        db.add_all(Metric(timestamp=t, vm_id=vm_id, tipo=it["tipo"], valor=v) for t, v in pts)
        total += len(pts)
    db.commit()
    return total
