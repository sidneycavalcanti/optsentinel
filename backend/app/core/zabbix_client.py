"""Cliente mínimo da API JSON-RPC do Zabbix (só o que a ingestão de incidentes precisa)."""
from datetime import datetime, timezone

import httpx


class ZabbixClient:
    def __init__(self, url: str, token: str, verificar_ssl: bool = True):
        self.url = url if url.endswith(".php") else url.rstrip("/") + "/api_jsonrpc.php"
        self.token = token
        self.http = httpx.Client(verify=verificar_ssl, timeout=30)
        self._bearer: bool | None = None

    def _call(self, method: str, params: dict, auth: bool = True):
        body = {"jsonrpc": "2.0", "method": method, "params": params, "id": 1}
        headers = {}
        if auth:
            if self._bearer is None:  # 6.4+ usa header Bearer; versões antigas, "auth" no corpo (removido no 7.2)
                versao = tuple(int(x) for x in self._call("apiinfo.version", {}, auth=False).split(".")[:2])
                self._bearer = versao >= (6, 4)
            if self._bearer:
                headers["Authorization"] = f"Bearer {self.token}"
            else:
                body["auth"] = self.token
        r = self.http.post(self.url, json=body, headers=headers)
        r.raise_for_status()
        data = r.json()
        if "error" in data:
            raise RuntimeError(f"Zabbix {method}: {data['error'].get('data') or data['error'].get('message')}")
        return data["result"]

    def testar(self) -> str:
        """Valida URL e token; devolve a versão do Zabbix."""
        versao = self._call("apiinfo.version", {}, auth=False)
        self._call("host.get", {"output": ["hostid"], "limit": 1})  # falha se o token for inválido
        return versao

    def eventos(self, desde: datetime | None = None, ids: list[str] | None = None) -> list[dict]:
        """Eventos de problema (de triggers) já no formato de alerts_ingest.registrar."""
        params = {"output": ["eventid", "clock", "name", "severity", "r_eventid"],
                  "selectHosts": ["host", "name"], "source": 0, "object": 0, "value": 1, "sortfield": ["clock"]}
        if ids:
            params["eventids"] = ids
        else:
            params["time_from"] = int(desde.timestamp())
        evs = self._call("event.get", params)

        rids = [e["r_eventid"] for e in evs if e.get("r_eventid", "0") != "0"]
        recuperacao = {e["eventid"]: int(e["clock"])
                       for e in self._call("event.get", {"output": ["eventid", "clock"], "eventids": rids})} if rids else {}

        ts = lambda c: datetime.fromtimestamp(int(c), timezone.utc)  # noqa: E731
        return [{
            "external_id": e["eventid"],
            "alvos": [x for h in e.get("hosts", []) for x in (h["name"], h["host"])],
            "severidade": e["severity"],  # 0-5; normalizado em registrar()
            "titulo": e["name"],
            "aberto_em": ts(e["clock"]),
            "resolvido_em": ts(recuperacao[e["r_eventid"]]) if e.get("r_eventid") in recuperacao else None,
        } for e in evs]
