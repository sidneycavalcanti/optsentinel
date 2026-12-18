# Arquitetura — Optsentinel

## Visão em camadas

```
┌─────────────────────────────────────────────────────────┐
│  Frontend (Next.js) — navegador                         │
│  /dashboard  /connections  /vm/[id]  /chat  /settings    │
└───────────────────────┬───────────────────────────────────┘
                         │ REST (JSON)
┌───────────────────────▼───────────────────────────────────┐
│  Backend (FastAPI)                                        │
│  ┌───────────────┐  ┌───────────────┐  ┌────────────────┐ │
│  │  API routes   │  │  Scheduler     │  │  AI engine     │ │
│  │  /api/*       │  │  (coleta       │  │  (recomend.    │ │
│  │               │  │   periódica)   │  │   + chat)      │ │
│  └───────┬───────┘  └───────┬───────┘  └───────┬────────┘ │
│          │                  │                  │          │
│  ┌───────▼──────────────────▼──────────────────▼────────┐ │
│  │          Connectors (VMware / Hyper-V / Proxmox)       │ │
│  └───────┬─────────────────────────────────────┬────────┘ │
└──────────┼─────────────────────────────────────┼──────────┘
           │                                     │
   ┌───────▼────────┐                   ┌────────▼────────┐
   │ vCenter/ESXi,   │                   │ Zabbix/Grafana/ │
   │ Hyper-V, Proxmox│                   │ AVI (incidentes)│
   └─────────────────┘                   └─────────────────┘

┌─────────────────────────────────────────────────────────┐
│  PostgreSQL + TimescaleDB (dados + séries temporais)      │
│  Redis (filas/cache)                                      │
└─────────────────────────────────────────────────────────┘
```

## Modelo de dados (núcleo)

- **HypervisorConnection**: `id, tipo (vmware|hyperv|proxmox), nome, host, porta, credenciais_criptografadas, site/tag, ativo, criado_em`
- **Host**: `id, connection_id, nome, cluster, cpu_total, ram_total_gb, status`
- **VirtualMachine**: `id, host_id, nome_vm, vcpu, ram_gb, disco_gb, so, status, ultima_sincronizacao`
- **Metric** (tabela hypertable do TimescaleDB): `timestamp, vm_id (nullable se for de host), tipo (cpu_pct|ram_pct|disk_iops|net_mbps), valor`
- **Incident**: `id, vm_id, host_id, origem (zabbix|grafana|avi|webhook_generico), severidade, titulo, descricao, aberto_em, resolvido_em`
- **Recommendation**: `id, vm_id, acao (aumentar_cpu|reduzir_cpu|aumentar_ram|reduzir_ram|aumentar_disco|manter), justificativa, confianca, gerado_por_provider, criado_em, status (pendente|aguardando_aprovacao|bloqueada_sem_capacidade|aplicada|rejeitada), impacto_resumo, nivel_risco (baixo|medio|alto), requer_reboot, aprovado_por (null|"usuário:<id>"|"política automática"), aprovado_em, aplicado_em`
- **AutoApplyPolicy**: `id, vm_id (ou connection_id para valer pra todas as VMs da conexão), auto_apply_enabled, auto_apply_max_change_pct, auto_apply_janela, auto_apply_risco_maximo (baixo|medio)`
- **AIProviderConfig**: `id, tipo (anthropic|openai|local), nome, api_key_criptografada, endpoint_url (para local), modelo, ativo`

## Interface comum de conector

Todos os conectores de hypervisor implementam o mesmo contrato, para o resto do sistema (scheduler, API, IA) não precisar saber qual hypervisor está por trás:

```python
class HypervisorConnector(Protocol):
    def test_connection(self) -> bool: ...
    def list_hosts(self) -> list[HostData]: ...
    def list_vms(self) -> list[VMData]: ...
    def get_vm_metrics(self, vm_external_id: str, since: datetime) -> list[MetricPoint]: ...
    def get_host_capacity(self, host_external_id: str) -> HostCapacity: ...  # Fase 3.5 — cálculo de impacto
    def reconfigure(self, vm_external_id: str, novo_vcpu: int | None, nova_ram_gb: float | None) -> None: ...  # Fase 3 — execução
```

