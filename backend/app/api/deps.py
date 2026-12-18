from fastapi import HTTPException, Request

from app.core.models import Sessao


def sessao_atual(request: Request) -> Sessao:
    s = getattr(request.state, "sessao", None)
    if not s:
        raise HTTPException(401, "faça login")
    return s


def exige_admin(request: Request) -> Sessao:
    s = sessao_atual(request)
    if s.papel not in ("admin", "dono"):
        raise HTTPException(403, "só o administrador da empresa pode fazer isso")
    return s
