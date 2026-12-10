# CLAUDE.md — Plano de construção do Optsentinel

Este arquivo é a fonte de verdade para o Claude Code construir o projeto. Leia também `docs/ARCHITECTURE.md` para detalhes técnicos de cada decisão. Trabalhe em fases, nessa ordem — não pule fases, cada uma deve rodar e ser testável antes da próxima.

## Objetivo do produto

Um dashboard web (acessado via navegador, `http://localhost:3000` em dev) que:

1. Conecta em um ou mais ambientes de virtualização (VMware vCenter/ESXi, Microsoft Hyper-V, Proxmox VE) via API/credenciais cadastradas pelo usuário.
2. Coleta inventário (hosts, clusters, VMs) e métricas de consumo (CPU, RAM, disco, rede) — em tempo real e histórico.
3. Ingere histórico de incidentes/alertas de uma fonte de monitoramento externa (Zabbix, Grafana, webhook genérico ou outra ferramenta de alerta como AVI) e associa cada incidente à VM/host correspondente.
4. Usa um motor de IA (Anthropic Claude, OpenAI/Codex, ou um modelo local via Ollama) para:
   - Analisar o histórico de consumo + incidentes de cada VM/host e gerar recomendações de redimensionamento (aumentar/reduzir vCPU, RAM, disco).
   - Responder perguntas em um chat sobre o ambiente ("quais VMs tiveram mais incidentes essa semana?", "essa VM está subdimensionada?").
   - Opcionalmente, **aplicar o ajuste sozinha**, sem o usuário precisar clicar em nada — mas só quando o usuário autorizar isso explicitamente por VM/conexão, e dentro de limites de segurança (ver "Execução automática de recomendações" na Fase 3).
5. Exibe tudo em um dashboard organizado: visão geral de saúde do ambiente, lista priorizada de equipamentos com problema nos últimos N dias, e detalhamento por VM/host.

Tudo deve ser **open source**, **self-hosted** (roda localmente ou em um servidor Docker próprio, como o lab Proxmox com Coolify), e os conectores de hypervisor e de provedor de IA devem ser **plugáveis** (interface comum, implementações trocáveis).

## Diretrizes de design visual (vale para todas as fases, desde a Fase 1)

Este não é um CRUD administrativo qualquer — é um dashboard de monitoramento que fica aberto o dia todo (inclusive candidato a ficar numa TV de NOC, como já existe no seu painel Rotativo Move). O visual importa tanto quanto a funcionalidade:

1. **Tema escuro como padrão** (com opção de alternar pra claro em `/settings`) — reduz fadiga visual em quem deixa a tela aberta o turno inteiro, e é o padrão esperado em ferramentas desse tipo (Grafana, Zabbix, Datadog).
2. **Código de cor consistente e único em todo o app** para status: ex. verde = saudável, amarelo = atenção, vermelho = crítico/incidente aberto, cinza = sem dados. Definir essas cores uma vez (em `tailwind.config` ou `globals.css`, como variáveis) e reusar — nunca cor "inventada" tela a tela.
3. **Gráficos de verdade, não só tabelas**: cada VM/host tem gráfico de série temporal (CPU, RAM, disco, rede) com os incidentes do período marcados como eventos sobre a linha do tempo (ex: ponto/linha vertical no gráfico no momento do incidente) — isso é o que torna visível a correlação "pico de uso → incidente" que motivou o projeto. Usar Tremor para os cards de KPI do dashboard principal (números grandes: "VMs críticas", "recomendações pendentes") e Recharts para os gráficos de série temporal com os eventos sobrepostos.
4. **Dashboard principal com hierarquia visual clara**: primeiro o que precisa de atenção agora (cards de saúde + recomendações pendentes com risco alto), depois o resto do inventário — nunca uma tabela plana de todas as VMs como primeira coisa que aparece.
5. **Responsivo**: funciona bem tanto numa tela grande de NOC quanto num notebook — layout em grid que reflui, não só desktop fixo.
6. **Consistência de componentes**: usar shadcn/ui como base de botões, cards, modais, formulários — não misturar estilos diferentes entre as páginas de Fase 1 e as de Fase 3/4.

