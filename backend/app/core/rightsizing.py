"""Dimensionamento determinístico (sem IA) de VMs e hosts, com as regras usuais de mercado.

Referências que as regras seguem (VMware Aria Operations, AWS Compute Optimizer, Turbonomic, guias de
"right-sizing" de vSphere/Proxmox):
- Demanda = percentil 95 do uso na janela (padrão 30 dias), em baldes de 15 min: ignora picos isolados,
  mas não esconde carga sustentada.
- Tamanho-alvo deixa folga: CPU a ~70% e RAM a ~80% da nova capacidade no P95.
- Subdimensionada: CPU P95 > 80% ou RAM P95 > 90%. Superdimensionada: CPU P95 < 30% / RAM P95 < 50%.
- Mudança gradual: no máximo metade a menos ou o dobro a mais por ciclo; mínimo 1 vCPU / 1 GB.
- Uma VM não deve ter mais vCPUs que os núcleos físicos do host (co-scheduling/NUMA).
- Fonte: quando a VM tem agente Zabbix (CPU/RAM medidos dentro do SO), ele tem prioridade sobre o hypervisor,
  que mede a RAM pelo lado do host (inclui cache de disco da VM e superestima o uso).
- Sazonalidade (hotelaria, varejo): redução nunca deixa o maior pico sustentado do último ano (balde de 15 min)
  passar de 90% do novo tamanho; com menos de 60 dias de dados, avisa que a alta temporada não foi vista.
- Host: vCPU:pCPU até 3:1 saudável, até 5:1 atenção, acima crítico (produção); RAM alocada até 100% da
  física saudável, até 120% atenção (overcommit), acima crítico.
"""
import math
from datetime import timedelta
from statistics import quantiles

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from app.core.models import Host, HypervisorConnection, Incident, Metric, VirtualMachine, agora

CPU_ALVO, RAM_ALVO = 70.0, 80.0
CPU_SUB, CPU_SOBRA = 80.0, 30.0
RAM_SUB, RAM_SOBRA = 90.0, 50.0
RAZAO_CPU = (3.0, 5.0)  # vCPU:pCPU — até ok, até atenção
RAM_ALOC = (100.0, 120.0)  # % da RAM física alocada
BALDE_S = 900
MIN_DIAS = 1.0  # menos que isso: só coleta, sem recomendação
PICO_MAX = 90.0  # redução: o pico do último ano tem de caber abaixo disso no novo tamanho
DIAS_SAZONAL = 60  # abaixo disso a redução sai com aviso de sazonalidade
TIPOS = ("cpu_pct", "ram_pct", "cpu_pct_agente", "ram_pct_agente")


def _p95(v: list[float]) -> float:
    return quantiles(v, n=20, method="inclusive")[-1] if len(v) > 1 else v[0]


def _balde(db: Session):
    pg = db.bind.dialect.name == "postgresql"
    epoch = func.extract("epoch", Metric.timestamp) if pg else func.strftime("%s", Metric.timestamp)
    return (cast(epoch / BALDE_S, Integer) * BALDE_S).label("t")


def _picos_ano(db: Session) -> dict[tuple[int, str], float]:
    """Maior média de 15 min de cada VM/métrica no último ano (pega a alta temporada passada)."""
    balde = _balde(db)
    sub = (select(Metric.vm_id, Metric.tipo, balde, func.avg(Metric.valor).label("v"))
           .where(Metric.timestamp > agora() - timedelta(days=365), Metric.tipo.in_(TIPOS))
           .group_by(Metric.vm_id, Metric.tipo, balde).subquery())
    return {(vm, t): float(v) for vm, t, v in db.execute(
        select(sub.c.vm_id, sub.c.tipo, func.max(sub.c.v)).group_by(sub.c.vm_id, sub.c.tipo))}


