import { NextResponse, type NextRequest } from "next/server";

const SEGUROS = new Set(["GET", "HEAD", "OPTIONS"]);
const PUBLICAS = ["/login", "/cadastro", "/confirmar", "/convite"];

export function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;

  // CSRF: escrita na API só da própria origem. Outro site (inclusive outra porta deste IP) é recusado.
  // Sem Origin (Zabbix chamando o webhook, curl) passa: lá vale o token / a sessão + o header x-csrf-token.
  if (pathname.startsWith("/api")) {
    const origem = req.headers.get("origin");
    if (!SEGUROS.has(req.method) && origem && new URL(origem).host !== req.headers.get("host")) {
      return NextResponse.json({ detail: "origem não permitida" }, { status: 403 });
    }
    return;
  }

  // Sem cookie de sessão -> tela de login. Quem valida a sessão de verdade é o backend (401 em /api).
  const logado = req.cookies.has("__Host-os_sessao") || req.cookies.has("os_sessao");
  if (!logado && !PUBLICAS.some((p) => pathname === p || pathname.startsWith(p + "/"))) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    return NextResponse.redirect(url);
  }

  // CSP estrita: scripts só com o nonce desta resposta (o Next aplica o nonce sozinho nos scripts dele).
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV !== "production";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'", // estilos inline do Recharts; CSS não executa código
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self' https://accounts.google.com https://login.microsoftonline.com",
    "object-src 'none'",
  ].join("; ");
  const headers = new Headers(req.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp);
  const res = NextResponse.next({ request: { headers } });
  res.headers.set("Content-Security-Policy", csp);
  return res;
}

export const config = { matcher: ["/((?!_next|icon|favicon).*)"] };
