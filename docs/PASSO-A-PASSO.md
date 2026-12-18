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
| Pós-Fase 2 — Zabbix na análise | pronta | CPU/RAM medidas pelo agente Zabbix dentro da VM substituem a medição do hypervisor no dimensionamento |
| Fase 4 (adiantada) — Login | pronta | Login obrigatório (usuário/senha local) + SSO OpenID Connect: Microsoft 365/Entra ID, Google, Keycloak... |
| 3 — IA: análise automática + chat | pronta | LiteLLM, Ollama, Open WebUI, OpenAI (API compatível) ou Claude (API Anthropic); análise do ambiente com sugestões de melhoria ao conectar e todo dia; chat do Assistente com análise detalhada por VM |
| 3 — Recomendações acionáveis + 3.5 impacto | pronta | Card "Recomendações de ajuste" no dashboard e na VM: impacto no host, risco, "Executar agora" (aplica no hypervisor com aprovação registrada) e "Rejeitar" |
| 3 — Auto-apply + trava de segurança | a fazer | Política por VM para aplicar sozinho, com reversão automática se surgir incidente |
| Planejamento (antecipa a Fase 4) | pronta | Consolidação N+1 com economia por ano, previsão de capacidade, proteção contra sazonalidade, filtro por site e relatório em PDF |
| 4 — Polimento restante | a fazer | — |

Testes do backend: `cd backend && python -m pytest` (18 testes, conectores, Zabbix e IA mockados). Frontend: `cd frontend && npm run lint && npx next build`.

## 1. Instalar no servidor (Docker)

Pré-requisito: Docker com o plugin `compose`. Cerca de 300 MB de RAM em uso.

```bash
git clone https://github.com/sidneycavalcanti/optsentinel.git
cd optsentinel/infra
cp .env.example .env
```

Preencha no `.env` (os comandos de geração estão comentados no próprio arquivo):

- `POSTGRES_PASSWORD`: senha aleatória (ex.: `openssl rand -hex 16`).
- `APP_DB_PASSWORD`: senha do papel `os_app`, com que o app fala com o banco (ele não enxerga dados de outra empresa).
- `ENCRYPTION_KEY`: chave Fernet antiga. Continua necessária para migrar dados antigos.
- `MASTER_KEYS`: chave mestra (AES-256-GCM, uma chave por empresa embrulhada por ela). **Guarde-a fora do servidor**:
  sem ela as credenciais salvas não abrem mais.
- `PUBLIC_URL`: endereço https do app (links de e-mail e retorno do Google). `SMTP_*` para enviar e-mails;
  `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` para o botão "Entrar com Google" (opcionais).
- `WEBHOOK_TOKEN`: só se for receber incidentes por webhook.

Suba:

```bash
chmod 600 .env
docker compose -p optsentinel -f docker-compose.prod.yml up -d --build
```

Abra `http://<servidor>:8095`. Outra porta: `PORTA=9000` no `.env`.

O compose de produção não expõe banco nem backend: o navegador fala só com o frontend, que repassa `/api/*` ao backend (sem CORS, funciona atrás de proxy/Coolify). As migrações (`alembic upgrade head`) rodam sozinhas a cada subida.

**Atualizar** depois de um `git push`. **Antes de atualizar para a versão multiempresa (migration 0007), faça o
backup abaixo**: ela move tudo para a empresa 1 "Lab", recriptografa as credenciais e não tem volta (`downgrade` recusa).
Acrescente antes ao `.env` `APP_DB_PASSWORD` e `MASTER_KEYS`.

```bash
cd optsentinel && git pull && cd infra && docker compose -p optsentinel -f docker-compose.prod.yml up -d --build
```

**Backup do banco**: `docker exec optsentinel-db-1 pg_dump -U optsentinel optsentinel > optsentinel.sql` (mais o `.env`, por causa da `ENCRYPTION_KEY` e da `MASTER_KEYS`).

Para desenvolvimento local continua valendo o `docker-compose.yml` (hot-reload, simulador de vCenter com `--profile sim`), ver README.

## 2. Primeiro acesso e login

1. Abra o app: sem sessão, ele manda para `/login`.
2. **Criar conta**: em **Teste grátis por 30 dias** (`/cadastro`) informe empresa, e-mail e senha (mínimo 12
   caracteres; senhas que já vazaram são recusadas) e clique no link que chega por e-mail. Ou use **Cadastrar com
   Google**. Cada cadastro cria uma empresa nova, isolada das outras, em teste de 30 dias.
3. **Instalação que já existia**: a migração põe tudo na empresa 1 "Lab"; entre com o mesmo usuário e senha de antes
   (no campo E-mail) e troque a senha por uma de 12+ caracteres.
