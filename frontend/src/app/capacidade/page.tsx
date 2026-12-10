"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Card as TremorCard, Metric, Text } from "@tremor/react";
import { ArrowDown, ArrowRight, ArrowUp, Equal, Hourglass, Info, Power, TriangleAlert } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type Saude } from "@/lib/api";
import { cor } from "@/lib/cores";
import { cn } from "@/lib/utils";
import { STATUS, StatusBadge } from "@/components/status";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

type Recurso = { media: number; p95: number; pico: number; atual: number; recomendado: number; acao: Acao };
type Fonte = "agente" | "hypervisor";
type Acao = "aumentar" | "reduzir" | "manter" | "desligada" | "coletando";
type VMCap = {
  id: number; nome: string; host: string | null; status: string; hypervisor: string | null;
  vcpu: number; ram_gb: number; cobertura_dias: number; incidentes: number; incidentes_host: number;
  fontes: { cpu: Fonte; ram: Fonte };
  cpu: Recurso | null; ram: Recurso | null; acao: Acao; confianca: "alta" | "media" | "baixa" | null;
  justificativa: string[]; avisos: string[];
};
type HostCap = {
  id: number; nome: string; cluster: string | null; cpu_cores: number | null; ram_total_gb: number; vms_ligadas: number;
  vcpu_alocadas: number; vcpu_depois: number; razao_vcpu: number | null; razao_vcpu_depois: number | null;
  ram_alocada_gb: number; ram_depois_gb: number; ram_alocada_pct: number | null; ram_depois_pct: number | null;
  nivel_cpu: Saude; nivel_ram: Saude;
};
type Capacidade = {
  dias: number;
  resumo: Record<Acao, number> & { com_sobra: number; vcpu_liberaveis: number; ram_liberavel_gb: number; vcpu_necessarias: number; ram_necessaria_gb: number };
  hosts: HostCap[];
  vms: VMCap[];
  metodo: { cpu_alvo: number; ram_alvo: number; cpu_sub: number; cpu_sobra: number; ram_sub: number; ram_sobra: number; razao_cpu: [number, number]; ram_aloc: [number, number] };
};

// Ação sugerida: ícone + rótulo sempre (nunca só cor). Aumentar = risco (atenção); o resto é neutro.
const ACAO: Record<Acao, { label: string; icon: typeof ArrowUp; cls: string }> = {
  aumentar: { label: "Aumentar", icon: ArrowUp, cls: "text-status-atencao" },
  reduzir: { label: "Reduzir", icon: ArrowDown, cls: "text-primary" },
  manter: { label: "Adequada", icon: Equal, cls: "text-status-ok" },
  desligada: { label: "Desligada", icon: Power, cls: "text-muted-foreground" },
  coletando: { label: "Coletando dados", icon: Hourglass, cls: "text-muted-foreground" },
};

const fmt = (n: number, unid: string) => `${Number(n.toFixed(1))} ${unid}`;

export default function CapacidadePage() {
  const [dias, setDias] = useState(30);
  const [dados, setDados] = useState<Capacidade | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    api<Capacidade>(`/capacity?dias=${dias}`).then(setDados).catch((e) => setErro(e.message));
  }, [dias]);

  const r = dados?.resumo;
  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Capacidade e dimensionamento</h1>
          <p className="text-sm text-muted-foreground">
            Alocado × usado de verdade, e o tamanho recomendado por VM pelas regras usuais de mercado.
          </p>
        </div>
        <div className="flex rounded-md border border-border p-0.5 text-sm" role="group" aria-label="Janela de análise">
          {[7, 30, 90].map((d) => (
            <button key={d} onClick={() => setDias(d)} className={cn("rounded px-3 py-1", d === dias ? "bg-muted text-foreground" : "text-muted-foreground hover:text-foreground")}>
              {d} dias
            </button>
          ))}
        </div>
      </div>
      {erro && <p className="text-sm text-status-critico">{erro}</p>}

      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi titulo="Precisam de mais recurso" valor={r?.aumentar} saude={r?.aumentar ? "atencao" : "ok"} icon={ArrowUp} />
        <Kpi titulo="Com recurso sobrando" valor={r?.com_sobra} saude="sem_dados" icon={ArrowDown} />
        <Kpi titulo="vCPU liberáveis" valor={r?.vcpu_liberaveis} extra={r?.vcpu_necessarias ? `faltam ${r.vcpu_necessarias} em outras VMs` : undefined} saude="sem_dados" icon={ArrowDown} />
        <Kpi titulo="RAM liberável" valor={r ? `${r.ram_liberavel_gb} GB` : undefined} extra={r?.ram_necessaria_gb ? `faltam ${r.ram_necessaria_gb} GB em outras VMs` : undefined} saude="sem_dados" icon={ArrowDown} />
      </section>

      {dados && <Fontes vms={dados.vms} />}

      {dados && dados.hosts.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-lg font-semibold">Hosts: alocação atual → depois das recomendações</h2>
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {dados.hosts.map((h) => <HostCard key={h.id} h={h} m={dados.metodo} />)}
          </div>
        </section>
      )}

      {dados && <Comparativos vms={dados.vms.filter((v) => v.cpu || v.ram)} />}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Recomendações por VM</h2>
        {dados?.vms.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma VM coletada ainda.</p>}
        <div className="grid gap-4 xl:grid-cols-2">
          {dados?.vms.map((v) => <VMCard key={v.id} v={v} />)}
        </div>
      </section>

      {dados && <Metodo m={dados.metodo} dias={dados.dias} />}
    </div>
  );
}