## Decisões de stack já tomadas (não reabrir sem necessidade)

- Backend: **Python 3.12 + FastAPI** (async), SQLAlchemy 2.x, Alembic para migrations.
- Frontend: **Next.js 14+ (App Router) + TypeScript + Tailwind CSS + shadcn/ui** (componentes base) + **Tremor** (cards de métrica, gráficos prontos pra dashboard) + **Recharts** (gráficos de histórico mais customizados, como a timeline de incidentes sobreposta ao uso de CPU/RAM). Ícones: `lucide-react`.
- Banco: **PostgreSQL 16 + extensão TimescaleDB** para séries temporais de métricas; **Redis** para filas (Celery ou APScheduler) e cache.
- Conectores de hypervisor:
  - VMware: `pyvmomi` (API SOAP do vSphere/vCenter).
  - Proxmox: `proxmoxer` (API REST do Proxmox VE).
  - Hyper-V: PowerShell remoto via `pywinrm` (WinRM), executando cmdlets `Get-VM`, `Get-VMHost`, `Get-Counter`.
- Provedores de IA (interface comum `AIProvider`):
  - Anthropic (`anthropic` SDK, modelo Claude).
  - OpenAI (`openai` SDK, para GPT/Codex).
  - Local (endpoint compatível com OpenAI — Ollama ou Open WebUI expõem isso).
- Deploy: `docker-compose.yml` na raiz de `infra/`, pensado para também subir via Coolify (cada serviço já com `Dockerfile` próprio).
- Autenticação: single-user local no MVP (login simples com usuário/senha hash, sem SSO) — multiusuário fica para depois.
- Credenciais de conexão (vCenter, Proxmox, chaves de IA) ficam **criptografadas no banco** (Fernet/AES com chave em variável de ambiente), nunca em texto puro.

## Fase 1 — Fundação + conector VMware (MVP mínimo navegável)

Objetivo: ter uma aplicação rodando que conecta em UM vCenter e mostra o inventário de VMs com métricas atuais.

1. Criar o backend FastAPI com estrutura de pastas conforme `docs/ARCHITECTURE.md`.
2. Modelos de banco (`core/models.py`): `HypervisorConnection`, `Host`, `VirtualMachine`, `Metric` (série temporal), `Incident`, `Recommendation`.
3. Implementar `connectors/vmware.py`:
   - Classe `VMwareConnector` implementando uma interface comum `HypervisorConnector` (métodos: `test_connection()`, `list_hosts()`, `list_vms()`, `get_vm_metrics(vm_id, since)`).
   - Usar `pyvmomi` para autenticar no vCenter e listar hosts/VMs/clusters.
   - Coletar métricas via `PerformanceManager` do vSphere (CPU %, RAM usada, IOPS de disco, throughput de rede).
4. Endpoint REST `POST /api/connections` para cadastrar uma conexão (tipo=vmware, host, usuário, senha, porta) — credencial criptografada ao salvar.
5. Scheduler simples (APScheduler) que, a cada N minutos (configurável), varre conexões ativas e grava métricas no banco.
6. Frontend: página `/connections` (formulário de cadastro) e página `/dashboard` já seguindo as diretrizes de design acima — cards de KPI (Tremor) no topo, lista de VMs com indicador de cor por status, tema escuro padrão. Nada de tabela cinza simples mesmo nesta fase inicial.
7. Critério de pronto: conectar num vCenter real (ou mock/simulador se não tiver um de teste à mão), ver a lista de VMs e métricas atualizando no navegador.

## Fase 2 — Conectores adicionais + histórico + ingestão de incidentes

