"use client";
import { useCallback, useEffect, useState } from "react";
import { Loader2, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api, type Connection } from "@/lib/api";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Senha } from "@/components/ui/senha";
import { Label } from "@/components/ui/label";

// Campos que mudam por hypervisor; o resto do formulário é igual pra todos.
const TIPOS = {
  vmware: {
    label: "VMware vCenter / ESXi", porta: 443, host: "vcenter.local", usuario: "administrator@vsphere.local",
    dica: "Uma conta só leitura basta para monitorar.",
  },
  proxmox: {
    label: "Proxmox VE", porta: 8006, host: "pve.local", usuario: "monitor@pve!optsentinel",
    dica: "Recomendado: API token (Datacenter → Permissões → API Tokens, papel PVEAuditor). Usuário = usuario@realm!nome-do-token, senha = segredo do token. Também aceita usuário/senha (ex.: root@pam).",
  },
  hyperv: {
    label: "Microsoft Hyper-V", porta: 5986, host: "hyperv01.dominio.local", usuario: "DOMINIO\\svc-optsentinel",
    dica: "Via WinRM: porta 5986 (HTTPS) ou 5985 (HTTP). A conta precisa estar no grupo Hyper-V Administrators do host.",
  },
} as const;
type Tipo = keyof typeof TIPOS;

const VAZIO = { tipo: "vmware" as Tipo, nome: "", host: "", porta: 443, usuario: "", senha: "", verificar_ssl: true, site: "" };

export default function ConnectionsPage() {
  const [conns, setConns] = useState<Connection[]>([]);
  const [form, setForm] = useState(VAZIO);
  const [salvando, setSalvando] = useState(false);
  const [sincronizando, setSincronizando] = useState<number | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  const carregar = useCallback(() => api<Connection[]>("/connections").then(setConns).catch((e) => setErro(e.message)), []);
  useEffect(() => {
    carregar();
  }, [carregar]);

  const sincronizar = async (id: number) => {
    setSincronizando(id);
    try {
      await api(`/connections/${id}/sync`, { method: "POST" });
    } finally {
      setSincronizando(null);
      carregar();
    }
  };

  const salvar = async (e: React.FormEvent) => {
    e.preventDefault();
    setSalvando(true);
    setErro(null);
    try {
      const c = await api<Connection>("/connections", {
        method: "POST",
        body: JSON.stringify({ ...form, site: form.site || null }),
      });
      setForm(VAZIO);
      await carregar();
      sincronizar(c.id); // primeira coleta já na hora, sem esperar o scheduler
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  const remover = async (c: Connection) => {
    if (!window.confirm(`Remover a conexão "${c.nome}" e todo o inventário/métricas dela?`)) return;
    await api(`/connections/${c.id}`, { method: "DELETE" });
    carregar();
  };

  const set = (k: keyof typeof VAZIO) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.type === "number" ? Number(e.target.value) : e.target.value });

  return (
    <div className="grid gap-6 lg:grid-cols-[420px_1fr]">
      <Card className="h-fit">
        <CardHeader>
          <CardTitle>Nova conexão</CardTitle>
          <CardDescription>A conexão é testada antes de salvar. A senha fica criptografada no banco.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={salvar} className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="tipo">Tipo</Label>
              <select
                id="tipo"
                value={form.tipo}
                onChange={(e) => {
                  const tipo = e.target.value as Tipo;
                  setForm({ ...form, tipo, porta: TIPOS[tipo].porta });
                }}
                className="h-9 w-full rounded-md border border-border bg-card px-3 text-sm"
              >
                {Object.entries(TIPOS).map(([k, t]) => (
                  <option key={k} value={k}>{t.label}</option>
                ))}
              </select>
              <p className="text-xs text-muted-foreground">{TIPOS[form.tipo].dica}</p>
            </div>
            <Campo id="nome" label="Nome" value={form.nome} onChange={set("nome")} placeholder="Cluster Hotel Centro" required />
            <div className="grid grid-cols-[1fr_100px] gap-3">
              <Campo id="host" label="Host" value={form.host} onChange={set("host")} placeholder={TIPOS[form.tipo].host} required />
              <Campo id="porta" label="Porta" type="number" value={form.porta} onChange={set("porta")} required />
            </div>
            <Campo id="usuario" label="Usuário" value={form.usuario} onChange={set("usuario")} placeholder={TIPOS[form.tipo].usuario} required />
            <Campo id="senha" label={form.tipo === "proxmox" && form.usuario.includes("!") ? "Segredo do token" : "Senha"} type="password" value={form.senha} onChange={set("senha")} required />
            <Campo id="site" label="Site (opcional)" value={form.site} onChange={set("site")} placeholder="Hotel Centro" />
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.verificar_ssl} onChange={set("verificar_ssl")} className="rounded border-border bg-transparent" />
              Verificar certificado SSL
            </label>
            {erro && <p className="text-sm text-status-critico">{erro}</p>}
            <Button type="submit" disabled={salvando} className="w-full">
              {salvando ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
              Testar e salvar
            </Button>
          </form>
        </CardContent>
      </Card>

      <section className="space-y-3">
        <h1 className="text-2xl font-semibold">Conexões</h1>
        {conns.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma conexão cadastrada.</p>}
        {conns.map((c) => (
          <Card key={c.id} className="flex flex-wrap items-center justify-between gap-4 p-4">
            <div className="min-w-0 space-y-1">
              <div className="flex items-center gap-3">
                <p className="font-medium">{c.nome}</p>
                <StatusBadge saude={c.ultimo_erro ? "critico" : c.ultima_sincronizacao ? "ok" : "sem_dados"} />
              </div>
              <p className="text-xs text-muted-foreground">
                {TIPOS[c.tipo as Tipo]?.label ?? c.tipo} · {c.host}:{c.porta}
                {c.site && ` · ${c.site}`}
                {c.ultima_sincronizacao && ` · última coleta ${new Date(c.ultima_sincronizacao).toLocaleString("pt-BR")}`}
              </p>
              {c.ultimo_erro && <p className="break-all text-xs text-status-critico">{c.ultimo_erro}</p>}
            </div>
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={() => sincronizar(c.id)} disabled={sincronizando === c.id}>
                <RefreshCw className={sincronizando === c.id ? "h-4 w-4 animate-spin" : "h-4 w-4"} /> Sincronizar
              </Button>
              <Button variant="ghost" size="icon" onClick={() => remover(c)} aria-label={`Remover ${c.nome}`}>
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
          </Card>
        ))}
      </section>
    </div>
  );
}

function Campo({ id, label, ...props }: { id: string; label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      {props.type === "password" ? <Senha id={id} {...props} /> : <Input id={id} {...props} />}
    </div>
  );
}
