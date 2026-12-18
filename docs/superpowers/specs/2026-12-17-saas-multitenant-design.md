# OptSentinel SaaS — multi-tenant, licença, cobrança e agente de desbloqueio

Data: 17/12/2026 · Estado: aprovado no brainstorming

## Objetivo

Transformar o OptSentinel (hoje self-hosted, um cliente) em produto SaaS:

- Cadastro self-service (conta Google ou e-mail/senha).
- Trial de 30 dias com tudo liberado.
- Depois disso, cobrança por VM (Pix, boleto ou cartão recorrente, via Asaas).
- Sem pagamento, o acesso é bloqueado. O desbloqueio é automático pelo webhook do gateway, e um agente de chat (n8n + IA) cuida das exceções.
- A IA é por chave própria do cliente (grátis) ou a nossa, como add-on pago.
- O dono do produto tem um painel com todas as empresas, para uso em último caso.

## Decisões

| Tema | Decisão |
|---|---|
| Coleta | **Coletor local** no cliente (container). Só faz HTTPS de saída para a nuvem. As credenciais do hypervisor ficam só nele. |
| Gateway | **Asaas**: Pix, boleto e cartão recorrente, webhook, sandbox. |
| Hospedagem | **Lab (.202) agora**, exposto por HTTPS num subdomínio, com o Asaas em sandbox. **VPS antes do 1º cliente pagante**, com o mesmo compose. |
| Arquitetura | **Monólito multi-tenant**: tabelas compartilhadas com `tenant_id` + **RLS no Postgres**. Billing, licença, agente e painel do dono são módulos do mesmo FastAPI. |
| Coletor | É a mesma imagem do backend em "modo coletor", reaproveitando `connectors/` (VMware, Proxmox, Hyper-V). |
| E-mail | SMTP genérico. O padrão é Brevo (plano grátis). |
| Login | Google OAuth da plataforma (um cliente OAuth do OptSentinel no `.env`) + e-mail/senha com confirmação. O SSO OIDC por empresa (Microsoft 365) que já existe continua. |
| Agente | Widget de chat no app, inclusive na tela de bloqueio. O widget chama um webhook do n8n, que chama a IA, e a IA usa as tools `/api/agente/*`. WhatsApp fica para depois. |
| Lab atual | Vira o tenant nº 1 ("Lab"), com os dados migrados. |

## Modelo de negócio (valores editáveis pelo dono na tabela `precos`)

- **Trial**: 30 dias, sem cartão, tudo liberado, inclusive a IA OptSentinel com cota reduzida. Limite de 100 VMs.
- **Plano**: R$ 5 por VM por mês, **mínimo de R$ 149 por mês**. A quantidade cobrada é o **pico de VMs ativas no ciclo** (registrado em `uso_diario`). Hosts e clusters não são cobrados.
- **Anual**: paga 10 meses e leva 12.
- **IA**:
  - **Chave própria** (OpenAI, Anthropic, Ollama ou LiteLLM do cliente): sem custo.
  - **IA OptSentinel**: +R$ 1,50 por VM por mês, mínimo de R$ 49, com cota mensal de análises e de mensagens. Acima da cota, o uso fica limitado até o próximo ciclo, sem cobrança extra.
- **Fatura**: `max(149, pico × 5)` + (se `ia_propria`) `max(49, pico × 1,50)`. O valor da assinatura no Asaas é atualizado antes de cada ciclo.
- **Inadimplência**: 7 dias de carência com aviso no painel e por e-mail, depois bloqueio.
- **Bloqueio**: o painel mostra só a tela de bloqueio.
  - O coletor ainda é aceito por 15 dias.
  - Os dados ficam guardados por 60 dias, com aviso no dia 45, e depois são apagados.

## Arquitetura

