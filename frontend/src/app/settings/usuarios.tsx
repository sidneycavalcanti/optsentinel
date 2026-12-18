"use client";
import { useCallback, useEffect, useState } from "react";
import { Send, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Usuario = { id: number; email: string; nome: string | null; papel: "admin" | "leitura"; google: boolean };
type Msg = { ok: boolean; texto: string } | null;

const SELECT = "h-9 rounded-md border border-input bg-background px-2 text-sm";

export function CardUsuarios({ euEmail }: { euEmail: string | null }) {
  const [lista, setLista] = useState<Usuario[]>([]);
  const [conv, setConv] = useState({ email: "", papel: "leitura" });
  const [remover, setRemover] = useState<number | null>(null); // 2º clique confirma (sem confirm() do navegador)
  const [msg, setMsg] = useState<Msg>(null);

  const carregar = useCallback(() => api<Usuario[]>("/usuarios").then(setLista).catch((e) => setMsg({ ok: false, texto: e.message })), []);
  useEffect(() => {
    carregar();
  }, [carregar]);

  const agir = async (fn: () => Promise<unknown>, ok: string) => {
    setMsg(null);
    try {
      await fn();
      setMsg({ ok: true, texto: ok });
      carregar();
    } catch (e) {
      setMsg({ ok: false, texto: (e as Error).message });
    }
  };

  const convidar = (e: React.FormEvent) => {
    e.preventDefault();
    agir(() => api("/usuarios/convites", { method: "POST", body: JSON.stringify(conv) }), `Convite enviado para ${conv.email}.`)
      .then(() => setConv({ email: "", papel: "leitura" }));
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Usuários</CardTitle>
        <CardDescription>Quem acessa a sua empresa. Leitura vê tudo, mas não altera nada.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <ul className="divide-y divide-border rounded-md border border-border">
          {lista.map((u) => (
            <li key={u.id} className="flex flex-wrap items-center gap-3 px-3 py-2 text-sm">
              <span className="min-w-0 flex-1 truncate">
                {u.email}
                {u.google && <span className="ml-2 rounded border border-border px-1.5 text-xs text-muted-foreground">Google</span>}
              </span>
              {u.email === euEmail ? (
                <span className="text-xs text-muted-foreground">{u.papel} (você)</span>
              ) : (
                <>
                  <select
                    aria-label={`Papel de ${u.email}`}
                    className={SELECT}
                    value={u.papel}
                    onChange={(e) => agir(() => api(`/usuarios/${u.id}`, { method: "PATCH", body: JSON.stringify({ papel: e.target.value }) }), "Papel alterado.")}
                  >
                    <option value="admin">admin</option>
                    <option value="leitura">leitura</option>
                  </select>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      remover === u.id
                        ? agir(() => api(`/usuarios/${u.id}`, { method: "DELETE" }), "Usuário removido.").then(() => setRemover(null))
                        : setRemover(u.id)
                    }
                  >
                    <Trash2 className="h-4 w-4" />
                    {remover === u.id ? "Clique de novo para remover" : "Remover"}
                  </Button>
                </>
              )}
            </li>
          ))}
        </ul>
        <form onSubmit={convidar} className="flex flex-wrap items-end gap-3">
          <div className="min-w-[220px] flex-1 space-y-1.5">
            <Label htmlFor="conv-email">Convidar por e-mail</Label>
            <Input id="conv-email" type="email" value={conv.email} onChange={(e) => setConv({ ...conv, email: e.target.value })} required />
          </div>
          <select aria-label="Papel do convidado" className={SELECT} value={conv.papel} onChange={(e) => setConv({ ...conv, papel: e.target.value })}>
            <option value="leitura">leitura</option>
            <option value="admin">admin</option>
          </select>
          <Button type="submit"><Send className="h-4 w-4" /> Convidar</Button>
        </form>
        {msg && <p className={`text-sm ${msg.ok ? "text-status-ok" : "text-status-critico"}`}>{msg.texto}</p>}
      </CardContent>
    </Card>
  );
}
