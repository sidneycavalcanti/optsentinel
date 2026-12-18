"""Configuração do provedor de IA, análise automática do ambiente e chat."""
import contextvars
import threading

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai import llm
from app.ai.assistente import conversar, gerar_analise
from app.core.app_settings import apagar, gravar, ler
from app.core.db import SessionLocal, get_db

router = APIRouter()


class IAIn(BaseModel):
    tipo: str = Field(pattern="^(openai|anthropic)$")  # openai = qualquer API compatível (LiteLLM, Ollama...)
    base_url: str | None = None  # vazio no anthropic = api.anthropic.com
    api_key: str | None = None  # vazio = mantém a salva
    modelo: str = Field(min_length=1)
    verificar_ssl: bool = True
    ativo: bool = True


def _cfg(body: IAIn, db: Session) -> dict:
    atual = ler(db, "ia") or {}
    cfg = body.model_dump()
    cfg["base_url"] = (body.base_url or "").strip().rstrip("/") or None
    cfg["api_key"] = (body.api_key or "").strip() or atual.get("api_key")
    if body.tipo == "openai" and not cfg["base_url"]:
        raise HTTPException(400, "informe a URL da API (ex.: http://litellm:4000/v1)")
    return cfg


def _out(cfg: dict | None) -> dict:
    cfg = cfg or {}
    return {"configurado": bool(cfg), "tem_chave": bool(cfg.get("api_key")),
            **{k: cfg.get(k) for k in ("tipo", "base_url", "modelo", "verificar_ssl", "ativo")}}


def _analisar_em_segundo_plano():
    def rodar():
        with SessionLocal() as db:
            gerar_analise(db)
    ctx = contextvars.copy_context()  # leva a empresa atual para a thread
    threading.Thread(target=ctx.run, args=(rodar,), daemon=True).start()


@router.get("/config")
def get_config(db: Session = Depends(get_db)):
    return _out(ler(db, "ia"))


@router.post("/modelos")
def listar_modelos(body: IAIn, db: Session = Depends(get_db)):
    try:
        return llm.modelos(_cfg(body, db))
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"não consegui listar os modelos: {e}")


@router.put("/config")
def put_config(body: IAIn, db: Session = Depends(get_db)):
    cfg = _cfg(body, db)
    try:
        llm.completar(cfg, "Responda só: ok", [{"role": "user", "content": "teste"}], max_tokens=20)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"falha ao chamar o modelo: {e}")
    gravar(db, "ia", cfg)
    if cfg["ativo"]:
        _analisar_em_segundo_plano()  # ao integrar, já analisa o ambiente
    return _out(cfg)


@router.delete("/config", status_code=204)
def delete_config(db: Session = Depends(get_db)):
    apagar(db, "ia")


@router.get("/analise")
def get_analise(db: Session = Depends(get_db)):
    return ler(db, "ia_analise") or {}


@router.post("/analise")
def nova_analise(db: Session = Depends(get_db)):
    try:
        return gerar_analise(db)
    except RuntimeError as e:
        raise HTTPException(400, str(e))


class Mensagem(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=20000)


class ChatIn(BaseModel):
    mensagens: list[Mensagem] = Field(min_length=1)


@router.post("/chat")
def chat(body: ChatIn, db: Session = Depends(get_db)):
    try:
        return {"resposta": conversar(db, [m.model_dump() for m in body.mensagens])}
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"falha ao chamar a IA: {e}")