4. **Mais pessoas**: **Configurações → Usuários → Convidar** (papel `admin` ou `leitura`, que só consulta).
5. Trocar a senha ou **Sair de todos os dispositivos**: **Configurações → Minha senha**.

A sessão fica no servidor (cookie `__Host-` httpOnly, 12 h, revogável) e toda escrita leva token CSRF. Todas as rotas
`/api` exigem login, exceto `/api/health`, cadastro/convite e o webhook de incidentes, que usa o próprio token
(`X-Webhook-Token`; os incidentes vão para a empresa `TENANT_WEBHOOK`, padrão 1). Senhas são guardadas com Argon2id; tokens e segredos
(Proxmox, Zabbix, SSO) ficam criptografados no banco, nunca voltam para a tela e os campos têm o botão de olho para
conferir o que foi digitado.

### Login com Microsoft 365 (Entra ID)

1. Portal do Azure → **Microsoft Entra ID → Registros de aplicativo → Novo registro**.
   - Tipos de conta: *somente contas deste diretório*.
   - URI de redirecionamento, plataforma **Web**: `https://<endereço-do-app>/api/auth/sso/callback`.
     A Microsoft exige **https** (só aceita http para `localhost`): publique o app com um domínio e certificado,
     por exemplo pelo proxy do Coolify/Traefik ou Cloudflare Tunnel.
2. No registro criado, copie o **ID do aplicativo (cliente)** e o **ID do diretório (locatário)**.
3. **Certificados e segredos → Novo segredo do cliente**: copie o *valor* (só aparece uma vez).
4. No Optsentinel: **Configurações → Login único (SSO)** → *Microsoft 365 / Entra ID*. Preencha tenant, client ID,
   segredo e **Quem pode entrar** (domínios e/ou e-mails, ex.: `empresa.com.br`). Em **URL pública**, o endereço https
   do app. Salvar valida a configuração no provedor.
5. A tela de login passa a mostrar **Entrar com Microsoft 365**. O login local continua funcionando (acesso de emergência).

**Outros provedores** (Google, Keycloak, Authentik, Okta...): escolha *Outro (OpenID Connect)* e informe a URL do
emissor (ex.: `https://accounts.google.com`); o resto é igual.

## 3. Conectar o hypervisor

Menu **Conexões** → escolha o tipo.

- **Proxmox VE**: host (IP ou nome) e porta `8006`, usuário `usuario@pam` e senha, ou (recomendado) um API token: usuário `usuario@realm!nome-do-token` e, no campo senha, o segredo do token. O papel `PVEAuditor` basta para leitura; para usar "Executar agora" o token precisa também de `VM.Config.CPU` e `VM.Config.Memory` (ex.: papel `PVEVMAdmin`), senão a execução falha com 403 e o erro aparece no card. Desmarque "Verificar SSL" se o certificado for o autoassinado padrão. Na primeira coleta é importado o histórico que o Proxmox já guarda no RRD (até 30 dias, em pontos de 30 min), então a página de capacidade já sai com dados.
- **VMware vCenter/ESXi**: host, porta `443`, usuário e senha de leitura.
- **Hyper-V**: host com WinRM habilitado (porta `5985`/`5986`), usuário administrador local ou de domínio.

As VMs aparecem no **Dashboard** e as métricas são coletadas a cada 5 minutos (`METRICS_POLL_INTERVAL_MINUTES`).

Dica Proxmox: sem `qemu-guest-agent` nas VMs, a RAM medida é a do lado do host (inclui cache de disco da VM) e o IP da VM não é conhecido. Instalar o agente e o driver de balloon dá a medição real.

## 4. Conectar o Zabbix (incidentes e métricas de dentro das VMs)

1. No Zabbix: *Users → API tokens → Create API token* (um usuário com leitura dos grupos de hosts basta). Copie o token, ele só aparece uma vez.
2. No Optsentinel: menu **Configurações**.
   - **URL do Zabbix**: o endereço da interface web (ex.: `http://zabbix.local:8092`); o `/api_jsonrpc.php` é completado sozinho.
   - **Token de API**: cole o token.
   - **Verificar certificado SSL**: desmarque se for `http://` ou certificado autoassinado.
   - **Nomes diferentes**: quando o host no Zabbix não tem o mesmo nome da VM, uma linha por host, `nome-no-zabbix = nome-da-vm`. Ex.: `app-202 = appnew`.
3. **Testar e salvar**. A URL e o token são validados antes de salvar; a primeira busca traz os últimos 7 dias e depois roda a cada ciclo. **Buscar agora** força a busca.

