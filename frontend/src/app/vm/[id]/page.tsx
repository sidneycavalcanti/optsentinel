"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Cpu, HardDrive, MemoryStick, Network, Server, Sparkles } from "lucide-react";
import { api, type Incidente, type PontoHistorico, type TipoMetrica, type VM } from "@/lib/api";
import { MetricChart } from "@/components/metric-chart";
import { Recomendacoes } from "@/components/recomendacoes";
import { SEVERIDADE, StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const PERIODOS = [
  { horas: 24, label: "24 h" },
  { horas: 24 * 7, label: "7 dias" },
  { horas: 24 * 30, label: "30 dias" },
];

const GRAFICOS: { tipo: TipoMetrica; titulo: string; unidade: string }[] = [
  { tipo: "cpu_pct", titulo: "CPU", unidade: "%" },
  { tipo: "ram_pct", titulo: "Memória", unidade: "%" },
  { tipo: "disk_iops", titulo: "Disco (IOPS)", unidade: "IOPS" },
  { tipo: "disk_mbs", titulo: "Disco (MB/s)", unidade: "MB/s" },
  { tipo: "net_mbps", titulo: "Rede", unidade: "Mbps" },
];

export default function VmPage() {
  const params = useParams<{ id: string }>();
  const [vm, setVm] = useState<VM | null>(null);
  const [serie, setSerie] = useState<PontoHistorico[]>([]);
  const [incidentes, setIncidentes] = useState<Incidente[]>([]);
  const [horas, setHoras] = useState(24);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    try {
      const [v, s, i] = await Promise.all([
        api<VM>(`/vms/${params.id}`),
        api<PontoHistorico[]>(`/vms/${params.id}/metrics?horas=${horas}`),
        api<Incidente[]>(`/incidents?vm_id=${params.id}&horas=${horas}`),
      ]);
      setVm(v);
      setSerie(s);
      setIncidentes(i);
      setErro(null);
    } catch (e) {
      setErro((e as Error).message);
    }
  }, [params.id, horas]);

  useEffect(() => {
    carregar();
    const t = setInterval(carregar, 60_000);
    return () => clearInterval(t);
  }, [carregar]);

  if (erro && !vm) return <p className="text-status-critico">{erro}</p>;
  if (!vm) return <p className="text-muted-foreground">Carregando…</p>;

  // só mostra as métricas que esse hypervisor fornece
  const graficos = GRAFICOS.filter((g) => g.tipo === "cpu_pct" || g.tipo === "ram_pct" || serie.some((p) => p[g.tipo] != null));

  return (
    <div className="space-y-6">
      <Link href="/dashboard" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" /> Dashboard
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-semibold">{vm.nome}</h1>
            <StatusBadge saude={vm.saude} />
            <Link
              href={`/chat?q=${encodeURIComponent(`Analise a VM ${vm.nome} em detalhe: uso, incidentes, dimensionamento e boas práticas.`)}`}
              className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1 text-xs hover:bg-muted"
            >
              <Sparkles className="h-3.5 w-3.5 text-primary" /> Analisar com IA
            </Link>
          </div>
          <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
            <span className="flex items-center gap-1"><Server className="h-4 w-4" /> {vm.host}{vm.cluster && ` · ${vm.cluster}`}</span>
            <span className="flex items-center gap-1"><Cpu className="h-4 w-4" /> {vm.vcpu} vCPU</span>
            <span className="flex items-center gap-1"><MemoryStick className="h-4 w-4" /> {vm.ram_gb} GB</span>
            {vm.disco_gb != null && <span className="flex items-center gap-1"><HardDrive className="h-4 w-4" /> {vm.disco_gb} GB</span>}
            {vm.ip && <span className="flex items-center gap-1"><Network className="h-4 w-4" /> {vm.ip}</span>}
            <span className="capitalize">{vm.hypervisor} · {vm.status}</span>
            {vm.so && <span>{vm.so}</span>}
          </p>
        </div>
        <div className="flex gap-1 rounded-md border border-border p-1">
          {PERIODOS.map((p) => (
            <Button key={p.horas} size="sm" variant={horas === p.horas ? "default" : "ghost"} onClick={() => setHoras(p.horas)}>
              {p.label}
            </Button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-primary" /> média</span>
        <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-muted-foreground/40" /> pico</span>
        {(["critico", "atencao", "info"] as const).map((s) => (
          <span key={s} className="flex items-center gap-1.5">
            <span className={cn("h-3 w-0 border-l-2 border-dashed", SEVERIDADE[s].borderL)} /> incidente {SEVERIDADE[s].label.toLowerCase()}
          </span>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {graficos.map((g) => (
          <MetricChart key={g.tipo} {...g} dados={serie} incidentes={incidentes} horas={horas} />
        ))}
      </div>

      <Recomendacoes vmId={vm.id} />

      <Card>
        <CardHeader>
          <CardTitle>Incidentes no período ({incidentes.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {incidentes.length === 0 ? (
            <p className="text-sm text-muted-foreground">Nenhum incidente associado a esta VM no período.</p>
          ) : (
            <ol className="relative space-y-4 border-l border-border pl-5">
              {incidentes.map((i) => {
                const s = SEVERIDADE[i.severidade];
                return (
                  <li key={i.id} className="relative">
                    <span className={cn("absolute -left-[27px] top-1 h-3 w-3 rounded-full ring-4 ring-card", s.bg)} />
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className={cn("inline-flex items-center gap-1 text-xs font-medium", s.text)}>
                        <s.icon className="h-3.5 w-3.5" /> {s.label}
                      </span>
                      <span className="font-medium">{i.titulo}</span>
                      <span className="text-xs text-muted-foreground">
                        {new Date(i.aberto_em).toLocaleString("pt-BR")} · {i.origem}
                      </span>
                      <span className={cn("text-xs", i.resolvido_em ? "text-muted-foreground" : "text-status-critico")}>
                        {i.resolvido_em ? `resolvido ${new Date(i.resolvido_em).toLocaleString("pt-BR")}` : "aberto"}
                      </span>
                    </div>
                    {i.descricao && <p className="mt-1 text-sm text-muted-foreground">{i.descricao}</p>}
                  </li>
                );
              })}
            </ol>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
