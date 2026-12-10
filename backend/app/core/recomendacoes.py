"""Recomendações acionáveis (Fase 3 / 3.5): gera a partir do dimensionamento determinístico, calcula o impacto
no host e executa no hypervisor só depois de uma aprovação registrada.

Status: pendente | bloqueada (sem capacidade no host) | aprovada (executando) | aplicada | aguardando_reinicio
        | falhou | rejeitada
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import Host, HypervisorConnection, Recommendation, VirtualMachine, agora
from app.core.rightsizing import RAM_ALOC, RAZAO_CPU, analisar

ABERTAS = ("pendente", "bloqueada")
CARENCIA = timedelta(days=7)  # depois de aplicar/rejeitar, não sugere de novo para a VM nesse prazo
CONFIANCA = {"alta": 0.9, "media": 0.7, "baixa": 0.5}


def impacto(db: Session, vm: VirtualMachine, vcpu_novo: int, ram_nova: float, tipo: str) -> dict:
    """Cálculo determinístico contra o inventário do host (sincronizado a cada coleta)."""
    # ponytail: usa o inventário do banco (atraso de uma coleta), não get_host_capacity ao vivo no hypervisor
    host = db.get(Host, vm.host_id)
    vizinhas = db.scalars(select(VirtualMachine).where(VirtualMachine.host_id == vm.host_id,
                                                       VirtualMachine.status == "ligada")).all()
    vcpu_aloc = sum(v.vcpu for v in vizinhas)
    ram_aloc = sum(v.ram_gb for v in vizinhas)
    d_cpu, d_ram = vcpu_novo - vm.vcpu, ram_nova - vm.ram_gb
    motivos, bloqueio = [], None

    if host.ram_total_gb:
        livre = host.ram_total_gb - ram_aloc
        ram_pct = (ram_aloc + d_ram) / host.ram_total_gb * 100
        if d_ram > 0 and d_ram > livre:
            bloqueio = f"host {host.nome} só tem {max(livre, 0):g} GB livres, faltam {d_ram - max(livre, 0):g} GB"
        motivos.append(f"RAM alocada no host {host.nome}: {ram_aloc / host.ram_total_gb * 100:.0f}% → {ram_pct:.0f}%")
    else:
        ram_pct = None
    if host.cpu_cores:
        razao = (vcpu_aloc + d_cpu) / host.cpu_cores
        if vcpu_novo > host.cpu_cores:
            bloqueio = f"{vcpu_novo} vCPU passa dos {host.cpu_cores} núcleos físicos do host {host.nome}"
        motivos.append(f"vCPU:pCPU {vcpu_aloc / host.cpu_cores:.1f}:1 → {razao:.1f}:1")
    else:
        razao = None

    # LXC do Proxmox muda CPU/RAM a quente; VM precisa de hot-add (aumento) e de reinício (redução)
    reboot = vm.status == "ligada" and not (tipo == "proxmox" and vm.external_id.startswith("lxc/"))
    if reboot:
        motivos.append("exige reinício da VM para valer (ou hot-add habilitado); o Optsentinel não reinicia sozinho")

    if bloqueio or (ram_pct or 0) > RAM_ALOC[1] or (razao or 0) > RAZAO_CPU[1]:
        risco = "alto"
    elif reboot or (ram_pct or 0) > RAM_ALOC[0] or (razao or 0) > RAZAO_CPU[0]:
        risco = "medio"
    else:
        risco = "baixo"
    return {"bloqueio": bloqueio, "requer_reboot": reboot, "nivel_risco": risco,
            "impacto_resumo": "; ".join(([f"BLOQUEADA: {bloqueio}"] if bloqueio else []) + motivos)}


def sincronizar(db: Session, dias: int = 30) -> int:
    """Cria/atualiza as recomendações abertas a partir do dimensionamento. Devolve quantas ficaram abertas."""
    cap = analisar(db, dias)
    abertas = {r.vm_id: r for r in db.scalars(select(Recommendation).where(Recommendation.status.in_(ABERTAS)))}
    recentes = set(db.scalars(select(Recommendation.vm_id).where(
        Recommendation.status.in_(("aprovada", "aplicada", "aguardando_reinicio", "rejeitada")),
        Recommendation.criado_em > agora() - CARENCIA)))
    tipos = dict(db.execute(select(HypervisorConnection.id, HypervisorConnection.tipo)).all())
    vistas = set()
    for item in cap["vms"]:
        if item["acao"] not in ("aumentar", "reduzir") or item["id"] in recentes:
            continue
        vm = db.get(VirtualMachine, item["id"])
        vcpu_novo = int((item["cpu"] or {}).get("recomendado", vm.vcpu))
        ram_nova = float((item["ram"] or {}).get("recomendado", vm.ram_gb))
        imp = impacto(db, vm, vcpu_novo, ram_nova, tipos[vm.connection_id])
        r = abertas.get(vm.id)
        if r is None:
            r = Recommendation(vm_id=vm.id, gerado_por_provider="regras")
            db.add(r)
        r.acao, r.confianca = item["acao"], CONFIANCA.get(item["confianca"], 0.5)
        r.justificativa = "\n".join(item["justificativa"] + item["avisos"])
        r.vcpu_antes, r.ram_antes_gb, r.vcpu_novo, r.ram_nova_gb = vm.vcpu, vm.ram_gb, vcpu_novo, ram_nova
        r.impacto_resumo, r.nivel_risco, r.requer_reboot = imp["impacto_resumo"], imp["nivel_risco"], imp["requer_reboot"]
        r.status = "bloqueada" if imp["bloqueio"] else "pendente"
        r.criado_em = agora()
        vistas.add(vm.id)
    for vm_id, r in abertas.items():  # deixou de valer (VM voltou ao normal, desligou...)
        if vm_id not in vistas:
            db.delete(r)
    db.commit()
    return len(vistas)


def rejeitar(db: Session, rec: Recommendation, por: str) -> Recommendation:
    if rec.status not in ABERTAS:
        raise ValueError(f"recomendação já está {rec.status}")
    rec.status, rec.aprovado_por, rec.aprovado_em = "rejeitada", por, agora()
    db.commit()
    return rec


def aprovar(db: Session, rec: Recommendation, por: str, connector=None) -> Recommendation:
    """Executor: registra a aprovação ANTES de tocar no hypervisor, depois aplica e audita o resultado."""
    from app.core.scheduler import build_connector  # evita import circular

    if rec.status != "pendente":
        raise ValueError("recomendação bloqueada por falta de capacidade no host" if rec.status == "bloqueada"
                         else f"recomendação já está {rec.status}")
    vm = db.get(VirtualMachine, rec.vm_id)
    if (vm.vcpu, vm.ram_gb) != (rec.vcpu_antes, rec.ram_antes_gb):
        raise ValueError("a VM mudou de tamanho desde a recomendação; gere as recomendações de novo")
    rec.status, rec.aprovado_por, rec.aprovado_em = "aprovada", por, agora()
    db.commit()

    conn = db.get(HypervisorConnection, vm.connection_id)
    connector = connector or build_connector(conn)
    try:
        pendente = connector.reconfigure(
            vm.external_id,
            rec.vcpu_novo if rec.vcpu_novo != rec.vcpu_antes else None,
            rec.ram_nova_gb if rec.ram_nova_gb != rec.ram_antes_gb else None)
        rec.status, rec.aplicado_em, rec.erro = ("aguardando_reinicio" if pendente else "aplicada"), agora(), None
        if not pendente:
            vm.vcpu, vm.ram_gb = rec.vcpu_novo, rec.ram_nova_gb
    except Exception as e:  # noqa: BLE001 — o erro do hypervisor vai para a tela e para a auditoria
        rec.status, rec.erro = "falhou", (str(e) or e.__class__.__name__)[:1000]
    finally:
        connector.close()
    db.commit()
    return rec
