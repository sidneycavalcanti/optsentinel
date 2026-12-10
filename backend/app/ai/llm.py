"""Chamada ao modelo de IA. Dois formatos cobrem tudo:
- "openai": API compatível com OpenAI — LiteLLM, Ollama (/v1), Open WebUI (/api), OpenAI, OpenRouter, Groq...
- "anthropic": API da Anthropic (Claude) direto.
"""
import httpx

TIMEOUT = httpx.Timeout(180, connect=10)
ANTHROPIC = "https://api.anthropic.com/v1"


def _base(cfg: dict) -> str:
    return (cfg.get("base_url") or ANTHROPIC).rstrip("/")


def _headers(cfg: dict) -> dict:
    if cfg["tipo"] == "anthropic":
        return {"x-api-key": cfg.get("api_key") or "", "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {cfg['api_key']}"} if cfg.get("api_key") else {}


def modelos(cfg: dict) -> list[str]:
    r = httpx.get(_base(cfg) + "/models", headers=_headers(cfg), timeout=20, verify=cfg.get("verificar_ssl", True))
    r.raise_for_status()
    return sorted(m["id"] for m in r.json()["data"])


def completar(cfg: dict, system: str, mensagens: list[dict], max_tokens: int = 3000) -> str:
    """mensagens = [{"role": "user"|"assistant", "content": str}, ...] -> texto da resposta."""
    if cfg["tipo"] == "anthropic":
        r = httpx.post(_base(cfg) + "/messages", headers=_headers(cfg), timeout=TIMEOUT, json={
            "model": cfg["modelo"], "max_tokens": max_tokens, "system": system, "messages": mensagens})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])
    r = httpx.post(_base(cfg) + "/chat/completions", headers=_headers(cfg), timeout=TIMEOUT,
                   verify=cfg.get("verificar_ssl", True), json={
                       "model": cfg["modelo"], "max_tokens": max_tokens, "temperature": 0.2,
                       "messages": [{"role": "system", "content": system}, *mensagens]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"] or ""