function Kpi({ titulo, valor, extra, saude, icon: Icon }: { titulo: string; valor?: number | string; extra?: string; saude: Saude; icon: typeof ArrowUp }) {
  const st = STATUS[saude];
  return (
    <TremorCard className="relative overflow-hidden p-5">
      <div className={cn("absolute inset-x-0 top-0 h-1", st.bg)} aria-hidden />
      <Text className="flex items-center gap-1.5"><Icon className="h-4 w-4" aria-hidden /> {titulo}</Text>
      <Metric className="mt-1">{valor ?? "—"}</Metric>
      {extra && <p className="mt-1 text-xs text-muted-foreground">{extra}</p>}
    </TremorCard>
  );
}

function Barra({ pct, saude }: { pct: number | null; saude: Saude }) {
  return (
    <div className="h-1.5 rounded-full bg-muted">
      <div className={cn("h-full rounded-full", STATUS[saude].bg)} style={{ width: `${Math.min(pct ?? 0, 100)}%` }} />
    </div>
  );
}

function nivel(v: number | null, faixas: [number, number]): Saude {
  return v == null ? "sem_dados" : v <= faixas[0] ? "ok" : v <= faixas[1] ? "atencao" : "critico";
}

function HostCard({ h, m }: { h: HostCap; m: Capacidade["metodo"] }) {
  const ramDep = nivel(h.ram_depois_pct, m.ram_aloc);
  const cpuDep = nivel(h.razao_vcpu_depois, m.razao_cpu);
  return (
    <Card className="p-5">
      <div className="mb-4 flex items-baseline justify-between gap-2">
        <p className="font-medium">{h.nome}</p>
        <p className="text-xs text-muted-foreground">
          {h.cpu_cores ?? "?"} núcleos · {h.ram_total_gb} GB · {h.vms_ligadas} VMs ligadas
        </p>
      </div>
      <div className="space-y-4 text-sm">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-muted-foreground">vCPU : núcleo físico</span>
            <span className="flex items-center gap-2 font-medium">
              {h.razao_vcpu ?? "—"}:1 <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" aria-label="depois" /> {h.razao_vcpu_depois ?? "—"}:1
            </span>
          </div>
          <div className="flex justify-between text-xs">
            <span className="text-muted-foreground">{h.vcpu_alocadas} → {h.vcpu_depois} vCPU · ideal até {m.razao_cpu[0]}:1</span>
            <StatusBadge saude={cpuDep} />
          </div>
        </div>
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-muted-foreground">RAM alocada</span>
            <span className="flex items-center gap-2 font-medium">
              {h.ram_alocada_pct ?? "—"}% <ArrowRight className="h-3.5 w-3.5 text-muted-foreground" aria-label="depois" /> {h.ram_depois_pct ?? "—"}%
            </span>
          </div>
          <Barra pct={h.ram_alocada_pct} saude={h.nivel_ram} />
          <Barra pct={h.ram_depois_pct} saude={ramDep} />
          <div className="flex justify-between text-xs">
            <span className="text-muted-foreground">{h.ram_alocada_gb} → {h.ram_depois_gb} GB · ideal até {m.ram_aloc[0]}%</span>
            <StatusBadge saude={ramDep} />
          </div>
        </div>
      </div>
    </Card>
  );
}

