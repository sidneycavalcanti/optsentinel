"""Contexto do ambiente para a IA (consultas estruturadas no banco, sem embeddings), análise automática e chat."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import llm
from app.core.app_settings import gravar, ler
from app.core.models import Host, Incident, Metric, VirtualMachine, agora
from app.core.planejamento import completo
from app.core.rightsizing import analisar

SISTEMA = """Você é o assistente do Optsentinel, especialista sênior em infraestrutura de virtualização
(VMware vSphere, Proxmox VE, Hyper-V), capacidade, desempenho e operação.

Regras:
- Responda em português do Brasil, direto e organizado (títulos curtos e listas), sem enrolação.
- Baseie-se SOMENTE nos dados do ambiente abaixo. Cite VMs/hosts pelo nome e os números (média, P95, pico,
  incidentes). Se faltar dado para concluir, diga o que falta e como obter. Nunca invente VMs, números ou eventos.
- Recomende segundo boas práticas de mercado: dimensionamento pelo P95 com folga (CPU ~70%, RAM ~80%),
  vCPU:pCPU até 3:1 em produção, não ultrapassar os núcleos físicos por VM (NUMA/co-scheduling), RAM alocada até 100%
  da física, cuidado com ballooning/swap, agente convidado (qemu-guest-agent/VMware Tools) e agente de monitoramento,
  VMs desligadas ocupando recurso, snapshots antigos, backup e redundância (HA), atualização de versões e segurança.
- "Fonte agente" = medido dentro da VM pelo agente Zabbix (mais confiável para RAM); "fonte hypervisor" = medido
  pelo host (no Proxmox inclui cache de disco da VM e superestima a RAM).
- VMs desligadas não consomem CPU/RAM do host (só disco); nunca as aponte como causa de incidentes atuais.
- Diferencie correlação de causa: só afirme que um uso causou um incidente se os horários coincidirem nos dados;
  caso contrário, diga que é hipótese e como confirmar.