```
[Cliente: rede interna]                         [Nuvem OptSentinel]
 vCenter/Proxmox/Hyper-V                         Next.js (app + /owner + widget de chat)
        ↑ API local                                     ↓
 coletor (container) ── HTTPS de saída ──►  FastAPI  ── Postgres/Timescale (tenant_id + RLS)
   - token do coletor (por tenant)           ├ /api/coletor/*   ingestão + fila de comandos
   - credenciais do hypervisor SÓ aqui       ├ /api/billing/*   ◄── webhook do Asaas
   - puxa comandos (reconfigure)             ├ /api/owner/*     painel do dono
                                             └ /api/agente/*    ◄── n8n (token de serviço)
```

### Coletor
- Tem uma tela web local (porta interna do cliente) onde se cadastram as conexões de hypervisor. As credenciais ficam criptografadas no volume do coletor.
- A cada N minutos coleta inventário e métricas e faz `POST /api/coletor/ingest` (Bearer = token do coletor).
- A cada 30 s faz `GET /api/coletor/comandos`, confere a assinatura Ed25519 de cada comando, executa o `reconfigure` localmente **só se o cliente ligou a execução na tela local** e responde `POST /api/coletor/comandos/{id}/resultado`. Com a execução desligada, responde `recusado_somente_leitura`.
- Nunca recebe conexão de entrada.
- Envia a própria versão no header. Se estiver desatualizado, a nuvem responde com aviso.

### Licença
- Um middleware em todas as rotas do app lê `tenants.estado`.
  - `bloqueado`/`cancelado` → **402** com o motivo, e o front mostra a tela de bloqueio.
  - Exceções: `/api/auth/*`, `/api/billing/*`, `/api/assinatura/*`, a sessão do widget do agente e a ingestão do coletor (até 15 dias após o bloqueio).

## Dados

### Tabelas novas
- `tenants`: id, nome, documento (CPF/CNPJ), email_cobranca, `estado` (trial | ativo | carencia | bloqueado | cancelado), `trial_ate`, `pago_ate`, `bloqueado_em`, `ia_propria` (bool), `asaas_customer_id`, `asaas_subscription_id`, `limite_vms_trial` (100), `ciclo` (mensal | anual), criado_em.
- `usuarios`: id, tenant_id (nulo para o papel `dono`), email (único), senha_hash (nulo quando só usa Google), google_sub, papel (`admin` | `leitura` | `dono`), email_confirmado, totp_secret (obrigatório para `dono`), criado_em. Substitui `app_settings["usuarios"]`.
- `coletores`: id, tenant_id, nome, token_hash, ultimo_contato, versao, revogado.
- `comandos`: id, tenant_id, coletor_id, tipo (`reconfigure`), payload (json), estado (pendente | enviado | ok | erro), resultado, criado_em, atualizado_em.
- `uso_diario`: tenant_id, dia, vms_ativas. A chave primária é (tenant_id, dia).
- `faturas`: id, tenant_id, asaas_payment_id (único), valor, vencimento, estado, forma (pix | boleto | cartao), link, pago_em.
- `eventos_conta`: id, tenant_id, tipo, detalhe (json), origem (`webhook_asaas` | `agente` | `dono` | `sistema` | `usuario`), criado_em.
- `webhooks_asaas`: id do evento (único), tipo, recebido_em, processado. Serve para a idempotência.
- `liberacoes_provisorias`: tenant_id, ciclo (pago_ate de referência), criado_em. Tem chave única por (tenant_id, ciclo).
- `precos`: chave, valor. Valores iniciais: `vm_mes=5`, `minimo_mes=149`, `ia_vm_mes=1.5`, `ia_minimo_mes=49`, `trial_dias=30`, `trial_vms=100`, `carencia_dias=7`, `retencao_dias=60`, `aviso_retencao_dia=45`, `coletor_pos_bloqueio_dias=15`, `anual_meses_pagos=10`, `cota_ia_analises`, `cota_ia_mensagens`.