Cada problema do Zabbix vira um incidente ligado à VM (ou host) pelo nome, IP ou pelo mapa acima. Incidentes que não casaram são reavaliados a cada busca, então editar o mapa depois corrige os antigos.

Além dos incidentes, o app puxa **CPU e RAM medidas pelo agente Zabbix dentro de cada VM** (itens `system.cpu.util`
e `vm.memory.util` dos templates *Linux/Windows by Zabbix agent*), com até 30 dias de histórico na primeira busca.
Isso importa porque o hypervisor mede a RAM pelo lado do host e conta o cache de disco da VM: no lab, a `appnew`
aparecia com 87% de RAM pelo Proxmox e 58% de verdade; a `ia-lab`, 101% contra 45%.

Alternativa em tempo real (webhook) e outras ferramentas: [`ZABBIX.md`](ZABBIX.md).

## 5. Usar a página Capacidade

Menu **Capacidade** mostra, para cada VM: tamanho atual → recomendado, média, P95 e pico de CPU/RAM, justificativa, confiança e avisos; no host, a razão vCPU:núcleo físico e a RAM alocada, antes e depois das recomendações. As regras seguem o usual de mercado (VMware Aria, AWS Compute Optimizer, Turbonomic) e estão explicadas no fim da página. Nada é aplicado sozinho: aplicar é feito pelo card de recomendações (5.2). Filtre por **site** (campo Site da conexão) e escolha a janela: 7, 30, 90 dias ou 1 ano.

**De onde vêm os números**: o card *Fontes de dados desta análise*, no topo, mostra o que veio do hypervisor, quais
VMs usam a medição do agente Zabbix e quantos incidentes do Zabbix entraram (nas VMs e nos hosts). Em cada VM, ao
lado de média/P95/pico, aparece a fonte daquele recurso: **agente Zabbix** (destacado) ou o nome do hypervisor.
Quando há pelo menos 1 dia de dados do agente, ele tem prioridade. Incidentes do período entram na justificativa.

**Sazonalidade (hotelaria)**: uma redução nunca deixa o maior pico do último ano (média de 15 min) passar de 90% do novo tamanho. Assim, o pico da alta temporada passada segura a VM do PMS/reservas, mesmo que o último mês tenha sido fraco. Com menos de 60 dias de histórico, toda redução sai com o aviso "sem uma alta temporada".

**Consolidação e economia**: por cluster (ou por host isolado), quantos hosts o ambiente precisa hoje e depois das recomendações, sempre com 1 host de reserva (N+1), e quais hosts podem ser liberados. A economia por ano vem de **Configurações → Custos**: licença por núcleo físico/ano (vSphere, Windows Server Datacenter) e custo fixo por host/ano (energia, refrigeração, suporte). Reduzir vCPU de VMs não reduz a licença sozinho; a economia só aparece quando um host inteiro sai.

**Previsão de capacidade**: para cada host, a tendência do uso real (soma das VMs, nos últimos 6 meses) e em quantos meses chega a 90% da RAM e dos núcleos. Vermelho: menos de 3 meses; amarelo: menos de 12. Precisa de 14 dias de dados.

## 5.1 Relatório mensal (PDF)

Menu **Relatório**: resumo, consolidação e economia, previsão, os 5 equipamentos com mais incidentes, alocação dos hosts e as recomendações e decisões do período (quem aprovou ou rejeitou). Escolha o site e o período e clique em **Imprimir / salvar PDF**; a impressão sai sempre em fundo claro.

## 5.2 Recomendações de ajuste (Executar agora)

A cada coleta (e no botão **Recalcular**) o dimensionamento da página Capacidade vira recomendações no card **Recomendações de ajuste** do Dashboard e da página da VM. Cada uma já vem com o **impacto calculado** sobre o host (RAM alocada e razão vCPU:pCPU antes → depois, reinício necessário) e um **risco** (baixo/médio/alto).

- **Bloqueada**: o host não tem RAM livre (ou núcleos) para o novo tamanho, com o motivo escrito ("host X só tem 2 GB livres, faltam 4 GB"). Não pode ser executada.
- **Executar agora** → **Confirmar no hypervisor**: registra quem aprovou e quando, e só depois aplica (`qm set` no Proxmox, `ReconfigVM_Task` no vCenter, `Set-VMProcessor`/`Set-VMMemory` no Hyper-V). O Optsentinel **nunca reinicia a VM**:
  - Proxmox sem hotplug de CPU/memória: a mudança fica pendente e o status vira "Aplica no próximo reinício".
  - vCenter sem hot-add e Hyper-V (CPU): o hypervisor recusa com a VM ligada; o erro aparece no card (status "Falhou"). Desligue a VM numa janela e execute de novo, ou aplique manualmente.
