import { NextResponse, type NextRequest } from "next/server";

// Sem cookie de sessão -> tela de login. Quem valida a sessão de verdade é o backend (401 em /api).
export function middleware(req: NextRequest) {
  if (!req.cookies.has("os_sessao")) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    return NextResponse.redirect(url);
  }
}

export const config = { matcher: ["/((?!login|api|_next|icon|favicon).*)"] };
