"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, MailCheck, UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import { Logo } from "@/components/logo";
import { BotaoGoogle, Ou } from "@/components/google";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Senha } from "@/components/ui/senha";

export default function CadastroPage() {
  const [google, setGoogle] = useState(false);
  const [form, setForm] = useState({ empresa: "", email: "", senha: "", confirma: "" });
  const [erro, setErro] = useState<string | null>(null);
  const [enviado, setEnviado] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    api<{ google: boolean }>("/auth/estado").then((e) => setGoogle(e.google)).catch(() => {});
  }, []);

  const cadastrar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.senha !== form.confirma) return setErro("As senhas não conferem.");
    setOcupado(true);
    setErro(null);
    try {
      const r = await api<{ mensagem: string }>("/cadastro", {
        method: "POST",
        body: JSON.stringify({ empresa: form.empresa, email: form.email, senha: form.senha }),
      });
      setEnviado(r.mensagem);
    } catch (e) {
      setErro((e as Error).message);
    } finally {
      setOcupado(false);
    }
  };

  return (
    <div className="flex min-h-[80vh] items-center justify-center">
      <Card className="w-full max-w-sm">
        <CardHeader className="items-center text-center">
          <Logo className="mb-2 h-14 w-14" />
          <CardTitle>Teste o Optsentinel por 30 dias</CardTitle>
          <CardDescription>Sem cartão de crédito. Tudo liberado durante o teste.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {enviado ? (
            <div className="space-y-3 text-center">
              <MailCheck className="mx-auto h-10 w-10 text-status-ok" />
              <p className="text-sm">{enviado}</p>
              <p className="text-xs text-muted-foreground">Não chegou? Olhe a caixa de spam.</p>
            </div>
          ) : (
            <>
              {google && (
                <>
                  <BotaoGoogle texto="Cadastrar com Google" />
                  <Ou />
                </>
              )}
              <form onSubmit={cadastrar} className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="empresa">Empresa</Label>
                  <Input id="empresa" autoComplete="organization" minLength={2} value={form.empresa} onChange={(e) => setForm({ ...form, empresa: e.target.value })} required autoFocus />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="email">E-mail</Label>
                  <Input id="email" type="email" autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="senha">Senha</Label>
                  <Senha id="senha" autoComplete="new-password" minLength={12} value={form.senha} onChange={(e) => setForm({ ...form, senha: e.target.value })} required />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="confirma">Confirme a senha</Label>
                  <Senha id="confirma" autoComplete="new-password" minLength={12} value={form.confirma} onChange={(e) => setForm({ ...form, confirma: e.target.value })} required />
                  <p className="text-xs text-muted-foreground">Mínimo de 12 caracteres.</p>
                </div>
                {erro && <p className="break-words text-sm text-status-critico">{erro}</p>}
                <Button type="submit" className="w-full" disabled={ocupado}>
                  {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}
                  Criar conta
                </Button>
              </form>
            </>
          )}
          <p className="text-center text-sm text-muted-foreground">
            Já tem conta?{" "}
            <Link href="/login" className="font-medium text-foreground underline-offset-4 hover:underline">Entrar</Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
