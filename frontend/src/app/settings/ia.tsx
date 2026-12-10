"use client";
import { useEffect, useState } from "react";
import { ListRestart, Loader2, Save, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Senha } from "@/components/ui/senha";

type IACfg = { configurado: boolean; tem_chave: boolean; tipo: "openai" | "anthropic" | null; base_url: string | null; modelo: string | null; verificar_ssl: boolean | null; ativo: boolean | null };

// Atalhos: todos falam a API compatível com OpenAI, menos o Claude direto.
const PRESETS = [
  { nome: "LiteLLM", tipo: "openai", url: "http://litellm:4000/v1", dica: "Proxy do lab: modelos de nuvem e locais por um endereço só. Chave = master key do LiteLLM." },
  { nome: "Ollama", tipo: "openai", url: "http://IP-DO-OLLAMA:11434/v1", dica: "IA local: troque IP-DO-OLLAMA pelo endereço da máquina. Sem chave." },
  { nome: "Open WebUI", tipo: "openai", url: "http://IP-DO-OPENWEBUI:3000/api", dica: "Troque o IP. Chave: Open WebUI → Configurações → Conta → Chaves de API." },
  { nome: "OpenAI", tipo: "openai", url: "https://api.openai.com/v1", dica: "Chave em platform.openai.com." },
  { nome: "Claude (Anthropic)", tipo: "anthropic", url: "", dica: "Chave em console.anthropic.com." },
] as const;

export function CardIA() {
  const [cfg, setCfg] = useState<IACfg | null>(null);
  const [f, setF] = useState({ tipo: "openai" as "openai" | "anthropic", base_url: "", api_key: "", modelo: "", verificar_ssl: true, ativo: true });
  const [modelos, setModelos] = useState<string[]>([]);
  const [dica, setDica] = useState<string>("");
  const [ocupado, setOcupado] = useState<"modelos" | "salvar" | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; texto: string } | null>(null);

  useEffect(() => {
    api<IACfg>("/ia/config").then((c) => {
      setCfg(c);
      if (c.configurado)
        setF({ tipo: c.tipo ?? "openai", base_url: c.base_url ?? "", api_key: "", modelo: c.modelo ?? "", verificar_ssl: c.verificar_ssl ?? true, ativo: c.ativo ?? true });
    }).catch((e) => setMsg({ ok: false, texto: e.message }));
  }, []);

  const corpo = () => JSON.stringify({ ...f, api_key: f.api_key || null, base_url: f.base_url || null, modelo: f.modelo || "-" });
  const carregar = async () => {
    setOcupado("modelos");
    setMsg(null);
    try {
      const l = await api<string[]>("/ia/modelos", { method: "POST", body: corpo() });
      setModelos(l);
      if (!f.modelo && l.length) setF((x) => ({ ...x, modelo: l[0] }));
      setMsg({ ok: true, texto: `${l.length} modelo(s) encontrado(s).` });
    } catch (e) {
      setMsg({ ok: false, texto: (e as Error).message });
    } finally {
      setOcupado(null);
    }
  };
  const salvar = async (e: React.FormEvent) => {
    e.preventDefault();
    setOcupado("salvar");
    setMsg(null);
    try {
      setCfg(await api<IACfg>("/ia/config", { method: "PUT", body: corpo() }));
      setF((x) => ({ ...x, api_key: "" }));
      setMsg({ ok: true, texto: "IA conectada. A primeira análise do ambiente está sendo gerada e aparece no Dashboard em instantes." });
    } catch (e) {
      setMsg({ ok: false, texto: (e as Error).message });
    } finally {
      setOcupado(null);
    }
  };
  const remover = async () => {
    if (!window.confirm("Desconectar a IA?")) return;
    await api("/ia/config", { method: "DELETE" });
    setCfg(null);
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Inteligência artificial</CardTitle>
        <CardDescription>
          Análise automática do ambiente com sugestões de melhoria (ao conectar e todo dia) e o chat do Assistente.
          A IA recebe só o resumo do inventário, métricas e incidentes; nunca as senhas.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={salvar} className="space-y-4">
          <div className="flex flex-wrap gap-2">
            {PRESETS.map((p) => (
              <Button key={p.nome} type="button" variant="outline" size="sm"
                onClick={() => { setF({ ...f, tipo: p.tipo, base_url: p.url, modelo: "" }); setModelos([]); setDica(p.dica); }}>
                {p.nome}
              </Button>
            ))}
          </div>
          {dica && <p className="text-xs text-muted-foreground">{dica}</p>}

          <div className="flex gap-4 text-sm">
            {(["openai", "anthropic"] as const).map((t) => (
              <label key={t} className="flex items-center gap-2">
                <input type="radio" name="tipo" checked={f.tipo === t} onChange={() => setF({ ...f, tipo: t })} />
                {t === "openai" ? "API compatível com OpenAI" : "API da Anthropic"}
              </label>
            ))}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="base_url">URL da API</Label>
            <Input id="base_url" value={f.base_url} onChange={(e) => setF({ ...f, base_url: e.target.value })}
              placeholder={f.tipo === "anthropic" ? "https://api.anthropic.com/v1 (padrão)" : "http://litellm:4000/v1"} required={f.tipo === "openai"} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="api_key">Chave de API</Label>
            <Senha id="api_key" value={f.api_key} onChange={(e) => setF({ ...f, api_key: e.target.value })}
              placeholder={cfg?.tem_chave ? "•••••• (deixe vazio para manter a atual)" : "vazio se o endpoint não pede chave"} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="modelo">Modelo</Label>
            <div className="flex gap-2">
              <Input id="modelo" list="lista-modelos" value={f.modelo} onChange={(e) => setF({ ...f, modelo: e.target.value })} placeholder="clique em Carregar modelos" required />
              <datalist id="lista-modelos">{modelos.map((m) => <option key={m} value={m} />)}</datalist>
              <Button type="button" variant="outline" onClick={carregar} disabled={ocupado !== null}>
                {ocupado === "modelos" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ListRestart className="h-4 w-4" />} Carregar modelos
              </Button>
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.verificar_ssl} onChange={(e) => setF({ ...f, verificar_ssl: e.target.checked })} /> Verificar certificado SSL
          </label>

          {msg && <p className={`break-words text-sm ${msg.ok ? "text-status-ok" : "text-status-critico"}`}>{msg.texto}</p>}
          <div className="flex gap-2">
            <Button type="submit" disabled={ocupado !== null}>
              {ocupado === "salvar" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} Testar e salvar
            </Button>
            {cfg?.configurado && <Button type="button" variant="ghost" onClick={remover}><Trash2 className="h-4 w-4" /> Desconectar</Button>}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