def _series(db: Session, desde) -> dict[int, dict[str, list[tuple[int, float]]]]:
    balde = _balde(db)
    rows = db.execute(
        select(Metric.vm_id, Metric.tipo, balde, func.avg(Metric.valor))
        .where(Metric.timestamp > desde, Metric.tipo.in_(TIPOS))
        .group_by(Metric.vm_id, Metric.tipo, balde)
    ).all()
    out: dict = {}
    for vm_id, tipo, t, v in rows:
        out.setdefault(vm_id, {}).setdefault(tipo, []).append((int(t), float(v)))
    return out


def _recurso(atual: float, p95: float, alvo: float, sub: float, sobra: float, passo: float, minimo: float):
    """-> (ação, recomendado). Arredonda para cima no passo (1 vCPU / 1 GB)."""
    ideal = math.ceil(atual * p95 / alvo / passo) * passo
    ideal = min(max(ideal, minimo, math.ceil(atual / 2 / passo) * passo), atual * 2)
    if p95 > sub:
        return "aumentar", max(ideal, atual + passo)
    if p95 < sobra and ideal < atual:
        return "reduzir", ideal
    return "manter", atual


def _nivel(valor: float | None, faixas: tuple[float, float]) -> str:
    if valor is None:
        return "sem_dados"
    return "ok" if valor <= faixas[0] else "atencao" if valor <= faixas[1] else "critico"


