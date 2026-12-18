"use client";
import { useEffect, useState } from "react";
import { KeyRound, Loader2, Save, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Senha } from "@/components/ui/senha";

type SSO = {
  configurado: boolean; provedor: "microsoft" | "oidc" | null; tenant: string | null; issuer: string | null;
  client_id: string | null; permitidos: string[] | null; url_publica: string | null; nome_botao: string | null; ativo: boolean | null;
};

const VAZIO = { provedor: "microsoft" as "microsoft" | "oidc", tenant: "", issuer: "", client_id: "", client_secret: "", permitidos: "", url_publica: "", nome_botao: "", ativo: true };

function Campo({ id, label, dica, children }: { id: string; label: string; dica?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {dica && <p className="text-xs text-muted-foreground">{dica}</p>}
    </div>
  );
}

export function CardSSO() {
  const [cfg, setCfg] = useState<SSO | null>(null);
  const [f, setF] = useState(VAZIO);
  const [msg, setMsg] = useState<{ ok: boolean; texto: string } | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [origem, setOrigem] = useState("");

  const aplicar = (c: SSO) => {
    setCfg(c);
    if (c.configurado)
      setF({
        provedor: c.provedor ?? "microsoft", tenant: c.tenant ?? "", issuer: c.issuer ?? "", client_id: c.client_id ?? "",
        client_secret: "", permitidos: (c.permitidos ?? []).join(", "), url_publica: c.url_publica ?? "",
        nome_botao: c.nome_botao ?? "", ativo: c.ativo ?? true,
      });
  };
  useEffect(() => {
    setOrigem(window.location.origin);
    api<SSO>("/auth/sso").then(aplicar).catch((e) => setMsg({ ok: false, texto: e.message }));
  }, []);

  const salvar = async (e: React.FormEvent) => {
    e.preventDefault();
    setOcupado(true);
    setMsg(null);
    try {
      const body = {
        ...f,
        client_secret: f.client_secret || null,
        permitidos: f.permitidos.split(/[,\s;]+/).filter(Boolean),
        url_publica: f.url_publica || null,
        nome_botao: f.nome_botao || null,
      };
      aplicar(await api<SSO>("/auth/sso", { method: "PUT", body: JSON.stringify(body) }));
      setMsg({ ok: true, texto: "SSO salvo. O botão já aparece na tela de login." });
    } catch (e) {
      setMsg({ ok: false, texto: (e as Error).message });
    } finally {
      setOcupado(false);
    }
  };

  const remover = async () => {
    if (!window.confirm("Remover o login único (SSO)? O login por usuário e senha continua.")) return;
    await api("/auth/sso", { method: "DELETE" });
    setCfg(null);
    setF(VAZIO);
  };

  const ms = f.provedor === "microsoft";
  const callback = `${f.url_publica.replace(/\/$/, "") || origem}/api/auth/sso/callback`;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Login único (SSO)</CardTitle>
        <CardDescription>
          Entrar com a conta Microsoft 365 (Entra ID) ou qualquer provedor OpenID Connect (Google, Keycloak, Authentik...).
          O login por usuário e senha continua valendo.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={salvar} className="space-y-4">
          <div className="flex gap-4 text-sm">
            {(["microsoft", "oidc"] as const).map((p) => (
              <label key={p} className="flex items-center gap-2">
                <input type="radio" name="provedor" checked={f.provedor === p} onChange={() => setF({ ...f, provedor: p })} />
                {p === "microsoft" ? "Microsoft 365 / Entra ID" : "Outro (OpenID Connect)"}
              </label>
            ))}
          </div>

          <div className="rounded-md border border-border p-3 text-xs text-muted-foreground">
            {ms ? (
              <>No portal do Azure: <b>Entra ID → Registros de aplicativo → Novo registro</b>. Tipo de conta: só deste diretório.
                URI de redirecionamento (Web): <code className="break-all text-foreground">{callback}</code>. Depois, em
                <b> Certificados e segredos</b>, crie um segredo do cliente. A Microsoft só aceita <b>https</b> (exceto localhost).</>
            ) : (
              <>Cadastre um cliente confidencial no provedor com a URI de redirecionamento <code className="break-all text-foreground">{callback}</code>.</>
            )}
          </div>

          {ms ? (
            <Campo id="tenant" label="ID do diretório (tenant)" dica="Visão geral do registro do app: “ID do diretório (locatário)”.">
              <Input id="tenant" value={f.tenant} onChange={(e) => setF({ ...f, tenant: e.target.value })} placeholder="00000000-0000-0000-0000-000000000000" required />
            </Campo>
          ) : (
            <Campo id="issuer" label="URL do emissor (issuer)" dica="Ex.: https://accounts.google.com ou https://sso.empresa.com/realms/ti">
              <Input id="issuer" value={f.issuer} onChange={(e) => setF({ ...f, issuer: e.target.value })} required />
            </Campo>
          )}
          <Campo id="client_id" label={ms ? "ID do aplicativo (cliente)" : "Client ID"}>
            <Input id="client_id" value={f.client_id} onChange={(e) => setF({ ...f, client_id: e.target.value })} required />
          </Campo>
          <Campo id="client_secret" label="Segredo do cliente" dica="Fica criptografado no banco e nunca volta para a tela.">
            <Senha id="client_secret" value={f.client_secret} onChange={(e) => setF({ ...f, client_secret: e.target.value })}
              placeholder={cfg?.configurado ? "•••••• (deixe vazio para manter o atual)" : ""} required={!cfg?.configurado} />
          </Campo>
          <Campo id="permitidos" label="Quem pode entrar" dica="E-mails e/ou domínios separados por vírgula. Ex.: empresa.com.br, consultor@gmail.com">
            <Input id="permitidos" value={f.permitidos} onChange={(e) => setF({ ...f, permitidos: e.target.value })} required />
          </Campo>
          <div className="grid gap-4 sm:grid-cols-2">
            <Campo id="url_publica" label="URL pública (opcional)" dica="Endereço https pelo qual o app é acessado.">
              <Input id="url_publica" value={f.url_publica} onChange={(e) => setF({ ...f, url_publica: e.target.value })} placeholder={origem} />
            </Campo>
            <Campo id="nome_botao" label="Texto do botão (opcional)">
              <Input id="nome_botao" value={f.nome_botao} onChange={(e) => setF({ ...f, nome_botao: e.target.value })} placeholder="Microsoft 365" />
            </Campo>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={f.ativo} onChange={(e) => setF({ ...f, ativo: e.target.checked })} /> Mostrar o botão na tela de login
          </label>

          {msg && <p className={`break-words text-sm ${msg.ok ? "text-status-ok" : "text-status-critico"}`}>{msg.texto}</p>}
          <div className="flex gap-2">
            <Button type="submit" disabled={ocupado}>
              {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} Salvar
            </Button>
            {cfg?.configurado && (
              <Button type="button" variant="ghost" onClick={remover}>
                <Trash2 className="h-4 w-4" /> Remover
              </Button>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

export function CardSenha() {
  const sairTodos = async () => {
    await api("/auth/sair-todos", { method: "POST" });
    window.location.href = "/login";
  };
  const [f, setF] = useState({ atual: "", nova: "", confirma: "" });
  const [msg, setMsg] = useState<{ ok: boolean; texto: string } | null>(null);
  const trocar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (f.nova !== f.confirma) return setMsg({ ok: false, texto: "As senhas novas não conferem." });
    try {
      await api("/auth/senha", { method: "POST", body: JSON.stringify({ atual: f.atual, nova: f.nova }) });
      setF({ atual: "", nova: "", confirma: "" });
      setMsg({ ok: true, texto: "Senha alterada." });
    } catch (e) {
      setMsg({ ok: false, texto: (e as Error).message });
    }
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Minha senha</CardTitle>
        <CardDescription>Só para o login por e-mail e senha. Mínimo de 12 caracteres; trocar a senha encerra as outras sessões.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={trocar} className="grid gap-4 sm:grid-cols-3">
          <Campo id="atual" label="Senha atual"><Senha id="atual" autoComplete="current-password" value={f.atual} onChange={(e) => setF({ ...f, atual: e.target.value })} required /></Campo>
          <Campo id="nova" label="Nova senha"><Senha id="nova" autoComplete="new-password" minLength={12} value={f.nova} onChange={(e) => setF({ ...f, nova: e.target.value })} required /></Campo>
          <Campo id="confirma2" label="Confirme"><Senha id="confirma2" autoComplete="new-password" minLength={12} value={f.confirma} onChange={(e) => setF({ ...f, confirma: e.target.value })} required /></Campo>
          <div className="flex items-center gap-3 sm:col-span-3">
            <Button type="submit"><KeyRound className="h-4 w-4" /> Trocar senha</Button>
            <Button type="button" variant="outline" onClick={sairTodos}>Sair de todos os dispositivos</Button>
            {msg && <p className={`text-sm ${msg.ok ? "text-status-ok" : "text-status-critico"}`}>{msg.texto}</p>}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
