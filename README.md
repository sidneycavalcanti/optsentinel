# Optsentinel

Plataforma open source de observabilidade e IA para ambientes de virtualização multi-hypervisor (VMware vSphere, Microsoft Hyper-V, Proxmox VE). Centraliza inventário, métricas e histórico de incidentes, e usa IA (Anthropic/Claude, OpenAI/Codex ou modelo local via Ollama) para recomendar redimensionamento de recursos e responder perguntas sobre o ambiente via chat.

## Por que este projeto

- Você já administra infraestrutura VMware (vCenter/ESXi) em múltiplos sites e tem um lab Proxmox com Docker/Coolify/n8n.
- Hoje a análise de "esse host está subdimensionado?" ou "o que causou os picos dessa VM semana passada?" é manual, cruzando vCenter + Zabbix/Grafana na cabeça.
- A ideia é automatizar essa correlação com um motor de IA que já recebe o contexto (métricas + incidentes) pronto, em vez de você copiar números para um chat de IA genérico.

## Visão geral

- **Backend**: FastAPI (Python) — conectores de hypervisor, coleta de métricas, motor de IA, API REST.
- **Frontend**: Next.js (React) — roda 100% no navegador, dashboard + chat.
- **Banco**: PostgreSQL + TimescaleDB (séries temporais de métricas) + Redis (filas/cache).
- **Deploy**: Docker Compose (local) — compatível com Coolify para subir no seu lab Proxmox.
- **IA**: camada de provider plugável — Anthropic (Claude), OpenAI (Codex/GPT), ou endpoint local (Ollama/Open WebUI, já que você está montando isso no lab).

## Rodando (Fase 1)

```bash
cd infra
cp .env.example .env   # preencha ENCRYPTION_KEY (comando no próprio arquivo)
docker compose --profile sim up -d --build   # --profile sim sobe também um vCenter simulado
```

Abra http://localhost:3000/connections e cadastre o vCenter. Para o simulador: host `vcsim`, porta `8989`, usuário `user`, senha `pass`, sem verificar SSL.

Testes do backend: `cd backend && python -m venv .venv && .venv/Scripts/pip install -r requirements.txt && .venv/Scripts/python -m pytest`

## Como usar este scaffold

1. Abra esta pasta no Claude Code (`claude` na raiz do projeto).
2. Peça para o Claude Code ler `CLAUDE.md` primeiro — ele contém o plano de construção em fases.
3. Siga as fases em ordem (Fase 1 → Fase 4). Cada fase é testável isoladamente antes de avançar.
4. `docs/ARCHITECTURE.md` tem o detalhamento técnico de cada componente, caso o Claude Code (ou você) precise consultar uma decisão específica.

## Estrutura

```
optsentinel/
├── CLAUDE.md                 # Plano de construção para o Claude Code seguir
├── README.md                 # Este arquivo
├── docs/
│   └── ARCHITECTURE.md       # Detalhamento técnico de cada módulo
├── backend/
│   ├── app/
│   │   ├── connectors/       # vmware.py, hyperv.py, proxmox.py
│   │   ├── ai/
│   │   │   └── providers/    # anthropic_provider.py, openai_provider.py, local_provider.py
│   │   ├── core/             # models.py, scheduler.py, alerts_ingest.py
│   │   └── api/routes/       # endpoints REST
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   └── package.json
└── infra/
    ├── docker-compose.yml
    └── .env.example
```
