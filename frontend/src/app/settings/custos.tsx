"use client";
import { useEffect, useState } from "react";
import { Loader2, Save } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

type Custos = { nucleo_ano: number; host_ano: number; moeda: string };

/** Custos usados para transformar hosts liberáveis em economia por ano (Capacidade e relatório). */
export function CardCustos() {
  const [f, setF] = useState<Custos>({ nucleo_ano: 0, host_ano: 0, moeda: "R$" });
  const [salvando, setSalvando] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    api<Custos>("/settings/custos").then(setF).catch(() => {});
  }, []);

  const salvar = async () => {
    setSalvando(true);
    try {
      setF(await api<Custos>("/settings/custos", { method: "PUT", body: JSON.stringify(f) }));
      setMsg("Salvo. A economia aparece em Capacidade e no Relatório.");
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setSalvando(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Custos (economia da consolidação)</CardTitle>
        <CardDescription>
          Licença por núcleo físico (vSphere, Windows Server Datacenter...) e custo fixo por host (energia, refrigeração, suporte, depreciação), por ano.
          Licença por núcleo só cai quando um host inteiro sai, por isso a economia é calculada por host liberado.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-[1fr_1fr_100px_auto] sm:items-end">
        <div className="space-y-1.5">
          <Label htmlFor="nucleo">Licença por núcleo / ano</Label>
          <Input id="nucleo" type="number" min={0} step="any" value={f.nucleo_ano} onChange={(e) => setF({ ...f, nucleo_ano: +e.target.value })} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="host">Custo fixo por host / ano</Label>
          <Input id="host" type="number" min={0} step="any" value={f.host_ano} onChange={(e) => setF({ ...f, host_ano: +e.target.value })} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="moeda">Moeda</Label>
          <Input id="moeda" maxLength={8} value={f.moeda} onChange={(e) => setF({ ...f, moeda: e.target.value })} />
        </div>
        <Button onClick={salvar} disabled={salvando}>
          {salvando ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />} Salvar
        </Button>
        {msg && <p className="text-sm text-muted-foreground sm:col-span-4">{msg}</p>}
      </CardContent>
    </Card>
  );
}
