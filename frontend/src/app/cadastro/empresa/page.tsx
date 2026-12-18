"use client";
import { useState } from "react";
import { Building2, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { Logo } from "@/components/logo";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

/** Depois do Google: a conta ainda não existe, falta só o nome da empresa. */
export default function EmpresaPage() {
  const [empresa, setEmpresa] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const criar = async (e: React.FormEvent) => {
    e.preventDefault();
    setOcupado(true);
    setErro(null);
    try {
      await api("/cadastro/google", { method: "POST", body: JSON.stringify({ empresa }) });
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
          <CardTitle>Quase lá</CardTitle>
          <CardDescription>Qual é o nome da sua empresa?</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={criar} className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="empresa">Empresa</Label>
              <Input id="empresa" autoComplete="organization" minLength={2} value={empresa} onChange={(e) => setEmpresa(e.target.value)} required autoFocus />
            </div>
            {erro && (
              <p className="break-words text-sm text-status-critico">
                {erro} <a href="/api/auth/google/login" className="underline">Entrar com Google de novo</a>
              </p>
            )}
            <Button type="submit" className="w-full" disabled={ocupado}>
              {ocupado ? <Loader2 className="h-4 w-4 animate-spin" /> : <Building2 className="h-4 w-4" />}
              Começar o teste de 30 dias
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