### Tabelas atuais
`hypervisor_connections`, `hosts`, `virtual_machines`, `metrics`, `incidents`, `recommendations` e `app_settings` ganham `tenant_id NOT NULL` e uma política RLS:

```sql
ALTER TABLE x ENABLE ROW LEVEL SECURITY;  -- sem FORCE: o app conecta como os_app, que não é dono
CREATE POLICY tenant_isolamento ON x USING (tenant_id = NULLIF(current_setting('app.tenant', true), '')::int) WITH CHECK (mesma condição);
```

- O usuário de banco do app **não** é dono das tabelas: as migrations rodam com outro papel. Assim o RLS vale de verdade.
- Cada request faz `SET LOCAL app.tenant = <tenant da sessão>`.
- Os jobs (scheduler) iteram por tenant e setam o tenant em cada passo.
- O painel do dono usa um papel de banco com `BYPASSRLS`, só nas rotas `/api/owner/*`.
- A migration cria o tenant 1 "Lab" (estado `ativo`, sem cobrança) e atribui a ele todas as linhas existentes. Os usuários de `app_settings` viram linhas em `usuarios`.

## Máquina de estados

```
cadastro ──► trial ──(trial_ate vencido, sem pagamento)──► bloqueado
               └──(webhook PAYMENT_CONFIRMED/RECEIVED)──► ativo
ativo ──(fatura vencida)──► carencia ──(carencia_dias)──► bloqueado
carencia/bloqueado ──(webhook PAYMENT_CONFIRMED/RECEIVED)──► ativo (pago_ate = fim do ciclo)
qualquer ──(dono)──► qualquer
bloqueado ──(retencao_dias)──► dados apagados (aviso por e-mail no aviso_retencao_dia)
```

- Uma única função `licenca.transicionar(tenant, novo_estado, origem, detalhe)` muda o estado e grava em `eventos_conta`. Nenhum outro código altera `tenants.estado`.
- Um job diário (APScheduler) faz:
  - as transições por data;
  - a gravação de `uso_diario`;
  - a reconciliação das faturas em aberto com a API do Asaas (para webhook perdido);
  - os avisos por e-mail (trial a 7, 3 e 1 dia do fim, fatura vencida, retenção);
  - a atualização do valor da assinatura antes do próximo ciclo.

## Cobrança (Asaas)

- **Assinar**: cria o customer e a subscription no Asaas com a forma escolhida.
  - **Cartão**: checkout/link do Asaas. **O cartão nunca passa pelo nosso servidor.**
  - **Pix/boleto**: a cobrança do ciclo traz QR code, copia-e-cola e PDF, mostrados na tela.
- **Webhook** `POST /api/billing/asaas/webhook`:
  1. valida o header `asaas-access-token` contra `ASAAS_WEBHOOK_TOKEN`;
  2. descarta o evento repetido (`webhooks_asaas`);
  3. **busca a cobrança na API do Asaas** e confere tenant, valor e status (não confia só no corpo);
  4. atualiza `faturas` e chama `transicionar` quando for o caso.
- **Eventos tratados**: `PAYMENT_CREATED`, `PAYMENT_CONFIRMED`, `PAYMENT_RECEIVED`, `PAYMENT_OVERDUE`, `PAYMENT_REFUNDED`, `PAYMENT_DELETED`, `SUBSCRIPTION_DELETED`. Os eventos fora de ordem são resolvidos pelo estado atual da cobrança na API.
- **Variáveis de ambiente**: `ASAAS_API_URL` (sandbox ou produção), `ASAAS_API_KEY`, `ASAAS_WEBHOOK_TOKEN`.

## Agente de desbloqueio

- **Widget**: fica no app, inclusive na tela de bloqueio. Envia `{sessao_widget, mensagem}` para o webhook do n8n.
  - A `sessao_widget` é um token assinado pelo backend que carrega o `tenant_id`.
  - O n8n repassa esse token em todas as chamadas a `/api/agente/*`, junto com `X-Service-Token`.
  - **O tenant sempre vem do token, nunca do texto do usuário.**
