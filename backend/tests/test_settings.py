"""Config do Zabbix pela interface: testa antes de salvar, token nunca volta, status registrado."""
from fastapi.testclient import TestClient

from app.api.routes import settings as rotas
from app.core import scheduler
from app.main import app

api = TestClient(app)


class FakeZabbix:
    def __init__(self, url, token, verificar_ssl=True):
        if token != "bom":
            raise RuntimeError("token inválido")
        self.url = url

    def testar(self):
        return "7.0.0"

    def eventos(self, desde=None, ids=None):
        return []

    def itens_agente(self):
        return []


def test_config_zabbix_pela_interface(monkeypatch):
    monkeypatch.setattr(rotas, "ZabbixClient", FakeZabbix)
    monkeypatch.setattr(scheduler, "ZabbixClient", FakeZabbix)

    assert api.get("/api/settings/zabbix").json()["configurado"] is False
    assert api.put("/api/settings/zabbix", json={"url": "zbx.local", "token": "ruim"}).status_code == 400
    assert api.put("/api/settings/zabbix", json={"url": "zbx.local"}).status_code == 400  # sem token

    r = api.put("/api/settings/zabbix", json={"url": "zbx.local", "token": "bom"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["versao"] == "7.0.0" and body["origem"] == "interface"
    assert body["url"] == "https://zbx.local" and "token" not in body
    assert body["status"]["ultimo_erro"] is None and body["status"]["ultima_sincronizacao"]

    # editar sem reenviar o token mantém o salvo
    assert api.put("/api/settings/zabbix", json={"url": "zbx2.local", "verificar_ssl": False}).status_code == 200
    assert api.post("/api/settings/zabbix/sync").status_code == 200

    assert api.delete("/api/settings/zabbix").status_code == 204
    assert api.get("/api/settings/zabbix").json()["configurado"] is False
