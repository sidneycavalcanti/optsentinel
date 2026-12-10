"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Loader2, Send, Sparkles, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { Markdown } from "@/components/markdown";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

type Msg = { role: "user" | "assistant"; content: string };
const CHAVE = "optsentinel-chat";
const SUGESTOES = [
  "Faça uma análise geral do ambiente com sugestões de melhoria",
  "Quais VMs estão superdimensionadas e quanto recurso posso liberar?",
  "Algum incidente recente tem relação com falta de recurso?",
  "O host aguenta mais uma VM de 4 vCPU e 8 GB?",
];

export default function ChatPage() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [vms, setVms] = useState<string[]>([]);
  const fim = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setMsgs(JSON.parse(sessionStorage.getItem(CHAVE) ?? "[]"));
    api<{ nome: string }[]>("/vms").then((l) => setVms(l.map((v) => v.nome))).catch(() => {});
    const q = new URLSearchParams(window.location.search).get("q");
    if (q) setTexto(q);
  }, []);
  useEffect(() => {
    sessionStorage.setItem(CHAVE, JSON.stringify(msgs));
    fim.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs]);

  const enviar = async (conteudo: string) => {
    if (!conteudo.trim() || ocupado) return;
    const nova = [...msgs, { role: "user" as const, content: conteudo.trim() }];
    setMsgs(nova);
    setTexto("");
    setOcupado(true);
    setErro(null);
    try {
      const r = await api<{ resposta: string }>("/ia/chat", { method: "POST", body: JSON.stringify({ mensagens: nova }) });
      setMsgs([...nova, { role: "assistant", content: r.resposta }]);
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setOcupado(false);
    }
  };

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold"><Sparkles className="h-6 w-6 text-primary" /> Assistente</h1>
          <p className="text-sm text-muted-foreground">
            Responde com os dados do seu ambiente (inventário, uso, agente Zabbix e incidentes). Cite o nome de uma VM para a análise detalhada dela.
          </p>
        </div>
        {msgs.length > 0 && (
          <Button variant="ghost" size="sm" onClick={() => setMsgs([])}><Trash2 className="h-4 w-4" /> Nova conversa</Button>
        )}
      </div>

      {msgs.length === 0 && (
        <div className="grid gap-2 sm:grid-cols-2">
          {SUGESTOES.map((s) => (
            <button key={s} onClick={() => enviar(s)} className="rounded-lg border border-border p-3 text-left text-sm hover:bg-muted">{s}</button>
          ))}
          {vms.slice(0, 4).map((v) => (
            <button key={v} onClick={() => enviar(`Analise a VM ${v} em detalhe: uso, incidentes, dimensionamento e boas práticas.`)}
              className="rounded-lg border border-border p-3 text-left text-sm hover:bg-muted">
              Analisar a VM <b>{v}</b>
            </button>
          ))}
        </div>
      )}

      <div className="space-y-4">
        {msgs.map((m, i) =>
          m.role === "user" ? (
            <div key={i} className="ml-auto max-w-[85%] whitespace-pre-wrap rounded-lg bg-primary/15 px-4 py-2.5 text-sm">{m.content}</div>
          ) : (
            <Card key={i} className="p-4"><Markdown texto={m.content} /></Card>
          ),
        )}
        {ocupado && <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Analisando os dados do ambiente...</p>}
        {erro && (
          <p className="break-words text-sm text-status-critico">
            {erro} {erro.includes("não configurada") && <Link href="/settings" className="underline">Configurar IA</Link>}
          </p>
        )}
        <div ref={fim} />
      </div>

      <form
        onSubmit={(e) => { e.preventDefault(); enviar(texto); }}
        className="sticky bottom-4 flex items-end gap-2 rounded-lg border border-border bg-card p-2 shadow-lg"
      >
        <textarea
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); enviar(texto); } }}
          rows={Math.min(6, texto.split("\n").length)}
          placeholder="Pergunte sobre o ambiente… (Enter envia, Shift+Enter quebra linha)"
          className="flex-1 resize-none bg-transparent px-2 py-1.5 text-sm outline-none"
          autoFocus
        />
        <Button type="submit" size="icon" disabled={ocupado || !texto.trim()} aria-label="Enviar"><Send className="h-4 w-4" /></Button>
      </form>
    </div>
  );
}
