"use client";
import { useEffect, useState } from "react";
import { Loader2, UserCheck } from "lucide-react";
import { api } from "@/lib/api";
import { Logo } from "@/components/logo";
import { BotaoGoogle, Ou } from "@/components/google";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Senha } from "@/components/ui/senha";

type Convite = { empresa: string; email: string };

export default function ConvitePage() {
  const [token, setToken] = useState("");
  const [convite, setConvite] = useState<Convite | null>(null);
  const [form, setForm] = useState({ nome: "", senha: "", confirma: "" });
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  useEffect(() => {
    const t = new URLSearchParams(window.location.search).get("token") ?? "";
    setToken(t);
    api<Convite>(`/cadastro/convite?token=${encodeURIComponent(t)}`).then(setConvite).catch((e) => setErro(e.message));
  }, []);

  const aceitar = async (e: React.FormEvent) => {
    e.preventDefault();
    if (form.senha !== form.confirma) return setErro("As senhas não conferem.");
    setOcupado(true);
    setErro(null);
    try {
      await api("/cadastro/convite", { method: "POST", body: JSON.stringify({ token, nome: form.nome || null, senha: form.senha }) });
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
          <CardTitle>Convite</CardTitle>
          <CardDescription>
            {convite ? (
              <>Você foi convidado para <strong className="text-foreground">{convite.empresa}</strong> ({convite.email}).</>
            ) : (
              "Carregando o convite…"
            )}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {convite && (
            <>
              <BotaoGoogle texto="Aceitar com Google" convite={token} />
              <Ou />
              <form onSubmit={aceitar} className="space-y-3">
                <div className="space-y-1.5">
                  <Label htmlFor="nome">Seu nome</Label>
                  <Input id="nome" autoComplete="name" value={form.nome} onChange={(e) => setForm({ ...form, nome: e.target.value })} />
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
                <Button type="submit" className="w-full" disabled={ocupado}>
                  {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserCheck className="h-4 w-4" />}
                  Aceitar convite
                </Button>
              </form>
            </>
          )}
          {erro && <p className="break-words text-sm text-status-critico">{erro}</p>}
        </CardContent>
      </Card>
    </div>
  );
}
