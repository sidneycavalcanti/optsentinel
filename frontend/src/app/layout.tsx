import type { Metadata } from "next";
import { Nav } from "@/components/nav";
import "./globals.css";

// CSP com nonce (src/proxy.ts) exige renderizar a cada pedido.
export const dynamic = "force-dynamic";

export const metadata: Metadata = { title: "Optsentinel" };

// Tema escuro por padrão; alternância para claro entra em /settings (Fase 3).
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR" className="dark">
      <body>
        <Nav />
        <main className="mx-auto max-w-[1800px] px-4 py-6 sm:px-6">{children}</main>
      </body>
    </html>
  );
}