- Incidente do host (ex.: memória alta no nó) reflete a soma das VMs ligadas, não de uma VM específica.
- Você não executa mudanças: proponha os passos e o risco/impacto (reinício, janela de manutenção, efeito no host).
"""


def _pct(r: dict | None) -> str:
    return f"média {r['media']}%, P95 {r['p95']}%, pico {r['pico']}%" if r else "sem dados"


def contexto_ambiente(db: Session, dias: int = 30) -> str:
    cap = completo(db, analisar(db, dias))
    linhas = [f"# Ambiente (últimos {dias} dias, gerado em {agora():%d/%m/%Y %H:%M} UTC)", "", "## Hosts"]
    for h in cap["hosts"]:
        linhas.append(
            f"- {h['nome']}: {h['cpu_cores'] or '?'} núcleos físicos, {h['ram_total_gb']} GB RAM; {h['vms_ligadas']} VMs ligadas; "
            f"vCPU alocadas {h['vcpu_alocadas']} (razão {h['razao_vcpu']}:1, {h['nivel_cpu']}); RAM alocada "
            f"{h['ram_alocada_gb']} GB ({h['ram_alocada_pct']}%, {h['nivel_ram']}); depois das recomendações: "
            f"razão {h['razao_vcpu_depois']}:1, RAM {h['ram_depois_pct']}%")
    con = cap["consolidacao"]
    linhas += ["", "## Consolidação (N+1, cálculo determinístico)"] + [
        f"- {g['grupo']}: {g['hosts']} hosts; precisa de {g['necessarios_hoje']} hoje e {g['necessarios_depois']} depois das "
        f"recomendações; liberáveis: {', '.join(g['liberaveis']) or 'nenhum'}; economia/ano {con['custos']['moeda']} {g['economia_ano']}"
        for g in con["grupos"]]
    linhas += ["", "## Previsão de capacidade (tendência, até 90%)"] + [
        f"- {p['nome']}: " + ("; ".join(f"{k.upper()} {v['uso_atual']}/{v['capacidade']} {v['unidade']}, "
                                         f"+{v['crescimento_mes']}/mês, " + (f"limite em {v['meses_ate_limite']} meses" if v["meses_ate_limite"] is not None else "estável")
                                         for k, v in (("ram", p["ram"]), ("cpu", p["cpu"])) if v)
                              or f"só {p['dias_dados']} dias de dados (precisa de 14)")
        for p in cap["previsao"]]
    linhas += ["", "## VMs"]
    for v in cap["vms"]:
        linhas.append(
            f"- {v['nome']} (host {v['host']}, {v['hypervisor']}, {v['status']}): {v['vcpu']} vCPU, {v['ram_gb']} GB; "
            f"{v['cobertura_dias']} dias de dados; incidentes na VM {v['incidentes']}, no host {v['incidentes_host']}")
        if v["status"] == "ligada":
            linhas.append(f"  CPU [{v['fontes']['cpu']}]: {_pct(v['cpu'])}; RAM [{v['fontes']['ram']}]: {_pct(v['ram'])}")
        linhas.append(f"  Cálculo determinístico: {v['acao']}" + (f" (confiança {v['confianca']})" if v["confianca"] else "")
                      + "".join(f"\n  - {j}" for j in v["justificativa"] + v["avisos"]))
    incs = db.execute(
        select(Incident.aberto_em, Incident.resolvido_em, Incident.severidade, Incident.titulo, Incident.alvo,
               VirtualMachine.nome, Host.nome)
        .outerjoin(VirtualMachine, VirtualMachine.id == Incident.vm_id).outerjoin(Host, Host.id == Incident.host_id)
        .where(Incident.aberto_em > agora() - timedelta(days=7)).order_by(Incident.aberto_em.desc()).limit(25)).all()
    resumo = db.execute(
        select(Incident.titulo, Incident.severidade, func.count())
        .where(Incident.aberto_em > agora() - timedelta(days=dias)).group_by(Incident.titulo, Incident.severidade)
        .order_by(func.count().desc()).limit(15)).all()
    linhas += ["", f"## Incidentes mais frequentes ({dias} dias)"] + [f"- {n}x {t} ({s})" for t, s, n in resumo]
    linhas += ["", "## Incidentes recentes (7 dias, até 25)"] + [
        f"- {a:%d/%m %H:%M} [{s}] {t} — {vm or h or alvo}" + (" (resolvido)" if r else " (ABERTO)")
        for a, r, s, t, alvo, vm, h in incs]
    return "\n".join(linhas)


def contexto_vms(db: Session, texto: str) -> str:
    """Detalhe das VMs citadas na pergunta: série diária de 14 dias e incidentes de 30 dias."""
    texto = texto.lower()
    pg = db.bind.dialect.name == "postgresql"
    dia = func.date_trunc("day", Metric.timestamp) if pg else func.date(Metric.timestamp)
    partes = []
    for vm in db.scalars(select(VirtualMachine)):
        if vm.nome.lower() not in texto:
            continue
        rows = db.execute(
            select(dia, Metric.tipo, func.avg(Metric.valor), func.max(Metric.valor))
            .where(Metric.vm_id == vm.id, Metric.timestamp > agora() - timedelta(days=14),
                   Metric.tipo.in_(("cpu_pct", "ram_pct", "cpu_pct_agente", "ram_pct_agente", "disk_iops", "net_mbps")))
            .group_by(dia, Metric.tipo).order_by(dia)).all()
        serie: dict = {}
        for d, tipo, med, mx in rows:
            serie.setdefault(str(d)[:10], []).append(f"{tipo} {med:.0f}/{mx:.0f}")
        incs = db.execute(select(Incident.aberto_em, Incident.severidade, Incident.titulo, Incident.resolvido_em)
                          .where(Incident.vm_id == vm.id, Incident.aberto_em > agora() - timedelta(days=30))
                          .order_by(Incident.aberto_em.desc()).limit(30)).all()
        partes += [f"## Detalhe da VM {vm.nome} (SO {vm.so or '?'}, IP {vm.ip or '?'}, disco {vm.disco_gb or '?'} GB)",
                   "Por dia (média/máximo; % para cpu/ram, IOPS, Mbps):"]
        partes += [f"- {d}: " + ", ".join(v) for d, v in serie.items()] or ["- sem métricas"]
        partes += ["Incidentes (30 dias):"] + ([f"- {a:%d/%m %H:%M} [{s}] {t}" + (" (resolvido)" if r else " (ABERTO)")
                                              for a, s, t, r in incs] or ["- nenhum"])
    return "\n".join(partes)


def config(db: Session) -> dict | None:
    cfg = ler(db, "ia")
    return cfg if cfg and cfg.get("ativo", True) else None


def conversar(db: Session, mensagens: list[dict]) -> str:
    cfg = config(db)
    if not cfg:
        raise RuntimeError("IA não configurada (Configurações → Inteligência artificial)")
    pergunta = " ".join(m["content"] for m in mensagens if m["role"] == "user")
    system = SISTEMA + "\n\n" + contexto_ambiente(db) + "\n\n" + contexto_vms(db, pergunta)
    return llm.completar(cfg, system, mensagens[-20:])


PEDIDO_ANALISE = """Faça a análise geral do ambiente para a equipe de infraestrutura:
1. **Resumo da saúde** em 3-4 linhas.
2. **Sugestões de melhoria priorizadas** (alta/média/baixa): para cada uma, o problema com os números que o
   comprovam, a ação recomendada segundo boas práticas e o risco/impacto de aplicar.
3. **Correlações** entre picos de uso e incidentes, se houver.
4. **Lacunas de monitoramento** (o que falta medir para uma análise melhor).
Seja específico: nomes de VMs/hosts e números."""


def gerar_analise(db: Session) -> dict:
    cfg = config(db)
    if not cfg:
        raise RuntimeError("IA não configurada")
    try:
        texto = conversar(db, [{"role": "user", "content": PEDIDO_ANALISE}])
        res = {"texto": texto, "gerado_em": agora().isoformat(), "modelo": cfg["modelo"], "erro": None}
    except Exception as e:  # noqa: BLE001 — guarda o erro para a tela, mantendo a última análise boa
        res = {**(ler(db, "ia_analise") or {}), "erro": str(e)[:500], "erro_em": agora().isoformat()}
    gravar(db, "ia_analise", res)
    return res
