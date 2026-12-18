"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, LogIn } from "lucide-react";
import { api } from "@/lib/api";
import { Logo } from "@/components/logo";
import { BotaoGoogle, Ou } from "@/components/google";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Senha } from "@/components/ui/senha";

type Estado = { logado: boolean; google: boolean; sso: { ativo: boolean; nome: string } };

export default function LoginPage() {
  const [estado, setEstado] = useState<Estado | null>(null);
  const [empresa, setEmpresa] = useState<string | null>(null);
  const [form, setForm] = useState({ email: "", senha: "" });
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    setErro(q.get("erro"));
    const emp = q.get("empresa");
    setEmpresa(emp);
    api<Estado>("/auth/estado" + (emp ? `?empresa=${encodeURIComponent(emp)}` : ""))
      .then((e) => (e.logado ? (window.location.href = "/dashboard") : setEstado(e)))
      .catch((e) => setErro(e.message));
  }, []);

  const entrar = async (e: React.FormEvent) => {
    e.preventDefault();
    setOcupado(true);
    setErro(null);
    try {
      await api("/auth/login", { method: "POST", body: JSON.stringify(form) });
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
          <CardDescription>Entre para acessar o painel da sua empresa.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {estado?.google && <BotaoGoogle texto="Entrar com Google" />}
          {estado?.sso.ativo && empresa && (
            <a href={`/api/auth/sso/login?empresa=${encodeURIComponent(empresa)}`} className={buttonVariants({ variant: "outline", className: "w-full" })}>
              <svg viewBox="0 0 21 21" className="h-4 w-4" aria-hidden>
                <path fill="#f25022" d="M1 1h9v9H1z" /><path fill="#7fba00" d="M11 1h9v9h-9z" />
                <path fill="#00a4ef" d="M1 11h9v9H1z" /><path fill="#ffb900" d="M11 11h9v9h-9z" />
              </svg>
              Entrar com {estado.sso.nome}
            </a>
          )}
          {(estado?.google || (estado?.sso.ativo && empresa)) && <Ou />}
          <form onSubmit={entrar} className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="email">E-mail</Label>
              <Input id="email" inputMode="email" autoComplete="username" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required autoFocus />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="senha">Senha</Label>
              <Senha id="senha" autoComplete="current-password" value={form.senha} onChange={(e) => setForm({ ...form, senha: e.target.value })} required />
            </div>
            {erro && <p className="break-words text-sm text-status-critico">{erro}</p>}
            <Button type="submit" className="w-full" disabled={ocupado || !estado}>
              {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}
              Entrar
            </Button>
          </form>
          <p className="text-center text-sm text-muted-foreground">
            Não tem conta?{" "}
            <Link href="/cadastro" className="font-medium text-foreground underline-offset-4 hover:underline">
              Teste grátis por 30 dias
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