def analisar(db: Session, dias: int = 30, site: str | None = None) -> dict:
    desde = agora() - timedelta(days=dias)
    series = _series(db, desde)
    picos_ano = _picos_ano(db)
    todas = list(db.scalars(select(HypervisorConnection)))
    conns = {c.id: c for c in todas if not site or (c.site or "Sem site") == site}
    hosts = {h.id: h for h in db.scalars(select(Host).where(Host.connection_id.in_(conns)))}
    tipo_conn = {i: c.tipo for i, c in conns.items()}
    incidentes = dict(db.execute(
        select(Incident.vm_id, func.count()).where(Incident.aberto_em > desde, Incident.vm_id.is_not(None))
        .group_by(Incident.vm_id)).all())
    incidentes_host = dict(db.execute(
        select(Incident.host_id, func.count()).where(Incident.aberto_em > desde, Incident.host_id.is_not(None))
        .group_by(Incident.host_id)).all())

    def cobertura_de(pts):
        return (max(t for t, _ in pts) - min(t for t, _ in pts)) / 86400 if len(pts) > 1 else 0.0

    vms = []
    for vm in db.scalars(select(VirtualMachine).where(VirtualMachine.connection_id.in_(conns)).order_by(VirtualMachine.nome)):
        host = hosts.get(vm.host_id)
        s = series.get(vm.id, {})
        # fonte por recurso: agente Zabbix (dentro da VM) se tiver dados suficientes, senão hypervisor
        fontes = {}
        for r in ("cpu_pct", "ram_pct"):
            ag = s.get(f"{r}_agente", [])
            fontes[r] = "agente" if cobertura_de(ag) >= MIN_DIAS else "hypervisor"
            if fontes[r] == "agente":
                s[r] = ag
        cobertura = max(cobertura_de(s.get("cpu_pct", [])), cobertura_de(s.get("ram_pct", [])))
        item = {
            "id": vm.id, "nome": vm.nome, "host": host.nome if host else None, "status": vm.status,
            "hypervisor": tipo_conn.get(vm.connection_id), "site": conns[vm.connection_id].site, "vcpu": vm.vcpu, "ram_gb": vm.ram_gb,
            "cobertura_dias": round(cobertura, 1), "incidentes": incidentes.get(vm.id, 0),
            "incidentes_host": incidentes_host.get(vm.host_id, 0),
            "fontes": {"cpu": fontes["cpu_pct"], "ram": fontes["ram_pct"]},
            "cpu": None, "ram": None, "acao": "coletando", "confianca": None, "justificativa": [], "avisos": [],
        }
        vms.append(item)
        if vm.status != "ligada":
            item["acao"] = "desligada"
            item["justificativa"].append("VM desligada: não consome CPU/RAM do host agora (fica fora da alocação do host), só disco. Se for ligada, volta a disputar recurso; avalie remover ou arquivar se não for mais usada.")
            continue
        if cobertura < MIN_DIAS:
            item["justificativa"].append(f"Só {cobertura:.1f} dia(s) de dados; a recomendação sai a partir de {MIN_DIAS:.0f} dia.")
            continue

        acoes = []
        for tipo, chave, atual, alvo, sub, sobra, passo, unid in (
            ("cpu_pct", "cpu", vm.vcpu, CPU_ALVO, CPU_SUB, CPU_SOBRA, 1, "vCPU"),
            ("ram_pct", "ram", vm.ram_gb, RAM_ALVO, RAM_SUB, RAM_SOBRA, 1, "GB"),
        ):
            vals = [v for _, v in s.get(tipo, [])]
            if not vals or not atual:
                continue
            p95 = _p95(vals)
            acao, rec = _recurso(atual, p95, alvo, sub, sobra, passo, 1)
            pico_ano = picos_ano.get((vm.id, f"{tipo}_agente" if fontes[tipo] == "agente" else tipo), max(vals))
            if acao == "reduzir":
                piso = math.ceil(atual * pico_ano / PICO_MAX / passo) * passo
                if piso > rec:
                    rec = min(piso, atual)
                    item["avisos"].append(f"{chave.upper()}: o pico de {pico_ano:.0f}% no último ano não caberia em menos de "
                                          f"{rec:g} {unid} (limite {PICO_MAX:.0f}% no pico).")
                    if rec == atual:
                        acao = "manter"
                if acao == "reduzir" and cobertura < DIAS_SAZONAL:
                    item["avisos"].append(f"{chave.upper()}: só {cobertura:.0f} dias de histórico, sem uma alta temporada. "
                                          "Reduza depois de observar o período de maior movimento.")
            if chave == "cpu" and host and host.cpu_cores and rec > host.cpu_cores:
                rec = max(atual, host.cpu_cores)
                item["avisos"].append(f"Limitado a {host.cpu_cores} vCPU: núcleos físicos do host {host.nome}.")
            item[chave] = {"media": round(sum(vals) / len(vals), 1), "p95": round(p95, 1), "pico": round(max(vals), 1),
                           "atual": atual, "recomendado": rec, "acao": acao}
            acoes.append(acao)
            fmt = lambda x: f"{x:g} {unid}"  # noqa: E731
            if acao == "aumentar":
                item["justificativa"].append(f"{chave.upper()} no P95 em {p95:.0f}% (limite {sub:.0f}%): de {fmt(atual)} para {fmt(rec)} deixa ~{100 - alvo:.0f}% de folga.")
            elif acao == "reduzir":
                item["justificativa"].append(f"{chave.upper()} no P95 em só {p95:.0f}% (pico {max(vals):.0f}%): {fmt(rec)} bastam com ~{100 - alvo:.0f}% de folga; libera {fmt(atual - rec)}.")
            else:
                item["justificativa"].append(f"{chave.upper()} adequada: P95 {p95:.0f}%, pico {max(vals):.0f}%.")

        if item["hypervisor"] == "proxmox" and fontes["ram_pct"] == "hypervisor" and item["ram"] and item["ram"]["acao"] != "manter":
            item["avisos"].append("O Proxmox mede a RAM pelo lado do host (inclui cache de disco da VM). Confirme o uso real "
                                  "dentro da VM, ou instale qemu-guest-agent + balloon, antes de mudar a RAM.")
        if item["incidentes"] and "aumentar" in acoes:
            item["justificativa"].append(f"{item['incidentes']} incidente(s) no período reforçam a falta de recurso.")
        item["acao"] = "aumentar" if "aumentar" in acoes else "reduzir" if "reduzir" in acoes else "manter"
        item["confianca"] = "alta" if cobertura >= 14 else "media" if cobertura >= 7 else "baixa"

    # Hosts: alocação atual e depois de aplicar todas as recomendações
    por_host = []
    for h in hosts.values():
        dele = [v for v in vms if v["host"] == h.nome and v["status"] == "ligada"]
        vcpu = sum(v["vcpu"] for v in dele)
        ram = sum(v["ram_gb"] for v in dele)
        vcpu_dep = sum((v["cpu"] or {}).get("recomendado", v["vcpu"]) for v in dele)
        ram_dep = sum((v["ram"] or {}).get("recomendado", v["ram_gb"]) for v in dele)
        razao = vcpu / h.cpu_cores if h.cpu_cores else None
        razao_dep = vcpu_dep / h.cpu_cores if h.cpu_cores else None
        ram_pct = ram / h.ram_total_gb * 100 if h.ram_total_gb else None
        ram_pct_dep = ram_dep / h.ram_total_gb * 100 if h.ram_total_gb else None
        por_host.append({
            "id": h.id, "nome": h.nome, "cluster": h.cluster, "conexao_id": h.connection_id,
            "site": conns[h.connection_id].site, "status": h.status, "incidentes": incidentes_host.get(h.id, 0), "cpu_cores": h.cpu_cores,
            "ram_total_gb": round(h.ram_total_gb or 0, 1), "vms_ligadas": len(dele),
            "vcpu_alocadas": vcpu, "vcpu_depois": vcpu_dep,
            "razao_vcpu": round(razao, 2) if razao else None, "razao_vcpu_depois": round(razao_dep, 2) if razao_dep else None,
            "ram_alocada_gb": round(ram, 1), "ram_depois_gb": round(ram_dep, 1),
            "ram_alocada_pct": round(ram_pct, 1) if ram_pct else None, "ram_depois_pct": round(ram_pct_dep, 1) if ram_pct_dep else None,
            "nivel_cpu": _nivel(razao, RAZAO_CPU), "nivel_ram": _nivel(ram_pct, RAM_ALOC),
        })

    # Impacto no host: aumento de RAM que leva o host a overcommit
    for h in por_host:
        if (h["ram_depois_pct"] or 0) > RAM_ALOC[0] and h["ram_depois_gb"] > h["ram_alocada_gb"]:
            for v in vms:
                if v["host"] == h["nome"] and v["ram"] and v["ram"]["acao"] == "aumentar":
                    v["avisos"].append(f"Aplicando todos os aumentos, o host {h['nome']} fica com {h['ram_depois_pct']:.0f}% "
                                       f"da RAM física alocada ({h['ram_depois_gb']:g} de {h['ram_total_gb']:g} GB).")

    def delta(chave, sinal):
        return sum((v[chave]["atual"] - v[chave]["recomendado"]) * sinal for v in vms
                   if v[chave] and (v[chave]["atual"] - v[chave]["recomendado"]) * sinal > 0)

    ordem = {"aumentar": 0, "reduzir": 1, "desligada": 2, "manter": 3, "coletando": 4}
    vms.sort(key=lambda v: (ordem[v["acao"]], -max((v["cpu"] or {}).get("p95", 0), (v["ram"] or {}).get("p95", 0))))
    return {
        "dias": dias, "site": site, "sites": sorted({c.site or "Sem site" for c in todas}),
        "resumo": {
            **{k: sum(v["acao"] == k for v in vms) for k in ordem},
            "com_sobra": sum(any((v[r] or {}).get("acao") == "reduzir" for r in ("cpu", "ram")) for v in vms),
            "vcpu_liberaveis": delta("cpu", 1), "ram_liberavel_gb": delta("ram", 1),
            "vcpu_necessarias": delta("cpu", -1), "ram_necessaria_gb": delta("ram", -1),
        },
        "hosts": sorted(por_host, key=lambda h: h["nome"]),
        "vms": vms,
        "metodo": {"cpu_alvo": CPU_ALVO, "ram_alvo": RAM_ALVO, "cpu_sub": CPU_SUB, "cpu_sobra": CPU_SOBRA,
                   "ram_sub": RAM_SUB, "ram_sobra": RAM_SOBRA, "razao_cpu": RAZAO_CPU, "ram_aloc": RAM_ALOC},
    }
