"use client";
import { useEffect, useState } from "react";
import { Printer } from "lucide-react";
import { api, type Capacidade, type Recomendacao } from "@/lib/api";
import { Consolidacao, PrevisaoHosts } from "@/components/planejamento";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const STATUS_REC: Record<string, string> = {
  pendente: "pendente", bloqueada: "bloqueada (sem capacidade)", aprovada: "executando", aplicada: "aplicada",
  aguardando_reinicio: "aplica no reinício", falhou: "falhou", rejeitada: "rejeitada",
};

/** Relatório mensal para a gestão: imprime ou salva em PDF pelo navegador (Ctrl+P). */
export default function RelatorioPage() {
  const [dias, setDias] = useState(30);
  const [site, setSite] = useState("");
  const [cap, setCap] = useState<Capacidade | null>(null);
  const [recs, setRecs] = useState<Recomendacao[]>([]);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    api<Capacidade>(`/capacity?dias=${dias}${site ? `&site=${encodeURIComponent(site)}` : ""}`).then(setCap).catch((e) => setErro(e.message));
    api<Recomendacao[]>("/recommendations").then(setRecs).catch(() => {});
  }, [dias, site]);

  if (!cap) return <p className="text-sm text-muted-foreground">{erro ?? "Carregando…"}</p>;

  const desde = Date.now() - dias * 86400_000;
  const nomes = new Set(cap.vms.map((v) => v.nome));
  const recsPeriodo = recs.filter((r) => nomes.has(r.vm) && Date.parse(r.aprovado_em ?? r.criado_em) >= desde);
  const r = cap.resumo;
  const top = [
    ...cap.vms.map((v) => ({ nome: v.nome, tipo: "VM", n: v.incidentes })),
    ...cap.hosts.map((h) => ({ nome: h.nome, tipo: "host", n: h.incidentes })),
  ].filter((x) => x.n > 0).sort((a, b) => b.n - a.n).slice(0, 5);

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-end gap-2 print:hidden">
        {cap.sites.length > 1 && (
          <select value={site} onChange={(e) => setSite(e.target.value)} aria-label="Site" className="h-8 rounded-md border border-border bg-background px-2 text-sm">
            <option value="">Todos os sites</option>
            {cap.sites.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        )}
        <select value={dias} onChange={(e) => setDias(+e.target.value)} aria-label="Período" className="h-8 rounded-md border border-border bg-background px-2 text-sm">
          {[7, 30, 90, 365].map((d) => <option key={d} value={d}>{d === 365 ? "Último ano" : `Últimos ${d} dias`}</option>)}
        </select>
        <Button size="sm" onClick={() => window.print()}><Printer className="h-4 w-4" /> Imprimir / salvar PDF</Button>
      </div>

      <header>
        <h1 className="text-2xl font-semibold">Relatório de capacidade e risco</h1>
        <p className="text-sm text-muted-foreground">
          {site || "Todos os sites"} · últimos {dias} dias · gerado em {new Date().toLocaleString("pt-BR")} pelo Optsentinel
        </p>
      </header>

      <Card>
        <CardHeader><CardTitle>Resumo</CardTitle></CardHeader>
        <CardContent className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-4">
          <Num v={cap.vms.length} t="VMs analisadas" />
          <Num v={r.aumentar} t="precisam de mais recurso" />
          <Num v={r.com_sobra} t="com recurso sobrando" />
          <Num v={cap.hosts.reduce((n, h) => n + h.incidentes, 0) + cap.vms.reduce((n, v) => n + v.incidentes, 0)} t="incidentes no período" />
        </CardContent>
      </Card>

      <Consolidacao c={cap.consolidacao} />
      <PrevisaoHosts p={cap.previsao} />

      <Card>
        <CardHeader><CardTitle>Equipamentos com mais incidentes</CardTitle></CardHeader>
        <CardContent>
          {top.length === 0 ? <p className="text-sm text-muted-foreground">Nenhum incidente no período.</p> : (
            <ol className="list-decimal space-y-1 pl-5 text-sm">
              {top.map((x) => <li key={x.tipo + x.nome}><b>{x.nome}</b> ({x.tipo}): {x.n} incidente(s)</li>)}
            </ol>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Hosts: alocação atual → depois das recomendações</CardTitle></CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-muted-foreground">
              <tr><th className="py-1 pr-3">Host</th><th className="pr-3">VMs</th><th className="pr-3">vCPU:pCPU</th><th className="pr-3">RAM alocada</th><th>Incidentes</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {cap.hosts.map((h) => (
                <tr key={h.id}>
                  <td className="py-1 pr-3 font-medium">{h.nome}</td>
                  <td className="pr-3">{h.vms_ligadas}</td>
                  <td className="pr-3">{h.razao_vcpu ?? "—"}:1 → {h.razao_vcpu_depois ?? "—"}:1</td>
                  <td className="pr-3">{h.ram_alocada_pct ?? "—"}% → {h.ram_depois_pct ?? "—"}%</td>
                  <td>{h.incidentes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>Recomendações e decisões no período</CardTitle></CardHeader>
        <CardContent className="overflow-x-auto">
          {recsPeriodo.length === 0 ? <p className="text-sm text-muted-foreground">Nenhuma recomendação no período.</p> : (
            <table className="w-full text-sm">
              <thead className="text-left text-muted-foreground">
                <tr><th className="py-1 pr-3">VM</th><th className="pr-3">Ajuste</th><th className="pr-3">Risco</th><th className="pr-3">Situação</th><th>Decisão</th></tr>
              </thead>
              <tbody className="divide-y divide-border">
                {recsPeriodo.map((x) => (
                  <tr key={x.id}>
                    <td className="py-1 pr-3 font-medium">{x.vm}</td>
                    <td className="pr-3">{x.vcpu_antes}→{x.vcpu_novo} vCPU, {x.ram_antes_gb}→{x.ram_nova_gb} GB</td>
                    <td className="pr-3">{x.nivel_risco ?? "—"}</td>
                    <td className="pr-3">{STATUS_REC[x.status] ?? x.status}</td>
                    <td>{x.aprovado_por ? `${x.aprovado_por}, ${new Date(x.aprovado_em!).toLocaleDateString("pt-BR")}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <p className="text-xs text-muted-foreground">
        Método: demanda pelo P95 (médias de 15 min) com folga de CPU ~{cap.metodo.cpu_alvo}% e RAM ~{cap.metodo.ram_alvo}%; redução limitada pelo
        maior pico do último ano (alta temporada); hosts com N+1; economia = hosts liberados × (núcleos × licença + custo fixo).
      </p>
    </div>
  );
}

function Num({ v, t }: { v: number; t: string }) {
  return (
    <div>
      <p className="text-3xl font-semibold">{v}</p>
      <p className="text-xs text-muted-foreground">{t}</p>
    </div>
  );
}