Isso mantém o sistema aberto a novos hypervisors no futuro (ex: libvirt/KVM puro, Nutanix) sem alterar o core — basta implementar essa interface. Os dois últimos métodos só entram em uso quando a Fase 3 (execução automática) for implementada; na Fase 1/2 os conectores podem ter stubs que levantam `NotImplementedError`.

## Cálculo de impacto e execução (Fase 3.5 / Fase 3)

Toda recomendação passa por `core/impact_calculator.py` antes de poder ser aprovada (manual ou automaticamente) — ver o detalhamento do fluxo e dos campos em `CLAUDE.md`, seção "Fase 3.5". Resumo do fluxo:

```
analysis_engine gera Recommendation (status=pendente)
        │
        ▼
impact_calculator preenche impacto_resumo, nivel_risco, requer_reboot
        │
        ▼
executor compara política da VM (AutoApplyPolicy) com o impacto calculado
        │
   ┌────┴─────────────────────┐
   │ dentro da política e     │ fora da política, risco alto,
   │ risco ≤ auto_apply_risco │ ou sem capacidade no host
   │ máximo                   │
   ▼                          ▼
aprovado_por =         status=aguardando_aprovacao
"política automática"  (usuário aprova/rejeita no
        │              dashboard ou no chat)
        ▼                          │
reconfigure() no conector ◄────────┘ (se aprovado)
        │
        ▼
registro de auditoria (antes/depois, impacto, quem aprovou, timestamp)
```

Nenhuma chamada a `reconfigure()` acontece sem um registro de aprovação prévio (automático ou manual) e sem o impacto já calculado — isso vale tanto pro fluxo disparado pelo scheduler quanto pelo botão "Executar agora" que aparece junto de uma resposta do chat.

## Interface comum de provider de IA

```python
class AIProvider(Protocol):
    def complete(self, system_prompt: str, messages: list[Message], context: dict) -> str: ...
```

- `AnthropicProvider`: usa `anthropic.Anthropic().messages.create(...)`.
- `OpenAIProvider`: usa `openai.OpenAI().chat.completions.create(...)` (serve tanto para GPT quanto para endpoints compatíveis como Codex).
- `LocalProvider`: aponta para um endpoint compatível com a API da OpenAI — é exatamente o que Ollama e Open WebUI expõem, então um modelo local no seu lab (VM de IA no Proxmox) entra aqui sem precisar de um client dedicado.

A troca de provider é uma configuração em `/settings`, nunca uma mudança de código.

## Como a IA recebe contexto (sem precisar de embeddings/vetor no MVP)

Para a Fase 3, o contexto é montado por **queries estruturadas no banco**, não busca vetorial:

1. O usuário pergunta algo no chat.
2. O backend identifica (por regra simples ou por uma primeira chamada de IA "roteadora") se a pergunta menciona uma VM/host específico ou é geral sobre o ambiente.
3. Monta um bloco de contexto em texto (resumo de métricas + incidentes relevantes) e injeta no prompt do provider escolhido junto com a pergunta.
4. Isso é suficiente para ambientes de até algumas centenas de VMs. Se o projeto crescer muito, uma camada de busca vetorial (pgvector) pode ser adicionada depois sem quebrar essa interface.

## Ingestão de incidentes

Fonte flexível por design — três caminhos, todos alimentando a mesma tabela `Incident`:

1. **Webhook genérico** (`POST /api/incidents/webhook`): qualquer ferramenta que envie JSON com os campos mínimos (identificador da VM/host, severidade, título, timestamp). Cobre Zabbix (via "Media Type" de webhook), Grafana (contact point de webhook), AVI Networks, ou qualquer outro.
2. **Cliente Zabbix** (opcional, Fase 2): puxa ativamente via API do Zabbix (`zabbix-api` ou chamadas REST diretas) os problemas/triggers recentes, pela afinidade com o stack que já existe no ambiente.
3. **Importação manual/CSV** (baixa prioridade): útil para testes sem uma fonte de alerta configurada ainda.