/** Alocado × efetivamente usado (P95), em unidades — onde está a sobra e onde falta. */
function Comparativos({ vms }: { vms: VMCap[] }) {
  if (vms.length === 0) return null;
  const cpu = vms.filter((v) => v.cpu).map((v) => ({ nome: v.nome, Alocado: v.cpu!.atual, "Usado (P95)": +(v.cpu!.atual * v.cpu!.p95 / 100).toFixed(2), Recomendado: v.cpu!.recomendado }));
  const ram = vms.filter((v) => v.ram).map((v) => ({ nome: v.nome, Alocado: v.ram!.atual, "Usado (P95)": +(v.ram!.atual * v.ram!.p95 / 100).toFixed(2), Recomendado: v.ram!.recomendado }));
  return (
    <section className="grid gap-4 xl:grid-cols-2">
      <Grafico titulo="vCPU: alocado × usado × recomendado" unidade="vCPU" dados={cpu} />
      <Grafico titulo="RAM (GB): alocado × usado × recomendado" unidade="GB" dados={ram} />
    </section>
  );
}

function Grafico({ titulo, unidade, dados }: { titulo: string; unidade: string; dados: Record<string, string | number>[] }) {
  const eixo = cor("muted-foreground");
  const series = [
    { k: "Alocado", c: cor("muted-foreground") },
    { k: "Usado (P95)", c: cor("primary") },
    { k: "Recomendado", c: cor("foreground") },
  ];
  return (
    <Card>
      <CardHeader className="pb-1">
        <CardTitle className="text-sm font-medium text-muted-foreground">{titulo}</CardTitle>
      </CardHeader>
      <CardContent style={{ height: Math.max(220, dados.length * 56 + 70) }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={dados} layout="vertical" margin={{ left: 8, right: 16 }} barGap={2}>
            <CartesianGrid horizontal={false} stroke={cor("border")} />
            <XAxis type="number" tick={{ fill: eixo, fontSize: 12 }} stroke={eixo} />
            <YAxis type="category" dataKey="nome" width={110} tick={{ fill: eixo, fontSize: 12 }} stroke={eixo} />
            <Tooltip
              cursor={{ fill: cor("muted"), opacity: 0.4 }}
              contentStyle={{ background: cor("card"), border: `1px solid ${cor("border")}`, borderRadius: 6, fontSize: 12 }}
              formatter={(v: number) => `${v} ${unidade}`}
            />
            <Legend wrapperStyle={{ fontSize: 12 }} formatter={(v: string) => <span style={{ color: eixo }}>{v}</span>} />
            {series.map((s) => <Bar key={s.k} dataKey={s.k} fill={s.c} radius={[0, 4, 4, 0]} barSize={10} />)}
          </BarChart>
        </ResponsiveContainer>
      </CardContent>
    </Card>
  );
}

const HV: Record<string, string> = { proxmox: "Proxmox", vmware: "vCenter", hyperv: "Hyper-V" };

/** De onde vieram os números: agente Zabbix (dentro da VM) e/ou hypervisor, e quantos incidentes do Zabbix entraram. */
function Fontes({ vms }: { vms: VMCap[] }) {
  const ligadas = vms.filter((v) => v.status === "ligada");
  const agente = ligadas.filter((v) => v.fontes.cpu === "agente" || v.fontes.ram === "agente");
  const incVm = vms.reduce((n, v) => n + v.incidentes, 0);
  const porHost = new Map(vms.map((v) => [v.host, v.incidentes_host]));
  const incHost = Array.from(porHost.values()).reduce((n, x) => n + x, 0);
  const hvs = Array.from(new Set(vms.map((v) => HV[v.hypervisor ?? ""] ?? v.hypervisor))).join(", ");
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base">Fontes de dados desta análise</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 text-sm sm:grid-cols-3">
        <div>
          <p className="font-medium">Hypervisor ({hvs || "—"})</p>
          <p className="text-muted-foreground">Inventário, tamanho alocado e uso de {ligadas.length - agente.length} VM(s) ligada(s).</p>
        </div>
        <div>
          <p className="font-medium">Agente Zabbix (dentro da VM)</p>
          <p className="text-muted-foreground">
            {agente.length
              ? `CPU/RAM reais de ${agente.map((v) => v.nome).join(", ")}: substituem a medição do hypervisor.`
              : "Nenhuma VM com agente casada. Configure o Zabbix e os nomes em Configurações."}
          </p>
        </div>
        <div>
          <p className="font-medium">Incidentes do Zabbix</p>
          <p className="text-muted-foreground">{incVm} nas VMs e {incHost} nos hosts no período; entram na justificativa e na saúde.</p>
        </div>
      </CardContent>
    </Card>
  );
}