- **Tools** (lista fechada; o prompt do agente proíbe prometer qualquer coisa fora dela):
  - `status`: estado, vencimento e faturas em aberto.
  - `segunda_via`: link, Pix copia-e-cola ou PDF do boleto.
  - `trocar_forma`: muda a forma de pagamento da assinatura.
  - `reconsultar_pagamento`: consulta a cobrança no Asaas e, se estiver paga, aplica o mesmo processamento do webhook.
  - `liberacao_provisoria`: estado `ativo` por 3 dias.
    - Só é permitida se houver fatura emitida e em aberto e se o tenant não tiver usado uma no ciclo.
    - A trava é a chave única em `liberacoes_provisorias`.
    - Se o pagamento não cair em 3 dias, o job diário volta o tenant para `bloqueado`.
  - `abrir_chamado`: manda mensagem no Telegram do dono com o tenant e o resumo.
- **Não existe tool para marcar como pago.**
- **Limites**: 20 mensagens por minuto por sessão. Todas as chamadas de tool gravam `eventos_conta` com origem `agente`.
- **IA do agente**: o LiteLLM do lab (modelo `auto`).

## IA como add-on

- `ia_propria = false`: a tela de IA em `/settings` funciona como hoje (chave e endpoint do cliente, por tenant).
- `ia_propria = true`: o backend usa o LiteLLM da plataforma e conta as análises e mensagens do ciclo. Acima da cota, responde 429 com a mensagem "cota do ciclo atingida".
- No trial, a IA OptSentinel fica ligada com a cota de trial.

## Telas

- `/cadastro`: "Entrar com Google" ou e-mail e senha, mais o nome da empresa.
  - **Google**: o primeiro acesso cria o tenant `trial` e o usuário `admin`. Os acessos seguintes só fazem login. Um e-mail pertence a uma só empresa.
  - **E-mail**: o link de confirmação (Brevo) libera o primeiro login.
- **Onboarding**:
  1. gerar o token do coletor;
  2. copiar o `docker run` pronto;
  3. esperar o primeiro contato, que é mostrado ao vivo.
- **Faixa no topo** durante o trial e a carência: dias restantes e o botão Assinar.
- `/assinatura`:
  - pico atual de VMs e valor calculado;
  - opção da IA OptSentinel;
  - ciclo mensal ou anual;
  - forma de pagamento;
  - faturas e links.
- `/settings`: aba Usuários (convidar por e-mail, papéis) e aba Coletores (listar, revogar, gerar token).
- **Tela de bloqueio**: motivo, valor, botões Pix, boleto e cartão, e o widget do agente aberto.
- `/owner` (papel `dono`, 2FA TOTP obrigatório):
  - lista de empresas (estado, VMs, MRR, último contato do coletor, dias de trial);
  - detalhe da empresa (eventos, faturas, coletores);
  - edição de `precos`;
  - ações (estender trial, forçar estado, desconto, entrar como leitura), todas gravadas com origem `dono`.

## Segurança e criptografia

**Alvo**: OWASP ASVS 5.0 nível 2 em todo o app, e nível 3 em autenticação, billing e painel do dono.

**Em trânsito**
- TLS 1.3 (1.2 só com suítes AEAD/ECDHE) no proxy, HSTS com `preload` e redirect de HTTP para HTTPS.
- O coletor fala com a nuvem só por TLS 1.3, com a cadeia validada (nunca `verify=False`).

**Senhas e login**
- Hash **Argon2id** (`argon2-cffi`, parâmetros do OWASP: m=19 MiB, t=2, p=1). O scrypt atual é refeito em Argon2id no próximo login bem-sucedido.
- **Passkeys (WebAuthn)** como opção para todos os usuários.
  - **Obrigatórias para o papel `dono`**, com TOTP como reserva.
  - Os códigos de recuperação são guardados com hash.
