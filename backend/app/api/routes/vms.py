from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Integer, and_, cast, func, select
from sqlalchemy.orm import Session

from app.core.alerts_ingest import RANK
from app.core.db import get_db
from app.core.models import Host, HypervisorConnection, Incident, Metric, VirtualMachine, agora

router = APIRouter()

# ponytail: limiar fixo por pico de CPU/RAM; Fase 3 cruza com recomendações
LIMIAR_CRITICO, LIMIAR_ATENCAO = 90, 75
SAUDE_RANK = {"sem_dados": -1, "ok": 0, "atencao": 1, "critico": 2}


def saude(status: str, metricas: dict[str, float], incidente: str | None = None) -> str:
    """Pior entre o uso atual (CPU/RAM) e o incidente aberto mais grave."""
    if status != "ligada" or not metricas:
        uso = "sem_dados"
    else:
        pico = max(metricas.get("cpu_pct", 0), metricas.get("ram_pct", 0))
        uso = "critico" if pico >= LIMIAR_CRITICO else "atencao" if pico >= LIMIAR_ATENCAO else "ok"
    inc = incidente if incidente in ("atencao", "critico") else None
    return max([uso, inc] if inc else [uso], key=SAUDE_RANK.__getitem__)


def _vms(db: Session, vm_id: int | None = None) -> list[dict]:
    # último valor de cada métrica por VM, olhando só a última hora (barato na hypertable)
    ultimos = (
        select(Metric.vm_id, Metric.tipo, func.max(Metric.timestamp).label("ts"))
        .where(Metric.timestamp > agora() - timedelta(hours=1))
        .group_by(Metric.vm_id, Metric.tipo)
    )
    if vm_id is not None:
        ultimos = ultimos.where(Metric.vm_id == vm_id)
    ultimos = ultimos.subquery()
    metricas: dict[int, dict[str, float]] = {}
    for vid, tipo, valor in db.execute(
        select(Metric.vm_id, Metric.tipo, Metric.valor).join(
            ultimos, and_(Metric.vm_id == ultimos.c.vm_id, Metric.tipo == ultimos.c.tipo,
                          Metric.timestamp == ultimos.c.ts))
    ):
        metricas.setdefault(vid, {})[tipo] = round(valor, 1)

    # incidentes abertos por VM: quantidade e severidade mais grave
    abertos: dict[int, list[str]] = {}
    for vid, sev in db.execute(select(Incident.vm_id, Incident.severidade).where(
            Incident.resolvido_em.is_(None), Incident.vm_id.is_not(None))):
        abertos.setdefault(vid, []).append(sev)

    q = (
        select(VirtualMachine, Host.nome, Host.cluster, HypervisorConnection.nome, HypervisorConnection.tipo,
               HypervisorConnection.site)
        .join(Host, VirtualMachine.host_id == Host.id)
        .join(HypervisorConnection, VirtualMachine.connection_id == HypervisorConnection.id)
        .order_by(VirtualMachine.nome)
    )
    if vm_id is not None:
        q = q.where(VirtualMachine.id == vm_id)
    out = []
    for vm, host, cluster, conexao, tipo, site in db.execute(q):
        m, incs = metricas.get(vm.id, {}), abertos.get(vm.id, [])
        pior_inc = max(incs, key=RANK.__getitem__) if incs else None
        out.append({
            "id": vm.id, "nome": vm.nome, "host": host, "cluster": cluster, "conexao": conexao,
            "hypervisor": tipo, "site": site, "vcpu": vm.vcpu, "ram_gb": round(vm.ram_gb, 1),
            "disco_gb": round(vm.disco_gb, 1) if vm.disco_gb is not None else None,
            "so": vm.so, "ip": vm.ip, "status": vm.status, "ultima_sincronizacao": vm.ultima_sincronizacao,
            "metricas": m, "incidentes_abertos": len(incs), "saude": saude(vm.status, m, pior_inc),
        })
    return out


@router.get("")
def listar(db: Session = Depends(get_db)):
    return _vms(db)


@router.get("/{vm_id}")
def detalhe(vm_id: int, db: Session = Depends(get_db)):
    vms = _vms(db, vm_id)
    if not vms:
        raise HTTPException(404, "VM não encontrada")
    return vms[0]


# janela -> tamanho do balde (s): ~300 pontos por série em qualquer período
BALDE = {24: 300, 24 * 7: 1800, 24 * 30: 7200}


@router.get("/{vm_id}/metrics")
def historico(vm_id: int, horas: int = Query(24, description="24, 168 ou 720"), db: Session = Depends(get_db)):
    """Série agregada por balde de tempo: uma linha por instante com média e pico de cada métrica."""
    seg = BALDE.get(horas, 300)
    pg = db.get_bind().dialect.name == "postgresql"
    epoch = func.extract("epoch", Metric.timestamp) if pg else func.strftime("%s", Metric.timestamp)
    balde = (cast(epoch / seg, Integer) * seg).label("t")
    rows = db.execute(
        select(balde, Metric.tipo, func.avg(Metric.valor), func.max(Metric.valor))
        .where(Metric.vm_id == vm_id, Metric.timestamp > agora() - timedelta(hours=horas))
        .group_by(balde, Metric.tipo).order_by(balde)
    )
    pontos: dict[int, dict] = {}
    for t, tipo, media, pico in rows:
        p = pontos.setdefault(int(t), {"t": int(t) * 1000})
        p[tipo], p[f"{tipo}_pico"] = round(media, 2), round(pico, 2)
    return list(pontos.values())
