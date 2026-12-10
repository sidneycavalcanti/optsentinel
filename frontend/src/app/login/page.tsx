"use client";
import { useEffect, useState } from "react";
import { Loader2, LogIn } from "lucide-react";
import { api } from "@/lib/api";
import { Logo } from "@/components/logo";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Senha } from "@/components/ui/senha";

type Estado = { logado: boolean; precisa_configurar: boolean; sso: { ativo: boolean; nome: string } };

export default function LoginPage() {
  const [estado, setEstado] = useState<Estado | null>(null);
  const [form, setForm] = useState({ usuario: "", senha: "", confirma: "" });
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    setErro(new URLSearchParams(window.location.search).get("erro"));
    api<Estado>("/auth/estado")
      .then((e) => (e.logado ? (window.location.href = "/dashboard") : setEstado(e)))
      .catch((e) => setErro(e.message));
  }, []);

  const primeiro = estado?.precisa_configurar;
  const entrar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (primeiro && form.senha !== form.confirma) return setErro("As senhas não conferem.");
    setOcupado(true);
    setErro(null);
    try {
      await api(primeiro ? "/auth/setup" : "/auth/login", {
        method: "POST",
        body: JSON.stringify({ usuario: form.usuario, senha: form.senha }),
      });
      window.location.href = "/dashboard";
    } catch (e) {
      setErro((e as Error).message);
      setOcupado(false);
    }
  };

  return (
    <div className="flex min-h-[80vh] items-center justify-center">
      <Card className="w-full max-w-sm">
        <CardHeader className="items-center text-center">
          <Logo className="mb-2 h-14 w-14" />
          <CardTitle>Optsentinel</CardTitle>
          <CardDescription>
            {primeiro ? "Primeiro acesso: crie o usuário administrador." : "Entre para acessar o painel."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {estado?.sso.ativo && !primeiro && (
            <>
              <a href="/api/auth/sso/login" className={buttonVariants({ variant: "outline", className: "w-full" })}>
                  <svg viewBox="0 0 21 21" className="h-4 w-4" aria-hidden>
                    <path fill="#f25022" d="M1 1h9v9H1z" /><path fill="#7fba00" d="M11 1h9v9h-9z" />
                    <path fill="#00a4ef" d="M1 11h9v9H1z" /><path fill="#ffb900" d="M11 11h9v9h-9z" />
                  </svg>
                Entrar com {estado.sso.nome}
              </a>
              <div className="flex items-center gap-3 text-xs text-muted-foreground">
                <div className="h-px flex-1 bg-border" /> ou <div className="h-px flex-1 bg-border" />
              </div>
            </>
          )}
          <form onSubmit={entrar} className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="usuario">Usuário</Label>
              <Input id="usuario" autoComplete="username" value={form.usuario} onChange={(e) => setForm({ ...form, usuario: e.target.value })} required autoFocus />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="senha">Senha</Label>
              <Senha id="senha" autoComplete={primeiro ? "new-password" : "current-password"} value={form.senha} onChange={(e) => setForm({ ...form, senha: e.target.value })} minLength={8} required />
            </div>
            {primeiro && (
              <div className="space-y-1.5">
                <Label htmlFor="confirma">Confirme a senha</Label>
                <Senha id="confirma" autoComplete="new-password" value={form.confirma} onChange={(e) => setForm({ ...form, confirma: e.target.value })} minLength={8} required />
                <p className="text-xs text-muted-foreground">Mínimo de 8 caracteres.</p>
              </div>
            )}
            {erro && <p className="break-words text-sm text-status-critico">{erro}</p>}
            <Button type="submit" className="w-full" disabled={ocupado || !estado}>
              {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}
              {primeiro ? "Criar e entrar" : "Entrar"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
