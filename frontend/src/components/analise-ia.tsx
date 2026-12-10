"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, MessageSquare, RefreshCw, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { Markdown } from "@/components/markdown";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

type Analise = { texto?: string; gerado_em?: string; modelo?: string; erro?: string | null };

/** Análise geral do ambiente feita pela IA (gerada ao integrar e todo dia), com sugestões de melhoria. */
export function AnaliseIA() {
  const [a, setA] = useState<Analise | null>(null);
  const [configurada, setConfigurada] = useState<boolean | null>(null);
  const [gerando, setGerando] = useState(false);
  const [aberta, setAberta] = useState(false);

  useEffect(() => {
    api<{ configurado: boolean }>("/ia/config").then((c) => setConfigurada(c.configurado)).catch(() => setConfigurada(false));
    api<Analise>("/ia/analise").then(setA).catch(() => {});
  }, []);

  const gerar = async () => {
    setGerando(true);
    try {
      setA(await api<Analise>("/ia/analise", { method: "POST" }));
      setAberta(true);
    } catch (e) {
      setA({ ...a, erro: (e as Error).message });
    } finally {
      setGerando(false);
    }
  };

  if (configurada === false)
    return (
      <Card className="flex flex-wrap items-center justify-between gap-3 p-4 text-sm">
        <span className="flex items-center gap-2 text-muted-foreground">
          <Sparkles className="h-4 w-4 text-primary" /> Conecte uma IA (LiteLLM, Ollama, OpenAI ou Claude) para receber análise e sugestões de melhoria.
        </span>
        <Link href="/settings" className="text-primary hover:underline">Configurar IA</Link>
      </Card>
    );
  if (configurada === null) return null;

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-start justify-between gap-3 space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2"><Sparkles className="h-5 w-5 text-primary" /> Análise da IA</CardTitle>
          <CardDescription>
            {a?.gerado_em ? `Gerada em ${new Date(a.gerado_em).toLocaleString("pt-BR")} · ${a.modelo}` : "Ainda não gerada."} Atualiza todo dia.
          </CardDescription>
        </div>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" onClick={gerar} disabled={gerando}>
            {gerando ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />} {gerando ? "Analisando..." : "Analisar agora"}
          </Button>
          <Link href="/chat" className="inline-flex h-8 items-center gap-2 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground hover:bg-primary/90">
            <MessageSquare className="h-4 w-4" /> Conversar
          </Link>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {a?.erro && <p className="break-words text-sm text-status-critico">Última tentativa falhou: {a.erro}</p>}
        {a?.texto && (
          <>
            <div className={aberta ? "" : "relative max-h-64 overflow-hidden"}>
              <Markdown texto={a.texto} />
              {!aberta && <div className="absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-card to-transparent" />}
            </div>
            <button onClick={() => setAberta(!aberta)} className="text-sm text-primary hover:underline">
              {aberta ? "Mostrar menos" : "Ler análise completa"}
            </button>
          </>
        )}
        {!a?.texto && !a?.erro && <p className="text-sm text-muted-foreground">A primeira análise roda logo após conectar a IA; clique em “Analisar agora” para gerar.</p>}
      </CardContent>
    </Card>
  );
}
