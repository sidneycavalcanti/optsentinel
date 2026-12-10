"""Recomendações acionáveis: lista, gera, aprova (executa no hypervisor) e rejeita."""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.core import auth
from app.core.db import get_db
from app.core.models import Host, Recommendation, VirtualMachine
from app.core.recomendacoes import aprovar, rejeitar, sincronizar

router = APIRouter()
ORDEM = case({"pendente": 0, "bloqueada": 1, "aprovada": 2, "aguardando_reinicio": 3, "falhou": 4}, value=Recommendation.status, else_=5)
RISCO = case({"alto": 0, "medio": 1}, value=Recommendation.nivel_risco, else_=2)


def _out(r: Recommendation, vm: str, host: str) -> dict:
    campos = ("id", "vm_id", "acao", "justificativa", "confianca", "status", "impacto_resumo", "nivel_risco",
              "requer_reboot", "aprovado_por", "aprovado_em", "aplicado_em", "criado_em", "vcpu_antes",
              "ram_antes_gb", "vcpu_novo", "ram_nova_gb", "erro")
    return {**{c: getattr(r, c) for c in campos}, "vm": vm, "host": host}


def _quem(request: Request) -> str:
    return (auth.verificar(request.cookies.get(auth.COOKIE)) or {}).get("u") or "usuário"


@router.get("")
def listar(vm_id: int | None = None, db: Session = Depends(get_db)):
    q = (select(Recommendation, VirtualMachine.nome, Host.nome)
         .join(VirtualMachine, VirtualMachine.id == Recommendation.vm_id).join(Host, Host.id == VirtualMachine.host_id)
         .order_by(ORDEM, RISCO, Recommendation.criado_em.desc()).limit(200))
    if vm_id:
        q = q.where(Recommendation.vm_id == vm_id)
    return [_out(*row) for row in db.execute(q)]


@router.post("/gerar")
def gerar(db: Session = Depends(get_db)):
    return {"abertas": sincronizar(db)}


def _acao(rec_id: int, request: Request, db: Session, fn):
    rec = db.get(Recommendation, rec_id)
    if not rec:
        raise HTTPException(404, "recomendação não encontrada")
    try:
        rec = fn(db, rec, _quem(request))
    except ValueError as e:
        raise HTTPException(409, str(e))
    vm = db.get(VirtualMachine, rec.vm_id)
    return _out(rec, vm.nome, db.get(Host, vm.host_id).nome)


@router.post("/{rec_id}/approve")
def approve(rec_id: int, request: Request, db: Session = Depends(get_db)):
    return _acao(rec_id, request, db, aprovar)


@router.post("/{rec_id}/reject")
def reject(rec_id: int, request: Request, db: Session = Depends(get_db)):
    return _acao(rec_id, request, db, rejeitar)
