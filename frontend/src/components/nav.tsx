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

export function Nav() {
  const path = usePathname();
  const [usuario, setUsuario] = useState<string | null>(null);
  useEffect(() => {
    if (path !== "/login") api<{ usuario: string | null }>("/auth/estado").then((e) => setUsuario(e.usuario)).catch(() => {});
  }, [path]);
  if (path === "/login") return null;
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
          {usuario && <span className="hidden truncate sm:inline">{usuario}</span>}
          <button onClick={sair} className="flex items-center gap-1.5 rounded-md px-2 py-1.5 hover:bg-muted hover:text-foreground" title="Sair">
            <LogOut className="h-4 w-4" />
            <span className="hidden md:inline">Sair</span>
          </button>
        </div>
      </div>
    </header>
  );
}
