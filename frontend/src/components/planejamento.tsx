import Link from "next/link";
import { CalendarClock, PiggyBank, TrendingUp } from "lucide-react";
import type { Capacidade, PrevisaoRecurso, Saude } from "@/lib/api";
import { STATUS, StatusBadge } from "@/components/status";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const dinheiro = (v: number, moeda: string) => `${moeda} ${v.toLocaleString("pt-BR", { maximumFractionDigits: 0 })}`;

/** Quantos hosts o ambiente realmente precisa (N+1) e quanto se economiza desligando os que sobram. */
export function Consolidacao({ c }: { c: Capacidade["consolidacao"] }) {
  const semCusto = !c.custos.nucleo_ano && !c.custos.host_ano;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><PiggyBank className="h-5 w-5 text-primary" /> Consolidação e economia</CardTitle>
        <CardDescription>
          Hosts necessários com as recomendações aplicadas, mantendo 1 de reserva (N+1). A licença por núcleo só cai quando um host inteiro sai.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex flex-wrap gap-x-10 gap-y-2">
          <div>
            <p className="text-3xl font-semibold">{c.hosts_liberaveis}</p>
            <p className="text-xs text-muted-foreground">host(s) liberável(is)</p>
          </div>
          <div>
            <p className="text-3xl font-semibold">{semCusto ? "—" : dinheiro(c.economia_ano, c.custos.moeda)}</p>
            <p className="text-xs text-muted-foreground">
              economia por ano{semCusto && <> · <Link href="/settings" className="text-primary hover:underline print:hidden">informe os custos</Link></>}
            </p>
          </div>
        </div>
        <ul className="divide-y divide-border text-sm">
          {c.grupos.map((g) => (
            <li key={g.grupo} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <span className="font-medium">{g.grupo}</span>
                {g.site && <span className="text-muted-foreground"> · {g.site}</span>}
                <span className="text-muted-foreground"> · {g.hosts} host(s)</span>
              </span>
              <span className="text-muted-foreground">
                precisa de {g.necessarios_hoje} hoje → <b className="text-foreground">{g.necessarios_depois}</b> depois
                {g.reserva ? " (com reserva)" : " (host único, sem reserva)"}
                {g.liberaveis.length > 0 && (
                  <> · liberar <b className="text-foreground">{g.liberaveis.join(", ")}</b> ({g.nucleos_liberaveis} núcleos{!semCusto && `, ${dinheiro(g.economia_ano, c.custos.moeda)}/ano`})</>
                )}
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function prazo(r: PrevisaoRecurso | null): { saude: Saude; texto: string } {
  if (!r) return { saude: "sem_dados", texto: "—" };
  const m = r.meses_ate_limite;
  if (m == null) return { saude: "ok", texto: "estável" };
  return { saude: m < 3 ? "critico" : m < 12 ? "atencao" : "ok", texto: m === 0 ? "já no limite" : `${m} meses` };
}

/** Em quanto tempo cada host chega a 90% (tendência do uso real dos últimos 6 meses). */
export function PrevisaoHosts({ p }: { p: Capacidade["previsao"] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><CalendarClock className="h-5 w-5 text-primary" /> Previsão de capacidade</CardTitle>
        <CardDescription>Tendência do uso real somado das VMs de cada host, até 90% da capacidade física. Precisa de 14+ dias de dados.</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="divide-y divide-border text-sm">
          {p.map((h) => (
            <li key={h.id} className="grid gap-2 py-2 sm:grid-cols-[1fr_1fr_1fr]">
              <span className="font-medium">{h.nome}{h.site && <span className="font-normal text-muted-foreground"> · {h.site}</span>}</span>
              {!h.ram && !h.cpu ? (
                <span className="text-muted-foreground sm:col-span-2">coletando: {h.dias_dados} de 14 dias</span>
              ) : (
                (["ram", "cpu"] as const).map((k) => {
                  const r = h[k];
                  const pz = prazo(r);
                  return (
                    <span key={k} className="flex flex-wrap items-center gap-2">
                      <span className="w-9 text-muted-foreground">{k.toUpperCase()}</span>
                      {r && <span className="text-muted-foreground">{r.uso_atual}/{r.capacidade} {r.unidade} <TrendingUp className={cn("inline h-3.5 w-3.5", r.crescimento_mes <= 0 && "rotate-90")} aria-hidden /> {r.crescimento_mes > 0 ? "+" : ""}{r.crescimento_mes}/mês</span>}
                      <span className={cn("font-medium", STATUS[pz.saude].text)}>{pz.texto}</span>
                    </span>
                  );
                })
              )}
            </li>
          ))}
        </ul>
        {p.length === 0 && <p className="text-sm text-muted-foreground">Nenhum host.</p>}
        <p className="mt-3 flex items-center gap-2 text-xs text-muted-foreground">
          <StatusBadge saude="critico" /> menos de 3 meses <StatusBadge saude="atencao" /> menos de 12 <StatusBadge saude="ok" /> 12+ ou estável
        </p>
      </CardContent>
    </Card>
  );
}
