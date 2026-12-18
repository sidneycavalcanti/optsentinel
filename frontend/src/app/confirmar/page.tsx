"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { Logo } from "@/components/logo";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function ConfirmarPage() {
  const [erro, setErro] = useState<string | null>(null);
  const feito = useRef(false); // o token é de uso único: não chamar duas vezes (StrictMode roda o efeito 2x)

  useEffect(() => {
    if (feito.current) return;
    feito.current = true;
    const token = new URLSearchParams(window.location.search).get("token") ?? "";
    api("/cadastro/confirmar", { method: "POST", body: JSON.stringify({ token }) })
      .then(() => (window.location.href = "/dashboard"))
      .catch(() => setErro("Link inválido ou expirado."));
  }, []);

  return (
    <div className="flex min-h-[80vh] items-center justify-center">
      <Card className="w-full max-w-sm text-center">
        <CardHeader className="items-center">
          <Logo className="mb-2 h-14 w-14" />
          <CardTitle>{erro ? "Não deu certo" : "Confirmando seu e-mail…"}</CardTitle>
        </CardHeader>
        <CardContent>
          {erro ? (
            <p className="text-sm">
              {erro} <Link href="/login" className="underline">Ir para o login</Link>
            </p>
          ) : (
            <Loader2 className="mx-auto h-6 w-6 animate-spin text-muted-foreground" />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
