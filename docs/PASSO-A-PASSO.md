# Passo a passo — o que já foi feito e como usar

Este guia cobre do zero ao uso: instalação em servidor, conexão com hypervisors, Zabbix e a página de capacidade.
Detalhes técnicos de cada decisão estão em [`ARCHITECTURE.md`](ARCHITECTURE.md); o plano em fases está em [`../CLAUDE.md`](../CLAUDE.md).

## Situação atual

| Fase | Status | O que entrega |
|------|--------|---------------|
| 1 — Fundação + VMware | pronta | Backend FastAPI, banco (Postgres/TimescaleDB), conector vCenter (`pyvmomi`), cadastro de conexões, dashboard |
| 2 — Proxmox, Hyper-V, histórico, incidentes | pronta | Conectores Proxmox (`proxmoxer`) e Hyper-V (WinRM), gráficos 7/30 dias, webhook de incidentes, pull do Zabbix |
| Pós-Fase 2 — Capacidade | pronta | Página `/capacidade`: dimensionamento determinístico (P95, picos, overcommit do host), importação do histórico RRD do Proxmox |
| Pós-Fase 2 — Configurações | pronta | Página `/settings`: Zabbix configurado pela interface (token criptografado), mapa de nomes Zabbix → VM |
| 3 — IA (recomendações + chat), 3.5 impacto, auto-apply | a fazer | — |
| 4 — Polimento, login, relatórios | a fazer | — |

Testes do backend: `cd backend && python -m pytest` (10 testes, conectores mockados).

## 1. Instalar no servidor (Docker)

Pré-requisito: Docker com o plugin `compose`. Cerca de 300 MB de RAM em uso.

```bash
git clone https://github.com/sidneycavalcanti/optsentinel.git
cd optsentinel/infra
cp .env.example .env
```

Preencha no `.env` (os comandos de geração estão comentados no próprio arquivo):

- `POSTGRES_PASSWORD`: senha aleatória (ex.: `openssl rand -hex 16`).
- `ENCRYPTION_KEY`: chave Fernet. Criptografa as credenciais no banco. **Guarde-a**: sem ela as conexões salvas não abrem mais.
- `WEBHOOK_TOKEN`: só se for receber incidentes por webhook.

Suba:

```bash
chmod 600 .env
docker compose -p optsentinel -f docker-compose.prod.yml up -d --build
```

Abra `http://<servidor>:8095`. Outra porta: `PORTA=9000` no `.env`.

O compose de produção não expõe banco nem backend: o navegador fala só com o frontend, que repassa `/api/*` ao backend (sem CORS, funciona atrás de proxy/Coolify). As migrações (`alembic upgrade head`) rodam sozinhas a cada subida.

**Atualizar** depois de um `git push`:

```bash
cd optsentinel && git pull && cd infra && docker compose -p optsentinel -f docker-compose.prod.yml up -d --build
```

**Backup do banco**: `docker exec optsentinel-db-1 pg_dump -U optsentinel optsentinel > optsentinel.sql` (mais o `.env`, por causa da `ENCRYPTION_KEY`).

Para desenvolvimento local continua valendo o `docker-compose.yml` (hot-reload, simulador de vCenter com `--profile sim`), ver README.

## 2. Conectar o hypervisor

Menu **Conexões** → escolha o tipo.

- **Proxmox VE**: host (IP ou nome) e porta `8006`, usuário `usuario@pam` e senha, ou (recomendado) um API token: usuário `usuario@realm!nome-do-token` e, no campo senha, o segredo do token. O papel `PVEAuditor` basta para leitura. Desmarque "Verificar SSL" se o certificado for o autoassinado padrão. Na primeira coleta é importado o histórico que o Proxmox já guarda no RRD (até 30 dias, em pontos de 30 min), então a página de capacidade já sai com dados.
- **VMware vCenter/ESXi**: host, porta `443`, usuário e senha de leitura.
- **Hyper-V**: host com WinRM habilitado (porta `5985`/`5986`), usuário administrador local ou de domínio.

As VMs aparecem no **Dashboard** e as métricas são coletadas a cada 5 minutos (`METRICS_POLL_INTERVAL_MINUTES`).

Dica Proxmox: sem `qemu-guest-agent` nas VMs, a RAM medida é a do lado do host (inclui cache de disco da VM) e o IP da VM não é conhecido. Instalar o agente e o driver de balloon dá a medição real.

## 3. Conectar o Zabbix (incidentes)

1. No Zabbix: *Users → API tokens → Create API token* (um usuário com leitura dos grupos de hosts basta). Copie o token, ele só aparece uma vez.
2. No Optsentinel: menu **Configurações**.
   - **URL do Zabbix**: o endereço da interface web (ex.: `http://zabbix.local:8092`); o `/api_jsonrpc.php` é completado sozinho.
   - **Token de API**: cole o token.
   - **Verificar certificado SSL**: desmarque se for `http://` ou certificado autoassinado.
   - **Nomes diferentes**: quando o host no Zabbix não tem o mesmo nome da VM, uma linha por host, `nome-no-zabbix = nome-da-vm`. Ex.: `app-202 = appnew`.
3. **Testar e salvar**. A URL e o token são validados antes de salvar; a primeira busca traz os últimos 7 dias e depois roda a cada ciclo. **Buscar agora** força a busca.

Cada problema do Zabbix vira um incidente ligado à VM (ou host) pelo nome, IP ou pelo mapa acima. Incidentes que não casaram são reavaliados a cada busca, então editar o mapa depois corrige os antigos.

Alternativa em tempo real (webhook) e outras ferramentas: [`ZABBIX.md`](ZABBIX.md).

## 4. Usar a página Capacidade

Menu **Capacidade** mostra, para cada VM: tamanho atual → recomendado, média, P95 e pico de CPU/RAM, justificativa, confiança e avisos; no host, a razão vCPU:núcleo físico e a RAM alocada, antes e depois das recomendações. As regras seguem o usual de mercado (VMware Aria, AWS Compute Optimizer, Turbonomic) e estão explicadas no fim da página. Nada é aplicado sozinho: aplicar no hypervisor é a Fase 3.

## 5. Problemas comuns

| Sintoma | Causa / solução |
|---------|-----------------|
| "falha ao conectar" no Proxmox pelo nome público | Proxy/Cloudflare na frente da porta 8006: use o IP interno |
| Zabbix "Site not available" | A URL está passando por um proxy que exige o nome do site; use o IP:porta da interface web |
| Incidentes sem VM | Nome do host no Zabbix diferente do da VM: preencha "Nomes diferentes" em Configurações |
| RAM da VM acima de 100% | Medição pelo host no Proxmox sem guest agent (ver seção 2) |
| Conexões não abrem após reinstalar | `ENCRYPTION_KEY` diferente da usada para salvar; restaure o `.env` antigo |