- **Rejeitar** também fica registrado. Depois de aplicar ou rejeitar, a VM não recebe nova sugestão por 7 dias.
- **Histórico** mostra as aplicadas, rejeitadas e com falha (trilha de auditoria).

## 6. Conectar uma IA (análise e Assistente)

**Configurações → Inteligência artificial**. Os botões de atalho preenchem a URL:

| Atalho | URL | Chave |
|--------|-----|-------|
| LiteLLM | `http://litellm:4000/v1` (mesmo servidor, ver abaixo) | master key ou virtual key do LiteLLM |
| Ollama | `http://IP-DO-OLLAMA:11434/v1` | nenhuma |
| Open WebUI | `http://IP-DO-OPENWEBUI:3000/api` | Open WebUI → Configurações → Conta → Chaves de API |
| OpenAI | `https://api.openai.com/v1` | platform.openai.com |
| Claude (Anthropic) | vazio (usa `https://api.anthropic.com/v1`) | console.anthropic.com |

Depois: **Carregar modelos** → escolha o modelo → **Testar e salvar** (faz uma chamada curta de teste antes de salvar).

**LiteLLM no mesmo servidor**: o backend precisa estar na rede Docker do LiteLLM. Suba com o arquivo extra
(`LITELLM_NETWORK` no `.env` se a rede não se chamar `ia`):

```bash
docker compose -p optsentinel -f docker-compose.prod.yml -f docker-compose.litellm.yml up -d --build
```

A master key do LiteLLM: `docker exec litellm printenv LITELLM_MASTER_KEY` (melhor ainda: crie uma virtual key só
para o Optsentinel, se o LiteLLM tiver banco configurado). Use o modelo `auto` ou um específico do `config.yaml`.

**O que a IA faz**

- **Análise automática**: logo ao conectar e todo dia às 6h (Brasília; ajuste com `IA_ANALISE_CRON`, em UTC), gera a
  análise do ambiente: resumo da saúde, **sugestões de melhoria priorizadas** com os números que as comprovam, ação
  segundo boas práticas e risco, correlações entre uso e incidentes e lacunas de monitoramento. Aparece no
  **Dashboard** (card *Análise da IA*, com *Analisar agora*).
- **Assistente** (menu): chat sobre o ambiente. Cada pergunta leva o contexto atual (hosts, VMs, uso com a fonte,
  cálculo de capacidade, incidentes). Citando o nome de uma VM, entra também o detalhe dela (série diária de 14 dias
  e incidentes de 30 dias). Na página de cada VM, **Analisar com IA** abre o chat com essa pergunta pronta.
- A IA recebe só o resumo do ambiente, nunca senhas ou tokens. Ela não executa mudanças: propõe passos e riscos.
  Com IA de nuvem, os nomes das VMs e os números saem para o provedor; com Ollama/LiteLLM local, ficam no lab.
- Uma análise completa leva de 30 s a 2 min, conforme o modelo.

## 7. Problemas comuns

| Sintoma | Causa / solução |
|---------|-----------------|
| "falha ao conectar" no Proxmox pelo nome público | Proxy/Cloudflare na frente da porta 8006: use o IP interno |
| Zabbix "Site not available" | A URL está passando por um proxy que exige o nome do site; use o IP:porta da interface web |
| Incidentes sem VM | Nome do host no Zabbix diferente do da VM: preencha "Nomes diferentes" em Configurações |
| RAM da VM acima de 100% | Medição pelo host no Proxmox; use o agente Zabbix (seção 4) ou o qemu-guest-agent (seção 3) |
| VM continua com fonte "Proxmox" com Zabbix configurado | O host no Zabbix não casou com a VM (preencha "Nomes diferentes") ou não tem os itens `system.cpu.util`/`vm.memory.util` do agente |
| Esqueci a senha do administrador | `docker exec optsentinel-backend-1 python -c "from app.core.db import SessionLocal; from app.core.auth import salvar_usuario; salvar_usuario(SessionLocal(), 'admin', 'NOVA-SENHA')"` |
| "Entrar com Microsoft" volta com erro de redirect URI | A URI cadastrada no Entra precisa ser idêntica (https, mesmo host) a `URL pública` + `/api/auth/sso/callback` |
| IA: "não consegui listar os modelos" com LiteLLM | O backend não está na rede do LiteLLM: suba com `-f docker-compose.litellm.yml` |
| IA: resposta demora ou dá timeout | Modelo local lento ou grande; use um menor ou um de nuvem pelo LiteLLM (limite de 3 min por resposta) |
| Conexões não abrem após reinstalar | `ENCRYPTION_KEY` diferente da usada para salvar; restaure o `.env` antigo |
