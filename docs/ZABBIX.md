# Integração com o Zabbix

Duas formas — podem ser usadas juntas, não duplicam (ambas usam o `eventid` do Zabbix como `id_externo`).

## 1. Pull pela API (mais simples, sem mexer em ações do Zabbix)

1. No Zabbix: *Usuários → API tokens → Criar* (Zabbix 5.4+). Um usuário com permissão de leitura nos hosts basta.
2. No Optsentinel: **Configurações → Zabbix**, cole a URL e o token e clique em *Testar e salvar*
   (o token fica criptografado no banco). Alternativa sem interface: `ZABBIX_URL`/`ZABBIX_TOKEN` em `infra/.env`
   + `docker compose up -d backend` — o que for salvo na interface tem prioridade sobre o `.env`.
3. A cada `METRICS_POLL_INTERVAL_MINUTES` o Optsentinel puxa problemas novos
   (na primeira vez, últimos 7 dias) e marca como resolvidos os que se recuperaram.

## 2. Webhook (tempo real)

1. Em `infra/.env`, defina `WEBHOOK_TOKEN` e recrie o backend.
2. No Zabbix: *Alertas → Tipos de mídia → Criar*, tipo **Webhook**, com os parâmetros:

   | Nome | Valor |
   |---|---|
   | url | `http://<optsentinel>:8000/api/incidents/webhook` |
   | token | o mesmo `WEBHOOK_TOKEN` |
   | host | `{HOST.NAME}` |
   | severity | `{EVENT.SEVERITY}` |
   | title | `{EVENT.NAME}` |
   | message | `{ALERT.MESSAGE}` |
   | event_id | `{EVENT.ID}` |
   | event_value | `{EVENT.VALUE}` |

   Script:
   ```js
   var p = JSON.parse(value);
   var req = new HttpRequest();
   req.addHeader('Content-Type: application/json');
   req.addHeader('X-Webhook-Token: ' + p.token);
   var resp = req.post(p.url, JSON.stringify({
     vm: p.host, severidade: p.severity, titulo: p.title, descricao: p.message,
     origem: 'zabbix', id_externo: p.event_id, resolvido: p.event_value === '0'
   }));
   if (req.getStatus() >= 300) throw 'Optsentinel HTTP ' + req.getStatus() + ': ' + resp;
   return 'OK';
   ```
3. Crie um usuário "Optsentinel" com essa mídia e uma *Ação de trigger* com operação **e** operação de recuperação enviando para ele.

## Como o incidente é associado

O nome do host no Zabbix (visível ou técnico) é comparado, sem diferenciar maiúsculas, com o nome da VM;
se não bater, com o IP da VM; se não, com o nome do host do hypervisor. Incidente sem correspondência é
guardado mesmo assim (campo `alvo`). Dica: mantenha o nome do host no Zabbix igual ao nome da VM no vCenter/Proxmox.
Se os nomes diferem (ex.: `app-202` no Zabbix, `appnew` no Proxmox), preencha **Nomes diferentes** em
Configurações (`app-202 = appnew`, uma linha por host). Incidentes que ficaram sem VM são reavaliados a cada busca.

## Outras ferramentas (Grafana, AVI, scripts)

Qualquer ferramenta que faça POST JSON serve. Mínimo: `{"vm": "nome-ou-ip", "titulo": "..."}` com o header
`X-Webhook-Token`. Campos opcionais: `host`, `severidade` (critical/high/warning/average/info…), `descricao`,
`timestamp` (ISO 8601), `origem`, `id_externo` + `resolvido: true` para fechar.
