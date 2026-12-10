"use client";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Incidente, PontoHistorico, TipoMetrica } from "@/lib/api";
import { cor } from "@/lib/cores";
import { SEVERIDADE } from "@/components/status";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const fmtHora = (curto: boolean) => (t: number) =>
  new Date(t).toLocaleString("pt-BR", curto ? { hour: "2-digit", minute: "2-digit" } : { day: "2-digit", month: "2-digit", hour: "2-digit" });

/** Série temporal de uma métrica com os incidentes do período marcados como linhas verticais. */
export function MetricChart({
  titulo, tipo, unidade, dados, incidentes, horas,
}: {
  titulo: string; tipo: TipoMetrica; unidade: string; dados: PontoHistorico[]; incidentes: Incidente[]; horas: number;
}) {
  const pontos = dados.filter((p) => p[tipo] != null);
  const [ini, fim] = [pontos[0]?.t ?? 0, pontos.at(-1)?.t ?? 0];
  const fmt = fmtHora(horas <= 24);
  const eixo = cor("muted-foreground");

  return (
    <Card>
      <CardHeader className="pb-1">
        <CardTitle className="text-sm font-medium text-muted-foreground">{titulo}</CardTitle>
      </CardHeader>
      <CardContent className="h-56 pb-3">
        {pontos.length === 0 ? (
          <p className="flex h-full items-center justify-center text-sm text-muted-foreground">Sem dados no período</p>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={pontos} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
              <CartesianGrid stroke={cor("border")} vertical={false} />
              <XAxis dataKey="t" type="number" scale="time" domain={[ini, fim]} tickFormatter={fmt}
                     stroke={eixo} fontSize={11} tickLine={false} minTickGap={40} />
              <YAxis stroke={eixo} fontSize={11} tickLine={false} axisLine={false} width={44}
                     domain={unidade === "%" ? [0, 100] : [0, "auto"]} />
              <Tooltip
                contentStyle={{ background: cor("card"), border: `1px solid ${cor("border")}`, borderRadius: 6, fontSize: 12 }}
                labelFormatter={(t) => new Date(t as number).toLocaleString("pt-BR")}
                formatter={(v: number, nome) => [`${v.toFixed(1)} ${unidade}`, nome === tipo ? "média" : "pico"]}
              />
              {incidentes
                .map((i) => ({ i, t: new Date(i.aberto_em).getTime() }))
                .filter(({ t }) => t >= ini && t <= fim)
                .map(({ i, t }) => (
                  <ReferenceLine key={i.id} x={t} stroke={cor(SEVERIDADE[i.severidade].cssVar)} strokeDasharray="4 3" strokeWidth={1.5} />
                ))}
              <Line dataKey={`${tipo}_pico`} stroke={cor("muted-foreground")} strokeOpacity={0.35} strokeWidth={1} dot={false} isAnimationActive={false} />
              <Line dataKey={tipo} stroke={cor("primary")} strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </CardContent>
    </Card>
  );
}
