"""IA: formato das chamadas (OpenAI-compatível e Anthropic), contexto do ambiente no chat e análise automática."""
import httpx
from fastapi.testclient import TestClient

from app.ai import llm
from app.core.crypto import encrypt_json
from app.core.db import SessionLocal
from app.core.models import Host, HypervisorConnection, Incident, VirtualMachine, agora
from app.main import app

api = TestClient(app)


def test_formatos_de_api(monkeypatch):
    enviado = {}

    def post(url, headers, json, **kw):
        enviado.update(url=url, headers=headers, json=json)
        if "anthropic" in url:
            return httpx.Response(200, json={"content": [{"type": "text", "text": "oi"}]}, request=httpx.Request("POST", url))
        return httpx.Response(200, json={"choices": [{"message": {"content": "olá"}}]}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    msgs = [{"role": "user", "content": "x"}]
    assert llm.completar({"tipo": "openai", "base_url": "http://litellm:4000/v1/", "api_key": "k", "modelo": "auto"}, "S", msgs) == "olá"
    assert enviado["url"] == "http://litellm:4000/v1/chat/completions" and enviado["headers"]["Authorization"] == "Bearer k"
    assert enviado["json"]["messages"][0] == {"role": "system", "content": "S"}
    assert llm.completar({"tipo": "anthropic", "api_key": "a", "modelo": "claude"}, "S", msgs) == "oi"
    assert enviado["url"] == "https://api.anthropic.com/v1/messages" and enviado["headers"]["x-api-key"] == "a"
    assert enviado["json"]["system"] == "S" and enviado["json"]["messages"] == msgs


def test_chat_e_analise_com_contexto(monkeypatch):
    with SessionLocal() as db:
        conn = HypervisorConnection(tipo="proxmox", nome="pve-ia", host="pve", porta=8006,
                                    credenciais_criptografadas=encrypt_json({"usuario": "u", "senha": "p"}))
        db.add(conn)
        db.flush()
        host = Host(connection_id=conn.id, external_id="ia-host", nome="ia-host", status="online", cpu_cores=4, ram_total_gb=16)
        db.add(host)
        db.flush()
        vm = VirtualMachine(connection_id=conn.id, host_id=host.id, external_id="qemu/77", nome="srv-banco",
                            vcpu=4, ram_gb=8, status="ligada")
        db.add(vm)
        db.flush()
        db.add(Incident(origem="zabbix", alvo="srv-banco", vm_id=vm.id, severidade="critico",
                        titulo="Disco quase cheio", aberto_em=agora()))
        db.commit()

    assert api.post("/api/ia/chat", json={"mensagens": [{"role": "user", "content": "oi"}]}).status_code == 400  # sem IA

    recebido = []
    monkeypatch.setattr(llm, "completar", lambda cfg, system, msgs, **kw: recebido.append((system, msgs)) or "resposta")
    r = api.put("/api/ia/config", json={"tipo": "openai", "base_url": "http://litellm:4000/v1", "api_key": "segredo", "modelo": "auto"})
    assert r.status_code == 200 and "segredo" not in r.text and r.json()["tem_chave"]

    r = api.post("/api/ia/chat", json={"mensagens": [{"role": "user", "content": "Analise a VM SRV-BANCO"}]})
    assert r.json() == {"resposta": "resposta"}
    system = recebido[-1][0]
    assert "srv-banco" in system and "Detalhe da VM srv-banco" in system and "Disco quase cheio" in system

    a = api.post("/api/ia/analise").json()
    assert a["texto"] == "resposta" and a["modelo"] == "auto" and a["erro"] is None
    assert "Sugestões de melhoria" in recebido[-1][1][0]["content"]