## Segurança de credenciais

- Todas as credenciais (senha de vCenter, API keys de IA) são criptografadas com AES-256-GCM em envelope: cada empresa tem a sua chave (DEK), guardada embrulhada pela chave mestra (`MASTER_KEYS`, versionada para rotação); o AAD amarra o texto cifrado à empresa e ao campo. `ENCRYPTION_KEY` (Fernet) só é lida para migrar dados antigos.
- `.env` nunca vai para o Git — só `.env.example` com os nomes das variáveis.
- Em produção (fora do localhost), recomendar sempre HTTPS na frente (ex: Coolify já cuida disso automaticamente com Let's Encrypt).

## Deploy

- **Dev local**: `docker-compose up` sobe Postgres+Timescale, Redis, backend (hot-reload) e frontend (hot-reload).
- **Lab/produção**: os mesmos `Dockerfile`s de backend/frontend podem ser apontados direto no Coolify (cada um como uma aplicação Docker), com Postgres gerenciado pelo próprio Coolify ou um serviço separado.

## Decisões tomadas na prática (Fase 1)

- **Frontend → backend via proxy do Next** (`rewrites` em `frontend/next.config.mjs`, alvo em `BACKEND_URL`): o navegador só fala com a origem do Next, então não há CORS e funciona igual em `localhost`, numa TV de NOC ou atrás do Coolify.
- **VMware via PropertyCollector**: `list_hosts`/`list_vms` buscam só as propriedades necessárias de todos os objetos numa chamada (em vez de `vm.summary` por VM). Mais rápido e evita campos que o pyvmomi não desserializa (ex.: enum vazio no vcsim).
- **Métricas**: intervalo realtime do vSphere (20s, ~1h de retenção no vCenter). A coleta grava só pontos mais novos que o último salvo por VM; a PK `(timestamp, vm_id, tipo)` garante que não duplica. Métricas de host ficam para depois (Fase 2/3.5).
- **Saúde da VM** (`ok|atencao|critico|sem_dados`): calculada na API a partir do último valor de CPU/RAM (≥75% atenção, ≥90% crítico); sem métrica na última hora ou desligada = sem dados. Incidentes entram nesse cálculo na Fase 2.
- **Conexão é testada antes de salvar** (`POST /api/connections` retorna 400 se não autenticar).
- **Redis** está no compose mas ainda não é usado: APScheduler roda dentro do processo do backend.
- **Dev/teste sem Docker**: `DATABASE_URL` cai para SQLite por padrão; a hypertable só é criada no Postgres.
- **Simulador**: `docker compose --profile sim up` sobe o `vcsim` (simulador oficial de vCenter do govmomi) para testar o conector real sem vCenter.

## Decisões tomadas na prática (Fase 2)

- **Proxmox**: `external_id` da VM = `qemu/<vmid>` ou `lxc/<vmid>` (estável em migração entre nós). Métricas via `rrddata` (pontos de 60s). Disco vem em throughput (`disk_mbs`, MB/s), não IOPS — o gráfico mostra o que cada hypervisor fornece. Autenticação preferencial por API token (`usuario@realm!token`).
- **Hyper-V**: um host por conexão (WinRM). O Hyper-V não guarda histórico, então cada coleta grava o valor do momento de `Get-VM` (CPUUsage, MemoryDemand/MemoryAssigned) — o histórico se forma pela coleta periódica. Disco/rede por VM e failover cluster ficam para depois.
- **Incidentes**: severidade normalizada para `info | atencao | critico` (mesmas cores de status). `(origem, external_id)` é único: o mesmo evento chegando de novo atualiza/resolve em vez de duplicar. Associação por nome da VM → IP da VM → nome do host. Webhook exige `X-Webhook-Token`; sem `WEBHOOK_TOKEN` configurado, recusa tudo.
- **Saúde da VM** agora é o pior entre uso atual (CPU/RAM) e o incidente aberto mais grave.
- **Histórico** (`GET /api/vms/{id}/metrics?horas=24|168|720`): agregado no banco em baldes de 5 min / 30 min / 2 h (média e pico), ~300 pontos por série em qualquer período.
- **Cores nos gráficos**: Recharts precisa de cor em atributo SVG, onde `var()` não funciona; `lib/cores.ts` lê as variáveis de `globals.css` em tempo de execução para manter uma única fonte de cor.
- Detalhes do Zabbix em `docs/ZABBIX.md`.

## Decisões tomadas na prática (pós-Fase 2)

- **Configurações pela interface** (`/settings`, tabela `app_settings`, valor JSON criptografado com Fernet). Zabbix
  configurável por lá; o que for salvo na interface tem prioridade sobre `ZABBIX_*` do `.env`. A Fase 3 guarda o
  provedor de IA no mesmo lugar.
- **Dimensionamento determinístico** (`core/rightsizing.py`, `GET /api/capacity`, página `/capacidade`): P95 em baldes
  de 15 min, alvo de 70% CPU / 80% RAM, mudança gradual (½× a 2×), razão vCPU:pCPU (3:1 / 5:1) e RAM alocada
  (100% / 120%) por host. Vira a base numérica da Fase 3 (a IA explica/contextualiza; o cálculo não depende dela) e da
  Fase 3.5 (impacto no host).
- **Histórico na primeira coleta**: sem métrica anterior, o scheduler pede 30 dias; o Proxmox responde com o RRD
  `month` (pontos de 30 min), então o dimensionamento já sai com confiança no primeiro dia. VMware (realtime) e
  Hyper-V seguem só com o recente.
- `hosts.cpu_cores` (núcleos físicos) adicionado para a razão vCPU:pCPU.

## Multiempresa (SaaS, 17/12/2026)

Spec: `docs/superpowers/specs/2026-12-17-saas-multitenant-design.md`.

- Tabelas compartilhadas com `tenant_id`. Duas camadas: o ORM filtra toda consulta pela empresa do contexto
  (`core/tenancy.py`, ContextVar + `with_loader_criteria`; sem empresa no contexto, a consulta não roda) e o
  Postgres tem RLS por `app.tenant` (migration 0007). O app conecta como `os_app` (sem BYPASSRLS); só a migration usa o dono.
- Jobs agendados rodam uma vez por empresa (`scheduler.por_empresa`).
- Cadastro self-service com confirmação por e-mail, convites, login com Google (OIDC + PKCE) e SSO por empresa (`/login?empresa=slug`).
- Senhas com Argon2id (hash scrypt antigo é trocado no próximo login), mínimo 12, checagem no HIBP. Sessões no
  servidor (tabela `sessoes`), revogáveis; CSRF double-submit (`os_csrf` + `x-csrf-token`).
- Frontend: CSP com nonce por resposta, HSTS, COOP/CORP e Permissions-Policy.
- `infra/test-pg.sh` sobe um Timescale descartável, aplica as migrations com dados no formato antigo e testa o RLS.

## Segurança (revisão de 11/12/2026)

- Frontend em **Next.js 16 / React 19** (o 14 tinha falhas críticas sem correção). O **Tremor saiu**: só era usado em 2 cards de KPI e não suporta React 19; os cards usam o `Card` do shadcn.
- `src/proxy.ts` (antigo `middleware.ts`): manda para `/login` quem não tem sessão e recusa escrita em `/api` vinda de outra origem (CSRF; vale também para outros apps na mesma máquina, como o Home Assistant). Chamadas sem `Origin` (webhook do Zabbix) passam e dependem do token.
- Cabeçalhos: `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`; otimizador de imagens do Next desligado.
- Login: 5 senhas erradas bloqueiam o usuário por 15 min (contador em memória, 1 processo). Cookie `Secure` quando a requisição chega por HTTPS.
- SSO: o `iss` do token é conferido com o emissor do provedor (também na Microsoft) e o tenant `common`/`organizations` é recusado.
- Só a porta do frontend (8095) é exposta; banco e backend ficam na rede interna do compose.
- Métricas com retenção de 400 dias no TimescaleDB (migration 0006): cobre a alta temporada do ano anterior.
