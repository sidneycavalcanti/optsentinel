"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Card as TremorCard, Metric, Text } from "@tremor/react";
import { Cpu, MemoryStick, RefreshCw, Search, Server } from "lucide-react";
import { api, type Saude, type VM } from "@/lib/api";
import { STATUS, StatusBadge, UsageBar } from "@/components/status";
import { AnaliseIA } from "@/components/analise-ia";
import { Recomendacoes } from "@/components/recomendacoes";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

const REFRESH_MS = 30_000;
const ORDEM: Record<Saude, number> = { critico: 0, atencao: 1, ok: 2, sem_dados: 3 };
const pico = (vm: VM) => Math.max(vm.metricas.cpu_pct ?? 0, vm.metricas.ram_pct ?? 0);

export default function DashboardPage() {
  const [todas, setTodas] = useState<VM[] | null>(null);
  const [site, setSite] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [atualizado, setAtualizado] = useState<Date | null>(null);
  const [busca, setBusca] = useState("");

  const carregar = useCallback(async () => {
    try {
      setTodas(await api<VM[]>("/vms"));
      setAtualizado(new Date());
      setErro(null);
    } catch (e) {
      setErro((e as Error).message);
    }
  }, []);

  useEffect(() => {
    carregar();
    const t = setInterval(carregar, REFRESH_MS);
    return () => clearInterval(t);
  }, [carregar]);

  const sites = useMemo(() => Array.from(new Set((todas ?? []).map((v) => v.site ?? "Sem site"))).sort(), [todas]);
  const vms = useMemo(() => (todas && site ? todas.filter((v) => (v.site ?? "Sem site") === site) : todas), [todas, site]);

  const contagem = useMemo(() => {
    const c: Record<Saude, number> = { critico: 0, atencao: 0, ok: 0, sem_dados: 0 };
    vms?.forEach((v) => c[v.saude]++);
    return c;
  }, [vms]);

  const problemas = useMemo(
    () => (vms ?? []).filter((v) => v.saude === "critico" || v.saude === "atencao").sort((a, b) => pico(b) - pico(a)),
    [vms],
  );

  const inventario = useMemo(() => {
    const q = busca.toLowerCase();
    return (vms ?? [])
      .filter((v) => !q || [v.nome, v.host, v.cluster, v.site, v.so].some((s) => s?.toLowerCase().includes(q)))
      .sort((a, b) => ORDEM[a.saude] - ORDEM[b.saude] || a.nome.localeCompare(b.nome));
  }, [vms, busca]);

  const hosts = new Set(vms?.map((v) => `${v.conexao}/${v.host}`)).size;

  if (vms && vms.length === 0) {
    return (
      <Card className="mx-auto mt-16 max-w-lg text-center">
        <CardHeader>
          <CardTitle>Nenhuma VM ainda</CardTitle>
          <CardDescription>Cadastre um vCenter, Proxmox ou Hyper-V para começar a coletar inventário e métricas.</CardDescription>
        </CardHeader>
        <CardContent>
          <Link href="/connections">
            <Button>Cadastrar conexão</Button>
          </Link>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Visão geral</h1>
          <p className="text-sm text-muted-foreground">
            {vms ? `${vms.length} VMs em ${hosts} hosts` : "Carregando…"}
            {atualizado && ` · atualizado às ${atualizado.toLocaleTimeString("pt-BR")}`}
          </p>
        </div>
        <div className="flex gap-2">
          {sites.length > 1 && (
            <select value={site} onChange={(e) => setSite(e.target.value)} aria-label="Site"
              className="h-8 rounded-md border border-border bg-background px-2 text-sm">
              <option value="">Todos os sites</option>
              {sites.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
          <Button variant="outline" size="sm" onClick={carregar}>
            <RefreshCw className="h-4 w-4" /> Atualizar
          </Button>
        </div>
      </div>

      {erro && (
        <p className="rounded-md border border-status-critico/40 bg-status-critico/10 px-4 py-2 text-sm text-status-critico">
          Falha ao consultar a API: {erro}
        </p>
      )}

      {/* 1. O que precisa de atenção agora */}
      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {(["critico", "atencao", "ok", "sem_dados"] as const).map((s) => {
          const st = STATUS[s];
          return (
            <TremorCard key={s} className="relative overflow-hidden p-5">
              <div className={cn("absolute inset-x-0 top-0 h-1", st.bg)} aria-hidden />
              <Text className="flex items-center gap-1.5">
                <st.icon className={cn("h-4 w-4", st.text)} aria-hidden /> VMs — {st.label}
              </Text>
              <Metric className="mt-1">{vms ? contagem[s] : "—"}</Metric>
            </TremorCard>
          );
        })}
      </section>

      {/* 2. Ajustes que esperam decisão, depois a análise da IA */}
      <Recomendacoes />
      <AnaliseIA />

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Precisa de atenção</h2>
        {vms && problemas.length === 0 ? (
          <Card className="p-5 text-sm text-muted-foreground">
            <StatusBadge saude="ok" className="mr-2" /> Nenhuma VM acima de 75% de CPU/RAM nem com incidente aberto.
          </Card>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {problemas.map((vm) => (
              <Link key={vm.id} href={`/vm/${vm.id}`} className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
              <Card className={cn("h-full border-l-4 transition-colors hover:bg-muted/40", STATUS[vm.saude].borderL)}>
                <CardHeader>
                  <div className="flex items-start justify-between gap-2">
                    <CardTitle className="truncate">{vm.nome}</CardTitle>
                    <StatusBadge saude={vm.saude} />
                  </div>
                  <CardDescription className="flex items-center gap-1 truncate">
                    <Server className="h-3.5 w-3.5" /> {vm.host}
                    {vm.site && ` · ${vm.site}`}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-3">
                  <UsageBar label="CPU" value={vm.metricas.cpu_pct} />
                  <UsageBar label="RAM" value={vm.metricas.ram_pct} />
                  <p className="text-xs text-muted-foreground">
                    {vm.vcpu} vCPU · {vm.ram_gb} GB RAM
                    {vm.incidentes_abertos > 0 && (
                      <span className="ml-2 font-medium text-status-critico">
                        · {vm.incidentes_abertos} incidente{vm.incidentes_abertos > 1 && "s"} aberto{vm.incidentes_abertos > 1 && "s"}
                      </span>
                    )}
                  </p>
                </CardContent>
              </Card>
              </Link>
            ))}
          </div>
        )}
      </section>

      {/* 2. Resto do inventário */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Inventário</h2>
          <div className="relative w-full sm:w-72">
            <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
            <Input
              placeholder="Buscar VM, host, site, SO…"
              className="pl-8"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
            />
          </div>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
          {inventario.map((vm) => (
            <Link key={vm.id} href={`/vm/${vm.id}`} className="rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            <Card className="flex h-full flex-col gap-3 p-4 transition-colors hover:bg-muted/40">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-medium" title={vm.nome}>
                    {vm.nome}
                  </p>
                  <p className="truncate text-xs text-muted-foreground" title={vm.so ?? ""}>
                    {vm.host}
                    {vm.cluster && ` · ${vm.cluster}`}
                  </p>
                </div>
                <StatusBadge saude={vm.saude} />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <UsageBar label="CPU" value={vm.metricas.cpu_pct} />
                <UsageBar label="RAM" value={vm.metricas.ram_pct} />
              </div>
              <div className="flex gap-4 text-xs text-muted-foreground">
                <span className="flex items-center gap-1">
                  <Cpu className="h-3.5 w-3.5" /> {vm.vcpu} vCPU
                </span>
                <span className="flex items-center gap-1">
                  <MemoryStick className="h-3.5 w-3.5" /> {vm.ram_gb} GB
                </span>
                {vm.incidentes_abertos > 0 && (
                  <span className="font-medium text-status-critico">{vm.incidentes_abertos} incid.</span>
                )}
                {vm.status !== "ligada" && <span className="ml-auto capitalize">{vm.status}</span>}
              </div>
            </Card>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
