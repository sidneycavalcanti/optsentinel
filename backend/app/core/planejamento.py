"""Planejamento: quantos hosts cabem o ambiente (consolidação + economia) e quando cada host enche (previsão).

Consolidação, por grupo de migração (mesma conexão e cluster):
- Capacidade de um host = RAM física (até 100% alocada) e núcleos × 3 (vCPU:pCPU saudável).
- Mantém os maiores hosts até a demanda caber, + 1 de reserva (N+1, para manutenção/falha) quando o grupo tem 2+.
- Economia = hosts que sobram × (núcleos × custo do núcleo/ano + custo fixo do host/ano), custos em Configurações.
  Licença por núcleo (vSphere, Windows Datacenter) só cai quando um host inteiro sai: reduzir vCPU sozinho não economiza.
Previsão: regressão linear do uso diário somado das VMs de cada host (RAM em GB, CPU em núcleos) até 90% da capacidade.
"""
import math
from datetime import timedelta
from statistics import linear_regression

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.app_settings import ler
from app.core.models import Metric, VirtualMachine, agora
from app.core.rightsizing import RAM_ALOC, RAZAO_CPU

LIMITE_PREVISAO = 90.0
MIN_DIAS_PREVISAO = 14


def custos(db: Session) -> dict:
    return {"nucleo_ano": 0.0, "host_ano": 0.0, "moeda": "R$", **(ler(db, "custos") or {})}


def _necessarios(hosts: list[dict], vcpu: float, ram: float) -> int:
    """Quantos dos maiores hosts comportam a demanda (sem contar a reserva)."""
    # ponytail: soma de capacidade, não bin packing por VM; uma VM maior que o host que sobra pode não caber
    cap_cpu = cap_ram = 0.0
    for n, h in enumerate(hosts, 1):
        cap_cpu += (h["cpu_cores"] or 0) * RAZAO_CPU[0]
        cap_ram += h["ram_total_gb"] * RAM_ALOC[0] / 100
        if cap_cpu >= vcpu and cap_ram >= ram:
            return n
    return len(hosts)


def consolidacao(db: Session, cap: dict) -> dict:
    c = custos(db)
    grupos: dict = {}
    for h in cap["hosts"]:
        if h["status"] != "offline" or h["vms_ligadas"]:
            grupos.setdefault((h["conexao_id"], h["cluster"] or h["nome"]), []).append(h)
    out = []
    for (_, nome), hosts in grupos.items():
        hosts.sort(key=lambda h: (h["ram_total_gb"], h["cpu_cores"] or 0), reverse=True)
        reserva = 1 if len(hosts) > 1 else 0
        hoje = min(_necessarios(hosts, sum(h["vcpu_alocadas"] for h in hosts), sum(h["ram_alocada_gb"] for h in hosts)) + reserva, len(hosts))
        depois = min(_necessarios(hosts, sum(h["vcpu_depois"] for h in hosts), sum(h["ram_depois_gb"] for h in hosts)) + reserva, len(hosts))
        livres = hosts[depois:]
        economia = sum((h["cpu_cores"] or 0) * c["nucleo_ano"] + c["host_ano"] for h in livres)
        out.append({"grupo": nome, "site": hosts[0]["site"], "hosts": len(hosts), "necessarios_hoje": hoje,
                    "necessarios_depois": depois, "reserva": reserva, "liberaveis": [h["nome"] for h in livres],
                    "nucleos_liberaveis": sum(h["cpu_cores"] or 0 for h in livres), "economia_ano": round(economia, 2)})
    return {"grupos": out, "custos": c, "economia_ano": round(sum(g["economia_ano"] for g in out), 2),
            "hosts_liberaveis": sum(len(g["liberaveis"]) for g in out)}


def previsao(db: Session, cap: dict) -> list[dict]:
    pg = db.bind.dialect.name == "postgresql"
    dia = func.date_trunc("day", Metric.timestamp) if pg else func.date(Metric.timestamp)
    rows = db.execute(
        select(dia, Metric.vm_id, Metric.tipo, func.avg(Metric.valor))
        .where(Metric.timestamp > agora() - timedelta(days=180),
               Metric.tipo.in_(("cpu_pct", "ram_pct", "cpu_pct_agente", "ram_pct_agente")))
        .group_by(dia, Metric.vm_id, Metric.tipo)).all()
    vms = {v.id: v for v in db.scalars(select(VirtualMachine))}
    uso: dict = {}  # (vm, dia) -> {tipo: %}
    for d, vm_id, tipo, v in rows:
        uso.setdefault((vm_id, str(d)[:10]), {})[tipo] = float(v)
    # ponytail: usa o tamanho ATUAL da VM para converter % em GB/núcleos também nos dias antigos
    por_host: dict = {}  # host_id -> dia -> [ram_gb, cpu_nucleos]
    for (vm_id, d), t in uso.items():
        vm = vms.get(vm_id)
        if not vm:
            continue
        ram = t.get("ram_pct_agente", t.get("ram_pct"))
        cpu = t.get("cpu_pct_agente", t.get("cpu_pct"))
        acc = por_host.setdefault(vm.host_id, {}).setdefault(d, [0.0, 0.0])
        acc[0] += (ram or 0) * vm.ram_gb / 100
        acc[1] += (cpu or 0) * vm.vcpu / 100

    out = []
    for h in cap["hosts"]:
        serie = sorted(por_host.get(h["id"], {}).items())
        item = {"id": h["id"], "nome": h["nome"], "site": h["site"], "dias_dados": len(serie), "ram": None, "cpu": None}
        out.append(item)
        if len(serie) < MIN_DIAS_PREVISAO:
            continue
        x = list(range(len(serie)))
        for chave, idx, limite, unid in (("ram", 0, h["ram_total_gb"], "GB"), ("cpu", 1, h["cpu_cores"], "núcleos")):
            if not limite:
                continue
            y = [v[idx] for _, v in serie]
            incl, base = linear_regression(x, y)
            atual = incl * x[-1] + base
            alvo = limite * LIMITE_PREVISAO / 100
            dias = None if incl <= 0 else max((alvo - atual) / incl, 0)
            item[chave] = {"uso_atual": round(atual, 1), "capacidade": round(limite, 1), "unidade": unid,
                           "crescimento_mes": round(incl * 30, 2),
                           "meses_ate_limite": None if dias is None else round(dias / 30, 1)}
    return out


def completo(db: Session, cap: dict) -> dict:
    return {**cap, "consolidacao": consolidacao(db, cap), "previsao": previsao(db, cap)}
