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

    # Medição de dentro do SO (agente Zabbix). O hypervisor vê a RAM pelo lado do host (inclui cache de disco
    # da VM); o agente vê o uso real. Itens padrão dos templates "Linux/Windows by Zabbix agent".
    CHAVES = {"system.cpu.util": "cpu_pct_agente", "vm.memory.util": "ram_pct_agente"}

    def itens_agente(self) -> list[dict]:
        """[{itemid, tipo, alvos}] dos hosts que têm CPU/RAM pelo agente."""
        itens = self._call("item.get", {"output": ["itemid", "key_", "value_type"], "selectHosts": ["host", "name"],
                                        "templated": False, "monitored": True, "filter": {"key_": list(self.CHAVES)}})
        return [{"itemid": i["itemid"], "value_type": int(i["value_type"]), "tipo": self.CHAVES[i["key_"]],
                 "alvos": [x for h in i["hosts"] for x in (h["name"], h["host"])]} for i in itens]

    def historico(self, itemid: str, value_type: int, desde: datetime, balde_s: int = 300) -> list[tuple[datetime, float]]:
        """Média por balde de `balde_s`, só baldes já fechados (sem duplicar na próxima busca)."""
        pts = self._call("history.get", {"output": ["clock", "value"], "itemids": [itemid], "history": value_type,
                                         "time_from": int(desde.timestamp()), "sortfield": "clock"})
        fim = int(datetime.now(timezone.utc).timestamp()) // balde_s * balde_s
        somas: dict[int, list[float]] = {}
        for p in pts:
            b = int(p["clock"]) // balde_s * balde_s
            if b < fim:
                somas.setdefault(b, []).append(float(p["value"]))
        return [(datetime.fromtimestamp(b, timezone.utc), sum(v) / len(v)) for b, v in sorted(somas.items())]
