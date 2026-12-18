"use client";
import { useCallback, useEffect, useState } from "react";
import { Loader2, RefreshCw, Save, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Senha } from "@/components/ui/senha";
import { CardSenha, CardSSO } from "./acesso";
import { CardUsuarios } from "./usuarios";
import { CardIA } from "./ia";
import { CardCustos } from "./custos";
import { Label } from "@/components/ui/label";

type ZabbixCfg = {
  configurado: boolean;
  origem: "interface" | "env" | null;
  url: string | null;
  verificar_ssl: boolean;
  ativo: boolean;
  mapa: Record<string, string>;
  versao?: string;
  status: { ultima_sincronizacao: string | null; ultimo_erro: string | null; eventos: number; pontos_agente?: number } | null;
};

const lerMapa = (txt: string) =>
  Object.fromEntries(txt.split("\n").map((l) => l.split("=").map((x) => x.trim())).filter(([k, v]) => k && v));

export default function SettingsPage() {
  const [eu, setEu] = useState<{ email: string | null; papel: string | null } | null>(null);
  const [cfg, setCfg] = useState<ZabbixCfg | null>(null);
  const [form, setForm] = useState({ url: "", token: "", verificar_ssl: true, ativo: true, mapa: "" });
  const [ocupado, setOcupado] = useState<"salvar" | "sync" | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);

  const aplicar = (c: ZabbixCfg) => {
    setCfg(c);
    setForm({ url: c.url ?? "", token: "", verificar_ssl: c.verificar_ssl, ativo: c.ativo, mapa: Object.entries(c.mapa ?? {}).map(([k, v]) => `${k} = ${v}`).join("\n") });
  };
  const carregar = useCallback(() => api<ZabbixCfg>("/settings/zabbix").then(aplicar).catch((e) => setErro(e.message)), []);
  useEffect(() => {
    carregar();
    api<{ email: string | null; papel: string | null }>("/auth/estado").then(setEu).catch(() => {});
  }, [carregar]);

  const executar = async (tipo: "salvar" | "sync", fn: () => Promise<ZabbixCfg>) => {
    setOcupado(tipo);
    setErro(null);
    setOk(null);
    try {
      const c = await fn();
      aplicar(c);
      setOk(c.versao ? `Conectado ao Zabbix ${c.versao}.` : "Sincronizado.");
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setOcupado(null);
    }
  };

  const salvar = (e: React.FormEvent) => {
    e.preventDefault();
    executar("salvar", () => api<ZabbixCfg>("/settings/zabbix", { method: "PUT", body: JSON.stringify({ ...form, token: form.token || null, mapa: lerMapa(form.mapa) }) }));
  };

  const remover = async () => {
    if (!window.confirm("Remover a configuração do Zabbix? Os incidentes já importados continuam.")) return;
    await api("/settings/zabbix", { method: "DELETE" });
    setOk(null);
    carregar();
  };

  const st = cfg?.status;
  const saude = !cfg?.configurado ? "sem_dados" : st?.ultimo_erro ? "critico" : st?.ultima_sincronizacao ? "ok" : "sem_dados";

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="text-2xl font-semibold">Configurações</h1>

      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle>Zabbix</CardTitle>
            <StatusBadge saude={saude} />
          </div>
          <CardDescription>
            Os problemas do Zabbix viram incidentes, e a CPU/RAM medidas pelo agente dentro das VMs entram na análise de
            capacidade (no lugar da medição do hypervisor). Busca a cada ciclo; na primeira vez traz 7 dias de incidentes e 30 de métricas.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-5">
          {cfg?.configurado && (
            <div className="space-y-1 rounded-md border border-border p-3 text-sm">
              {cfg.origem === "env" && (
                <p className="text-muted-foreground">Configurado pelo arquivo .env. Salvar aqui passa a valer no lugar dele.</p>
              )}
              {st?.ultima_sincronizacao && (
                <p>
                  Última busca: {new Date(st.ultima_sincronizacao).toLocaleString("pt-BR")} · {st.eventos} evento(s)
                  {st.pontos_agente !== undefined && ` · ${st.pontos_agente} ponto(s) de métrica do agente`}
                </p>
              )}
              {st?.ultimo_erro && <p className="break-all text-status-critico">{st.ultimo_erro}</p>}
              {!cfg.ativo && <p className="text-muted-foreground">Busca automática pausada.</p>}
            </div>
          )}

          <form onSubmit={salvar} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="url">URL do Zabbix</Label>
              <Input id="url" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://zabbix.exemplo.com" required />
              <p className="text-xs text-muted-foreground">O endereço que você abre no navegador; o caminho /api_jsonrpc.php é completado sozinho.</p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="token">Token de API</Label>
              <Senha
                id="token"
                value={form.token}
                onChange={(e) => setForm({ ...form, token: e.target.value })}
                placeholder={cfg?.configurado ? "•••••• (deixe vazio para manter o atual)" : ""}
                required={!cfg?.configurado}
              />
              <p className="text-xs text-muted-foreground">
                No Zabbix: Users → API tokens → Create API token. Leitura dos grupos de hosts basta. Fica criptografado no banco.
              </p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="mapa">Nomes diferentes (opcional)</Label>
              <textarea
                id="mapa"
                rows={3}
                value={form.mapa}
                onChange={(e) => setForm({ ...form, mapa: e.target.value })}
                placeholder={"app-202 = appnew\nialab-203 = ia-lab"}
                className="w-full rounded-md border border-border bg-transparent px-3 py-2 font-mono text-sm"
              />
              <p className="text-xs text-muted-foreground">Uma linha por host: nome no Zabbix = nome da VM (ou do host) aqui.</p>
            </div>
            <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={form.verificar_ssl} onChange={(e) => setForm({ ...form, verificar_ssl: e.target.checked })} className="rounded border-border bg-transparent" />
                Verificar certificado SSL
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={form.ativo} onChange={(e) => setForm({ ...form, ativo: e.target.checked })} className="rounded border-border bg-transparent" />
                Buscar incidentes automaticamente
              </label>
            </div>

            {erro && <p className="break-all text-sm text-status-critico">{erro}</p>}
            {ok && <p className="text-sm text-status-ok">{ok}</p>}

            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={ocupado !== null}>
                {ocupado === "salvar" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                Testar e salvar
              </Button>
              {cfg?.configurado && (
                <Button type="button" variant="outline" disabled={ocupado !== null} onClick={() => executar("sync", () => api<ZabbixCfg>("/settings/zabbix/sync", { method: "POST" }))}>
                  <RefreshCw className={ocupado === "sync" ? "h-4 w-4 animate-spin" : "h-4 w-4"} /> Buscar agora
                </Button>
              )}
              {cfg?.origem === "interface" && (
                <Button type="button" variant="ghost" onClick={remover}>
                  <Trash2 className="h-4 w-4" /> Remover
                </Button>
              )}
            </div>
          </form>
        </CardContent>
      </Card>

      <CardIA />
      <CardCustos />
      {eu?.papel === "admin" && <CardUsuarios euEmail={eu.email} />}
      {eu?.papel === "admin" && <CardSSO />}
      <CardSenha />
    </div>
  );
}
