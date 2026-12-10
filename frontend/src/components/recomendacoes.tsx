"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, Check, Loader2, RefreshCw, Wrench, X } from "lucide-react";
import { api, type Recomendacao, type Saude } from "@/lib/api";
import { STATUS } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const RISCO: Record<string, Saude> = { alto: "critico", medio: "atencao", baixo: "ok" };
const ROTULO: Record<string, string> = {
  pendente: "Pendente", bloqueada: "Bloqueada", aprovada: "Executando", aplicada: "Aplicada",
  aguardando_reinicio: "Aplica no próximo reinício", falhou: "Falhou", rejeitada: "Rejeitada",
};

function Tamanho({ r }: { r: Recomendacao }) {
  const parte = (antes: number | null, depois: number | null, u: string) =>
    antes === depois ? `${antes} ${u}` : <span className="font-medium">{antes} → {depois} {u}</span>;
  return (
    <span className="text-sm">
      {parte(r.vcpu_antes, r.vcpu_novo, "vCPU")} · {parte(r.ram_antes_gb, r.ram_nova_gb, "GB")}
    </span>
  );
}

function Item({ r, onMudou }: { r: Recomendacao; onMudou: (r: Recomendacao) => void }) {
  const [confirmar, setConfirmar] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const risco = STATUS[RISCO[r.nivel_risco ?? ""] ?? "sem_dados"];
  const aberta = r.status === "pendente" || r.status === "bloqueada";

  const agir = async (acao: "approve" | "reject") => {
    setOcupado(true);
    setErro(null);
    try {
      onMudou(await api<Recomendacao>(`/recommendations/${r.id}/${acao}`, { method: "POST" }));
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setOcupado(false);
      setConfirmar(false);
    }
  };

  return (
    <li className={cn("space-y-2 rounded-md border border-l-4 p-3", risco.borderL, !aberta && "opacity-80")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Link href={`/vm/${r.vm_id}`} className="font-medium hover:underline">{r.vm}</Link>
          <span className="text-xs capitalize text-muted-foreground">{r.acao} · host {r.host}</span>
          <Tamanho r={r} />
        </div>
        <span className={cn("inline-flex items-center gap-1.5 text-xs font-medium", risco.text)}>
          <risco.icon className="h-3.5 w-3.5" aria-hidden /> risco {r.nivel_risco ?? "?"} · {ROTULO[r.status] ?? r.status}
        </span>
      </div>
      {r.impacto_resumo && <p className="text-xs text-muted-foreground">Impacto: {r.impacto_resumo}</p>}
      <details className="text-xs text-muted-foreground">
        <summary className="cursor-pointer hover:text-foreground">Por quê</summary>
        <p className="mt-1 whitespace-pre-line">{r.justificativa}</p>
      </details>
      {r.aprovado_por && (
        <p className="text-xs text-muted-foreground">
          {r.status === "rejeitada" ? "Rejeitada" : "Aprovada"} por {r.aprovado_por} em {new Date(r.aprovado_em!).toLocaleString("pt-BR")}
        </p>
      )}
      {(erro || r.erro) && <p className="break-words text-xs text-status-critico">{erro ?? `Erro do hypervisor: ${r.erro}`}</p>}
      {aberta && (
        <div className="flex flex-wrap gap-2">
          {r.status === "pendente" &&
            (confirmar ? (
              <>
                <Button size="sm" variant="destructive" onClick={() => agir("approve")} disabled={ocupado}>
                  {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <Check className="h-4 w-4" />} Confirmar no hypervisor
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirmar(false)} disabled={ocupado}>Cancelar</Button>
              </>
            ) : (
              <Button size="sm" onClick={() => setConfirmar(true)}>
                <Wrench className="h-4 w-4" /> Executar agora
              </Button>
            ))}
          {!confirmar && (
            <Button size="sm" variant="outline" onClick={() => agir("reject")} disabled={ocupado}>
              <X className="h-4 w-4" /> Rejeitar
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

/** Recomendações de redimensionamento com impacto calculado; executar = aprovar + aplicar no hypervisor. */
export function Recomendacoes({ vmId }: { vmId?: number }) {
  const [lista, setLista] = useState<Recomendacao[] | null>(null);
  const [gerando, setGerando] = useState(false);
  const [todas, setTodas] = useState(false);

  const carregar = useCallback(
    () => api<Recomendacao[]>(`/recommendations${vmId ? `?vm_id=${vmId}` : ""}`).then(setLista).catch(() => setLista([])),
    [vmId],
  );
  useEffect(() => {
    carregar();
  }, [carregar]);

  const gerar = async () => {
    setGerando(true);
    await api("/recommendations/gerar", { method: "POST" }).catch(() => {});
    await carregar();
    setGerando(false);
  };

  if (!lista) return null;
  const abertas = lista.filter((r) => r.status === "pendente" || r.status === "bloqueada");
  const visiveis = todas || vmId ? lista : abertas;
  if (vmId && lista.length === 0) return null;

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2"><Wrench className="h-5 w-5 text-primary" /> Recomendações de ajuste</CardTitle>
          <CardDescription>
            {abertas.length} aguardando decisão. Executar aplica no hypervisor (nunca reinicia a VM); tudo fica registrado.
          </CardDescription>
        </div>
        {!vmId && (
          <div className="flex gap-2">
            <Button variant="outline" size="sm" onClick={() => setTodas(!todas)}>{todas ? "Só abertas" : "Histórico"}</Button>
            <Button variant="outline" size="sm" onClick={gerar} disabled={gerando}>
              {gerando ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />} Recalcular
            </Button>
          </div>
        )}
      </CardHeader>
      <CardContent>
        {visiveis.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            Nenhuma recomendação aberta. <Link href="/capacidade" className="inline-flex items-center gap-1 text-primary hover:underline">Ver capacidade <ArrowRight className="h-3 w-3" /></Link>
          </p>
        ) : (
          <ul className="space-y-3">
            {visiveis.map((r) => (
              <Item key={r.id} r={r} onMudou={(n) => setLista((l) => l!.map((x) => (x.id === n.id ? n : x)))} />
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