- Senha: mínimo de 12 caracteres e checagem contra vazamentos (HIBP por k-anonymity, enviando só o prefixo do SHA-1). Não há regra de "trocar a cada N dias" (NIST SP 800-63B).
- Bloqueio progressivo por conta e por IP, que já existe e será estendido ao multi-tenant.
- **Google OAuth/OIDC**: Authorization Code + **PKCE**, `state` e `nonce` validados, `email_verified` exigido.

**Sessões**
- Cookie `__Host-os_sessao` (`Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`).
- Vira **sessão com registro no servidor** (tabela `sessoes` com id aleatório de 256 bits e hash), para permitir "sair de todos os dispositivos" e revogar sessões quando o dono bloqueia um tenant.
- O id da sessão é trocado no login e na elevação de privilégio. A sessão expira por inatividade (12 h) e tem duração máxima de 7 dias.
- CSRF: a checagem de Origin atual continua, mais um token double-submit nos POSTs sensíveis.

**Dados em repouso (segredos)**
- O Fernet atual (AES-128-CBC + HMAC) é trocado por **AES-256-GCM com envelope encryption**:
  - cada tenant tem a sua **DEK** (chave de dados);
  - a DEK é guardada cifrada por uma **KEK** mestra, que hoje fica no `.env`/Docker secret e depois pode ir para KMS/Vault;
  - cada valor cifrado leva o prefixo da versão da chave, o que permite **rotacionar** a KEK sem decifrar tudo de uma vez;
  - o AAD (dado autenticado associado) inclui tenant_id e campo, para que um segredo copiado para outro tenant não decifre.
- Os segredos do lab (cifrados em Fernet) são cifrados de novo na migration.
- **Tokens** (coletor, convite, recuperação, sessão) são gerados com `secrets.token_urlsafe(32)` e guardados **só como hash SHA-256**. O token aparece uma única vez na tela.

**Coletor (ponta mais sensível, porque executa mudanças na infraestrutura do cliente)**
- As credenciais do hypervisor ficam **só no coletor**, cifradas com AES-256-GCM e uma chave local do volume. A nuvem nunca as recebe.
- **Comandos assinados com Ed25519**:
  - a nuvem assina cada `reconfigure` com uma chave privada que fica separada da API;
  - o coletor confere a assinatura contra a chave pública fixada na instalação, e também o `tenant_id`, a validade (5 min) e o nonce;
  - com isso, quem invadir o banco ou a API **não consegue** mandar o coletor alterar VMs.
- Por padrão o coletor fica em modo "somente leitura". Execução de comandos é uma chave que **o cliente liga na tela local do coletor**, e não na nuvem.
- A ingestão leva `timestamp` e nonce (anti-replay). O coletor pode ser revogado no painel, o que tem efeito imediato.

**Isolamento e banco**
- RLS sem `FORCE` (com `FORCE`, as migrations também ficariam presas ao RLS e não conseguiriam mexer nos dados) e com papéis separados. O app nunca conecta como dono das tabelas: `os_migrate` (dono do schema), `os_app` (sujeito ao RLS) e `os_owner` (`BYPASSRLS`, usado só em `/api/owner/*` e com auditoria).
- Backups cifrados (`age`), com retenção definida e teste de restauração.

**Integrações**
- **Webhook do Asaas**:
  - token no header comparado em tempo constante;
  - allowlist dos IPs do Asaas;
  - nova consulta à cobrança na API;
  - idempotência.
- **n8n → `/api/agente/*`**: token de serviço com escopo só para essas rotas, rotacionável. A sessão do widget é um token assinado de curta duração (30 min).
- **Saída do servidor (anti-SSRF)**: URLs de IA personalizadas e de webhooks não podem apontar para IPs internos da nuvem. O LiteLLM da plataforma não é exposto.

**Aplicação**
- **Cabeçalhos**:
  - CSP estrita com nonce (sem `unsafe-inline`);
  - `frame-ancestors 'none'`;
  - `X-Content-Type-Options`;
  - `Referrer-Policy`;
  - `Permissions-Policy`;
  - COOP/CORP.