1. Implementar `connectors/proxmox.py` (via `proxmoxer`) e `connectors/hyperv.py` (via `pywinrm`), seguindo a mesma interface `HypervisorConnector` da Fase 1.
2. Página `/connections` passa a suportar os 3 tipos, com formulário dinâmico por tipo.
3. Gráficos de histórico por VM (série temporal de CPU/RAM/disco dos últimos 7/30 dias) na página de detalhe da VM.
4. `core/alerts_ingest.py`: endpoint de ingestão de incidentes de fontes externas —
   - Webhook genérico `POST /api/incidents/webhook` (payload: vm/host, severidade, descrição, timestamp) para qualquer ferramenta que suporte webhook (Zabbix, Grafana, AVI, etc.).
   - Cliente opcional para puxar ativamente do Zabbix via API (`zabbix_client.py`), já que é uma fonte comum nesse tipo de ambiente.
5. Associar cada incidente à VM/host correspondente (match por nome/IP) e exibir uma linha do tempo de incidentes na página de detalhe.
6. Critério de pronto: um incidente simulado via webhook aparece na timeline da VM certa, e os gráficos de histórico carregam dados reais.

## Fase 3 — Motor de IA (recomendações + chat)

1. `ai/providers/`: implementar `AnthropicProvider`, `OpenAIProvider`, `LocalProvider` (compatível com API OpenAI, apontando para Ollama/Open WebUI) atrás de uma interface comum `AIProvider.complete(messages, context)`.
2. Tela de `/settings` para o usuário escolher o provider ativo e colar a API key (ou URL do endpoint local) — chave também criptografada no banco.
3. `ai/analysis_engine.py`:
   - Para cada VM, monta um resumo estruturado (uso médio/pico de CPU/RAM/disco nos últimos N dias + lista de incidentes no período) e manda pro provider de IA com um prompt de "analise e recomende: redimensionar para cima, para baixo, ou manter, com justificativa".
   - Salva o resultado como `Recommendation` (vm_id, ação sugerida, justificativa, confiança, timestamp).
   - Roda automaticamente (agendado, ex: diário) e sob demanda (botão "analisar agora" na tela da VM).
   - **Logo após gerar a recomendação** (antes de ela virar acionável no dashboard/chat), chama `core/impact_calculator.py` (ver Fase 3.5 abaixo) e já salva o resultado do impacto junto na mesma `Recommendation` — o usuário (ou a política de auto-apply) nunca vê/decide sobre uma recomendação sem o impacto calculado.
4. `ai/chat.py` + endpoint `/api/chat`:
   - Chat com contexto: antes de chamar o provider de IA, busca no banco os dados relevantes à pergunta (RAG simples via queries estruturadas, não embeddings — ex: se a pergunta menciona uma VM, inclui métricas + incidentes dela no prompt; se é geral, inclui um resumo do ambiente).
   - Histórico de conversa mantido por sessão.
   - **Resposta acionável, não só texto**: quando a pergunta do usuário leva a uma análise de redimensionamento (ex: "essa VM está subdimensionada? o que fazer?"), o endpoint `/api/chat` não devolve só a explicação em texto — ele também cria/atualiza a `Recommendation` correspondente e retorna junto, no JSON da resposta, um bloco `acao_disponivel` (ação sugerida + `recommendation_id`), para o frontend renderizar um botão "Executar agora" ao lado da resposta do chat. Clicar nesse botão chama o mesmo endpoint de execução usado pelo dashboard (`POST /api/recommendations/{id}/approve`, que por sua vez aciona o `executor.py` descrito abaixo) — ou seja, a análise e a execução via API ficam na mesma interação, sem o usuário precisar sair do chat pra aplicar o ajuste.
5. Frontend: tela `/dashboard` ganha um card de "recomendações recentes" ordenado por prioridade, e uma tela `/chat` com interface de conversa.
6. Critério de pronto: pedir "quais VMs estão subdimensionadas?" no chat retorna uma resposta coerente baseada nos dados reais do ambiente, citando VMs específicas.

### Fase 3.5 — Cálculo de impacto (obrigatório, roda antes de qualquer execução)

