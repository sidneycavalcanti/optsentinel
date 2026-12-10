import { AlertTriangle, CheckCircle2, CircleSlash, XOctagon } from "lucide-react";
import type { Saude } from "@/lib/api";
import { cn } from "@/lib/utils";

// Único mapa de status do app: cor + ícone + rótulo (nunca só cor).
// Classes escritas por extenso para o Tailwind encontrá-las (nada de `bg-status-${x}`).
export const STATUS = {
  critico: { label: "Crítico", icon: XOctagon, text: "text-status-critico", bg: "bg-status-critico", borderL: "border-l-status-critico" },
  atencao: { label: "Atenção", icon: AlertTriangle, text: "text-status-atencao", bg: "bg-status-atencao", borderL: "border-l-status-atencao" },
  ok: { label: "Saudável", icon: CheckCircle2, text: "text-status-ok", bg: "bg-status-ok", borderL: "border-l-status-ok" },
  sem_dados: { label: "Sem dados", icon: CircleSlash, text: "text-status-sem_dados", bg: "bg-status-sem_dados", borderL: "border-l-status-sem_dados" },
} satisfies Record<Saude, unknown>;

export function StatusBadge({ saude, className }: { saude: Saude; className?: string }) {
  const s = STATUS[saude];
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xs font-medium", s.text, className)}>
      <s.icon className="h-3.5 w-3.5" aria-hidden />
      {s.label}
    </span>
  );
}

/** Barra de uso 0–100% colorida pelo mesmo limiar do backend (75 atenção / 90 crítico). */
export function UsageBar({ label, value }: { label: string; value?: number }) {
  const saude: Saude = value == null ? "sem_dados" : value >= 90 ? "critico" : value >= 75 ? "atencao" : "ok";
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-medium">{value == null ? "—" : `${value.toFixed(0)}%`}</span>
      </div>
      <div className="h-1.5 rounded-full bg-muted">
        <div
          className={cn("h-full rounded-full", STATUS[saude].bg)}
          style={{ width: `${Math.min(value ?? 0, 100)}%` }}
        />
      </div>
    </div>
  );
}

/** Severidade de incidente usa as mesmas cores de status (info = cinza). */
export const SEVERIDADE = {
  critico: { ...STATUS.critico, label: "Crítico", cssVar: "status-critico" },
  atencao: { ...STATUS.atencao, label: "Atenção", cssVar: "status-atencao" },
  info: { ...STATUS.sem_dados, label: "Info", cssVar: "status-sem-dados" },
} as const;