- Rate limit por IP, por usuário e por tenant: login, cadastro, agente e API.
- **Auditoria**: `eventos_conta` só aceita inserção (o papel `os_app` não tem UPDATE nem DELETE nela). Há um log de acesso do dono a dados de tenants.
- **Supply chain**: dependências com versão fixa e hash, `pip-audit`, `npm audit`, **Trivy** nas imagens, **gitleaks** contra segredos no git e imagens base mínimas, sem root.
- **LGPD**: exportação dos dados do tenant, exclusão sob pedido e apagamento automático por retenção. Os dados pessoais coletados são o mínimo (nome, e-mail e documento para a nota).

## Erros e casos de borda

- **Webhook**: idempotente e conferido na API. Se um webhook se perder, a reconciliação diária resolve.
- **Coletor**:
  - sem contato há mais de 1 h: aviso no painel do cliente e no do dono;
  - token revogado: 401;
  - trial acima de 100 VMs: só as primeiras 100 são ingeridas (por nome, em ordem estável) e aparece um aviso.
- **Comando** (`reconfigure`) sem resposta em 10 min: vira `erro` e a recomendação volta para `aguardando_aprovacao`.
- **Asaas fora do ar na assinatura**: erro claro na tela, e nada muda de estado.
- **E-mail** que já pertence a outra empresa: o cadastro é recusado com a orientação de pedir convite ao admin.

## Testes

- **Isolamento**: com o filtro de tenant removido no código, o tenant A ainda não lê nem altera dados do B. Isso prova o RLS.
- **Licença**: todas as transições, com relógio simulado.
- **Webhook**: fixtures do Asaas, evento duplicado, fora de ordem, token inválido e valor divergente.
- **Fatura**: mínimo, pico, IA e anual.
- **Coletor**: ingestão e fila de comandos ponta a ponta com conector mock, token revogado e limite do trial.
- **Agente**: cada tool, a segunda liberação provisória (deve ser recusada) e a tentativa de agir em outro tenant.
- **Segurança**:
  - comando com assinatura Ed25519 inválida, expirada ou de outro tenant é recusado pelo coletor;
  - segredo cifrado de um tenant não decifra em outro (AAD);
  - a rotação da KEK mantém os dados legíveis;
  - a sessão revogada é recusada;
  - o hash scrypt é migrado para Argon2id no login;
  - webhook vindo de IP fora da allowlist é recusado.
- **Sandbox Asaas**: cadastro → trial vencido → Pix pago → desbloqueio automático.

## Ordem de implementação (um plano por item)

1. **Multi-tenant + cadastro + base de segurança**:
   - tabelas `tenants`, `usuarios` e `sessoes`;
   - `tenant_id` + RLS com papéis separados;
   - migração do Lab;
   - Argon2id;
   - AES-256-GCM com envelope (e nova cifragem do Fernet);
   - Google OIDC com PKCE + e-mail/senha + Brevo;
   - convites;
   - cookie `__Host-` e CSP.
2. **Coletor**: modo coletor da imagem, tela local, ingestão, fila de comandos, onboarding.
3. **Licença e bloqueio**: máquina de estados, job diário, middleware 402, tela de bloqueio, faixa do trial.
4. **Asaas**: assinatura, webhook, reconciliação, `/assinatura`.
5. **Agente**: `/api/agente/*`, widget, workflow n8n.
6. **IA add-on**: cotas e roteamento para o LiteLLM da plataforma.
7. **Painel do dono**: `/owner`, 2FA, `precos`.

## Fora do escopo (por enquanto)

- WhatsApp no agente.
- Nota fiscal automática (o Asaas emite, mas configurar fica depois).
- Isolamento por schema ou instância por cliente.
- Migração para VPS (é tarefa de deploy, antes do 1º cliente pagante).