function Linha({ nome, r, unid, fonte, hv }: { nome: string; r: Recurso | null; unid: string; fonte: Fonte; hv: string | null }) {
  if (!r) return null;
  const a = ACAO[r.acao];
  return (
    <div className="grid grid-cols-[48px_1fr_auto] items-center gap-3 text-sm">
      <span className="text-muted-foreground">{nome}</span>
      <div className="space-y-1">
        <Barra pct={r.p95} saude={r.p95 >= 90 ? "critico" : r.p95 >= 75 ? "atencao" : "ok"} />
        <p className="text-xs text-muted-foreground">
          média {r.media}% · P95 {r.p95}% · pico {r.pico}% ·{" "}
          <span className={fonte === "agente" ? "text-primary" : undefined}>{fonte === "agente" ? "agente Zabbix" : HV[hv ?? ""] ?? "hypervisor"}</span>
        </p>
      </div>
      <span className={cn("flex items-center gap-1.5 font-medium", a.cls)}>
        {fmt(r.atual, unid)}
        {r.recomendado !== r.atual && <><ArrowRight className="h-3.5 w-3.5" aria-label="para" /> {fmt(r.recomendado, unid)}</>}
      </span>
    </div>
  );
}

function VMCard({ v }: { v: VMCap }) {
  const a = ACAO[v.acao];
  return (
    <Card className="space-y-4 p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <Link href={`/vm/${v.id}`} className="font-medium hover:underline">{v.nome}</Link>
          <p className="text-xs text-muted-foreground">
            {v.host ?? "—"} · {v.vcpu} vCPU · {v.ram_gb} GB · {v.cobertura_dias} dias de dados
            {v.incidentes > 0 && ` · ${v.incidentes} incidente(s) na VM`}
            {v.incidentes_host > 0 && ` · ${v.incidentes_host} no host`}
          </p>
        </div>
        <div className="text-right">
          <span className={cn("inline-flex items-center gap-1.5 text-sm font-medium", a.cls)}>
            <a.icon className="h-4 w-4" aria-hidden /> {a.label}
          </span>
          {v.confianca && <p className="text-xs text-muted-foreground">confiança {v.confianca}</p>}
        </div>
      </div>
      <Linha nome="CPU" r={v.cpu} unid="vCPU" fonte={v.fontes.cpu} hv={v.hypervisor} />
      <Linha nome="RAM" r={v.ram} unid="GB" fonte={v.fontes.ram} hv={v.hypervisor} />
      <ul className="space-y-1 text-sm text-muted-foreground">
        {v.justificativa.map((j) => <li key={j}>{j}</li>)}
      </ul>
      {v.avisos.map((w) => (
        <p key={w} className="flex gap-2 text-xs text-status-atencao">
          <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /> {w}
        </p>
      ))}
    </Card>
  );
}

function Metodo({ m, dias }: { m: Capacidade["metodo"]; dias: number }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base"><Info className="h-4 w-4" aria-hidden /> Como o cálculo é feito</CardTitle>
        <CardDescription>Regras determinísticas, as mesmas usadas por VMware Aria Operations, AWS Compute Optimizer e Turbonomic. Nada é aplicado sozinho.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="list-disc space-y-1.5 pl-5 text-sm text-muted-foreground">
          <li>Demanda = <b>percentil 95</b> do uso nos últimos {dias} dias (médias de 15 min): ignora picos isolados, não esconde carga sustentada.</li>
          <li>Novo tamanho deixa folga: CPU a ~{m.cpu_alvo}% e RAM a ~{m.ram_alvo}% no P95. Arredonda para cima em 1 vCPU / 1 GB.</li>
          <li>Falta recurso: CPU P95 &gt; {m.cpu_sub}% ou RAM P95 &gt; {m.ram_sub}%. Sobra: CPU P95 &lt; {m.cpu_sobra}% ou RAM P95 &lt; {m.ram_sobra}%.</li>
          <li>Mudança gradual: no máximo metade a menos ou o dobro a mais por vez; mínimo 1 vCPU e 1 GB; nunca mais vCPU que os núcleos físicos do host.</li>
          <li>Host: vCPU por núcleo físico até {m.razao_cpu[0]}:1 saudável, até {m.razao_cpu[1]}:1 atenção. RAM alocada até {m.ram_aloc[0]}% da física saudável, até {m.ram_aloc[1]}% atenção (overcommit).</li>
          <li>Confiança: alta com 14+ dias de dados, média com 7+, baixa abaixo disso.</li>
        </ul>
      </CardContent>
    </Card>
  );
}