Toda `Recommendation`, antes de ficar disponível para aprovação ou auto-apply, passa por `core/impact_calculator.py`. Isso é cálculo determinístico contra o hypervisor (não é a IA "achando" — são números reais), guardado em campos novos da própria `Recommendation`:

1. **Capacidade do host de destino**: consulta o conector (`get_host_capacity(host_external_id)` — novo método na interface `HypervisorConnector`) para saber se o host tem CPU/RAM livre suficiente para o novo tamanho da VM. Se não tiver, a recomendação já nasce bloqueada (`bloqueada_sem_capacidade`), nunca elegível a auto-apply.
2. **Downtime necessário**: verifica se a VM suporta hot-add de CPU/RAM (campo já existe via `requer_hot_add` da política). Se não suportar e o ajuste pedir aumento, marca `requer_reboot = true` e estima a janela de indisponibilidade.
3. **Efeito em vizinhos**: se o host está com overcommit alto, calcula o novo nível de overcommit depois do ajuste e sinaliza se isso aproxima outras VMs do mesmo host de um estado de risco (ex: "essa mudança deixa o host em 92% de RAM alocada").
4. **Resumo de impacto** (`impacto_resumo`, texto curto) e **nível de risco** (`baixo|medio|alto`) calculados a partir dos itens acima — isso é o que aparece junto do botão "Executar agora", tanto no dashboard quanto no chat (item 4 da seção de Chat).
5. Critério de pronto: uma recomendação de aumento de RAM numa VM cujo host está sem memória livre aparece com risco `alto` e vem com o motivo explícito ("host X só tem 2 GB livres, faltam 4 GB"), e isso bloqueia o auto-apply mesmo que a política da VM permitisse aplicar sozinha.

### Execução automática de recomendações (opcional, desligada por padrão)

Permitir que a IA não só recomende, mas também **aplique** o redimensionamento direto no hypervisor — só quando o usuário ligar isso explicitamente. Implementar como uma camada separada da análise, nunca embutida direto no `analysis_engine`:

1. **Política por VM/conexão** (`core/models.py` → novos campos em `VirtualMachine` ou tabela `AutoApplyPolicy`):
   - `auto_apply_enabled` (bool, default `false`) — precisa ser ligado manualmente em `/connections` ou na tela da VM.
   - `auto_apply_max_change_pct` (ex: só aplica sozinha se a mudança sugerida for ≤ 20% do valor atual; acima disso, vira pendente de aprovação mesmo com auto-apply ligado).
   - `auto_apply_janela` (opcional: só executa dentro de uma janela de manutenção configurada, ex: madrugada).
   - `requer_hot_add` (bool) — se a VM não suporta hot-add de CPU/RAM, qualquer ajuste automático que exija reboot fica bloqueado e vira pendente de aprovação, nunca reinicia a VM sozinho.
   - `auto_apply_risco_maximo` (`baixo|medio`) — compara com o `nivel_risco` calculado na Fase 3.5; recomendação com risco acima do configurado nunca é auto-aplicada, vira pendente de aprovação mesmo dentro do `max_change_pct`.
2. **Executor** (`core/executor.py`), separado do `analysis_engine`:
   - Recebe uma `Recommendation` que já passou pelo `impact_calculator` (Fase 3.5).
   - Decide, cruzando a política da VM com o impacto calculado, se é elegível a aplicar sozinha ou se precisa de aprovação manual.
   - **Mesmo quando elegível à auto-aplicação, o executor sempre grava um "evento de aprovação"** antes de chamar o hypervisor — só que marcado como `aprovado_por = "política automática"` em vez de um usuário. Ou seja, nenhuma execução acontece sem um registro de aprovação na tabela, automática ou manual; isso garante trilha de auditoria consistente e também dá o ponto de corte caso, no futuro, se queira exigir confirmação humana mesmo dentro da política (bastaria mudar esse registro de "automático" pra "pendente").
   - Ao aprovar (manual ou automático), chama o método `reconfigure(vm_external_id, novo_vcpu, nova_ram)` do conector (novo método na interface `HypervisorConnector` — Fase 1/2 precisam ganhar essa implementação por hypervisor: `reconfigVM_Task` no vCenter, `qm set`/API do Proxmox, `Set-VMProcessor`/`Set-VMMemory` no Hyper-V).
   - Grava um registro de auditoria: valores antes/depois, impacto calculado, quem/o que aprovou (usuário ou "política automática"), timestamp.
