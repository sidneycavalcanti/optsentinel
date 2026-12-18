"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { FileText, Gauge, LayoutDashboard, LogOut, Server, Settings, Sparkles } from "lucide-react";
import { Logo } from "@/components/logo";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/capacidade", label: "Capacidade", icon: Gauge },
  { href: "/relatorio", label: "Relatório", icon: FileText },
  { href: "/chat", label: "Assistente", icon: Sparkles },
  { href: "/connections", label: "Conexões", icon: Server },
  { href: "/settings", label: "Configurações", icon: Settings },
];

const PUBLICAS = ["/login", "/cadastro", "/confirmar", "/convite"];
type Estado = { email: string | null; empresa: { nome: string; estado: string; trial_ate: string | null } | null };

export function Nav() {
  const path = usePathname();
  const publica = PUBLICAS.some((p) => path === p || path.startsWith(p + "/"));
  const [estado, setEstado] = useState<Estado | null>(null);
  useEffect(() => {
    if (!publica) api<Estado>("/auth/estado").then(setEstado).catch(() => {});
  }, [path, publica]);
  if (publica) return null;
  const trial = estado?.empresa?.estado === "trial" && estado.empresa.trial_ate
    ? Math.max(0, Math.ceil((new Date(estado.empresa.trial_ate).getTime() - Date.now()) / 86_400_000))
    : null;
  const sair = async () => {
    await api("/auth/logout", { method: "POST" });
    window.location.href = "/login";
  };
  return (
    <header className="sticky top-0 z-10 print:hidden border-b border-border bg-background/80 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-[1800px] items-center gap-6 px-4 sm:px-6">
        <Link href="/dashboard" className="flex items-center gap-2 font-semibold">
          <Logo />
          Optsentinel
        </Link>
        <nav className="flex gap-1">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              className={cn(
                "flex items-center gap-2 rounded-md px-3 py-1.5 text-sm text-muted-foreground hover:bg-muted hover:text-foreground",
                path.startsWith(l.href) && "bg-muted text-foreground",
              )}
            >
              <l.icon className="h-4 w-4" />
              {l.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-3 text-sm text-muted-foreground">
          {trial !== null && (
            <span className="whitespace-nowrap rounded-md border border-status-atencao/40 px-2 py-0.5 text-xs text-status-atencao" title="Período de teste">
              Teste: {trial} {trial === 1 ? "dia" : "dias"}
            </span>
          )}
          {estado?.empresa && <span className="hidden whitespace-nowrap font-medium text-foreground lg:inline">{estado.empresa.nome}</span>}
          {estado?.email && <span className="hidden truncate sm:inline">{estado.email}</span>}
          <button onClick={sair} className="flex items-center gap-1.5 rounded-md px-2 py-1.5 hover:bg-muted hover:text-foreground" title="Sair">
            <LogOut className="h-4 w-4" />
            <span className="hidden md:inline">Sair</span>
          </button>
        </div>
      </div>
    </header>
  );
}
