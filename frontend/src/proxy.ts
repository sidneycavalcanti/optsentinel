import { NextResponse, type NextRequest } from "next/server";

const SEGUROS = new Set(["GET", "HEAD", "OPTIONS"]);

export function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;

  // CSRF: escrita na API só da própria origem. Outro site (inclusive outra porta deste IP) é recusado.
  // Sem Origin (Zabbix chamando o webhook, curl) passa: lá vale o token / a sessão.
  if (pathname.startsWith("/api")) {
    const origem = req.headers.get("origin");
    if (!SEGUROS.has(req.method) && origem && new URL(origem).host !== req.headers.get("host")) {
      return NextResponse.json({ detail: "origem não permitida" }, { status: 403 });
    }
    return;
  }

  // Sem cookie de sessão -> tela de login. Quem valida a sessão de verdade é o backend (401 em /api).
  if (!req.cookies.has("os_sessao") && !pathname.startsWith("/login")) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    return NextResponse.redirect(url);
  }
}

export const config = { matcher: ["/((?!_next|icon|favicon).*)"] };