3. **Trava de segurança (circuit breaker)**: se, nas N horas seguintes a uma aplicação automática, surgir um novo incidente na mesma VM, reverter o ajuste automaticamente (chamando `reconfigure` de volta pro valor anterior) e desligar `auto_apply_enabled` daquela VM, com aviso no dashboard e no chat explicando o que aconteceu.
4. **Aprovação manual** (para VMs sem auto-apply, ou mudanças acima do limite): endpoint `POST /api/recommendations/{id}/approve` e `POST /api/recommendations/{id}/reject`; botão correspondente no card de recomendação do dashboard, e o chat também pode disparar a aprovação ("aplica a recomendação da VM tal" ou clicando no botão "Executar agora" que vem junto da resposta do chat — ver item 4 da seção de Chat acima). Em ambos os casos (dashboard ou chat), é a mesma chamada de API que aciona o `executor.py` — não existem dois caminhos de execução divergentes.
5. Critério de pronto: com `auto_apply_enabled` ligado numa VM de teste e uma recomendação dentro do limite e de baixo risco, o ajuste é aplicado sozinho, aparece no log de auditoria com `aprovado_por = "política automática"`, e tanto o dashboard quanto o chat mostram o resumo de impacto que embasou a aplicação; uma recomendação fora do limite, de risco alto, ou numa VM sem hot-add fica `aguardando_aprovacao` até um clique humano em "Executar agora" (ou "Rejeitar").

**Importante**: isso mexe com produção de verdade (90 VMs rodando hotéis). Recomendo nascer com `auto_apply_enabled = false` em tudo por padrão, e o usuário ligar manualmente VM por VM só depois de confiar nas recomendações geradas (ex: depois de um tempo observando que elas bateram com a realidade).

## Fase 4 — Dashboard completo e polimento

1. Dashboard principal reorganizado em cards: saúde geral do ambiente (contagem de VMs ok/atenção/crítico), top 5 equipamentos com mais incidentes nos últimos 7 dias, recomendações pendentes, atividade recente, e um card de "ajustes automáticos aplicados" (com link pro log de auditoria da Fase 3).
2. Filtros por ambiente/site (já que no caso real existem múltiplos hotéis/sites — suportar agrupamento por "site" nas conexões cadastradas).
3. Exportar relatório (PDF ou Markdown) com o resumo de recomendações do período.
4. Autenticação mínima (login) e proteção de rotas.
5. `docker-compose.yml` final revisado, `.env.example` completo, README de deploy.

## Convenções de código

- Commits pequenos, por funcionalidade. Mensagens em português, estilo imperativo ("adiciona conector Proxmox", não "added").
- Toda nova dependência vai em `requirements.txt` (backend) ou `package.json` (frontend) — nunca instalação manual sem registrar.
- Testes: ao menos um teste de integração por conector (pode mockar a API do hypervisor) e um teste do `analysis_engine` com dados simulados.
- Nunca commitar credenciais reais, arquivos `.env` ou chaves de API — apenas `.env.example`.
- Ao final de cada fase, atualizar `docs/ARCHITECTURE.md` se alguma decisão mudou na prática.

## Perguntas a fazer ao usuário antes de começar (se ainda não tiver essa informação)

- Endpoint e tipo de autenticação do(s) vCenter(s) reais para testar o conector (ou se deve usar um simulador/mock enquanto não há acesso de teste).
- Se já existe Zabbix/Grafana acessível para integrar na Fase 2, ou se a ingestão deve começar só pelo webhook genérico.
- Qual provider de IA usar primeiro (Claude via API, ou o Ollama/Open WebUI do lab) — isso define a ordem de implementação na Fase 3.
