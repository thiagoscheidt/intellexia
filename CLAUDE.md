# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Visão Geral

**IntellexIA** é uma plataforma de automação jurídica com IA, focada em **direito trabalhista e previdenciário** (especialmente casos de FAP — Fator Acidentário de Prevenção). O sistema gerencia processos judiciais, analisa documentos, gera petições e oferece uma base de conhecimento consultável via agentes de IA.

### Quadro de tarefas (Trello)

O quadro deste projeto é o **Quadro IntellexIA** — https://trello.com/b/3jm2AruF (id curto `3jm2AruF`).
Há MCP do Trello configurado: ao consultar, criar ou mover cartões deste projeto, use **esse** quadro; não pergunte qual é nem crie quadro novo.

---

## Stack Tecnológico

| Camada     | Tecnologia                                     |
| ---------- | ---------------------------------------------- |
| Backend    | Python 3.11–3.13 + Flask 3.1                   |
| ORM        | SQLAlchemy via Flask-SQLAlchemy                |
| LLM        | OpenAI (GPT-4o-mini, GPT-5-mini) via LangChain |
| Vector DB  | Qdrant (busca semântica) + FAISS (local)       |
| Full-text  | Meilisearch                                    |
| Documentos | Docling, PyMuPDF, pdfplumber, python-docx      |
| DB Dev     | SQLite (`instance/intellexia.db`)              |
| DB Prod    | MySQL 8.0 (via `pymysql`)                      |
| Infra      | Docker Compose (MySQL + Qdrant + Meilisearch)  |
| Frontend   | Jinja2 + AdminLTE 4 + Bootstrap 5              |
| Deps       | `uv` (não use `pip` diretamente)               |

---

## Comandos de Desenvolvimento

```bash
# Subir infra (MySQL, Qdrant, Meilisearch)
docker compose -f docker/docker-compose.yml up -d

# Instalar dependências
uv sync

# Rodar aplicação (dev — SQLite, debug ativo, cria tabelas automaticamente)
uv run python main.py
# ou
uv run flask run

# Produção (MySQL + Gunicorn)
uv run gunicorn -w 4 -b 127.0.0.1:8000 wsgi:app
```

### Testes

Não há framework de testes configurado. Os arquivos em `tests/` e `scripts/tests/` são **scripts executáveis** que importam `main.app` e usam `app.test_client()` / `app.app_context()`. Rode-os individualmente:

```bash
uv run python tests/test_dashboard.py
uv run python scripts/tests/test_document_extractor.py --knowledge-id 123
```

### Migrations

**Não há Alembic.** Cada migração é um script Python isolado em `database/` (ex.: `add_fap_reason_column.py`, `add_benefits_table.py`). Rode manualmente com `uv run python database/<script>.py`. Para recriar do zero: `uv run python database/recreate_database.py` (APAGA TUDO). Novas migrations seguem este padrão de script standalone.

**Checklist mínimo para todo script de migration:**

1. Nome descritivo em `database/` — prefixo `add_*`, `alter_*` ou `remove_*`.
2. Executar dentro de `with app.app_context():`.
3. Verificar existência prévia (coluna/tabela/índice) para garantir idempotência.
4. Emitir mensagens claras de sucesso e erro.

---

## Estrutura de Diretórios

```
intellexia/
├── app/
│   ├── agents/                  # Agentes de IA
│   │   ├── core/                # FileAgent (upload OpenAI)
│   │   ├── document_processing/ # Extração e análise de documentos
│   │   ├── knowledge_base/      # RAG: roteamento, query, ingestão
│   │   ├── legal_drafting/      # Geração de petições
│   │   └── fap/                 # Classificador/gerador de seções FAP
│   ├── blueprints/              # Rotas Flask (uma pasta por módulo)
│   ├── services/                # Camada de serviços (orquestração)
│   ├── middlewares.py           # Auth + context processors
│   ├── models.py                # Modelos SQLAlchemy (~2100 linhas)
│   ├── prompts/                 # Prompts de agentes
│   └── utils/                   # timezone.py (SP_TZ), document_utils.py
├── database/                    # Scripts de migration (não-Alembic)
├── docker/                      # docker-compose.yml + configs
├── docs/                        # Documentação funcional (40+ .md)
├── scripts/                     # Scripts utilitários + scripts/tests/
├── templates/                   # Jinja2 (AdminLTE)
├── static/                      # Assets
├── tests/                       # Scripts de teste standalone
└── main.py                      # Entry point — define `app` Flask
```

**Código legado (evitar modificar; consulte antes de reutilizar):**
- `app/routes.py` — antiga, substituída por blueprints. Mantém apenas `/api/health` e rota de teste.
- `app/routes_backup.py`, `old/` — arquivos históricos sem uso ativo.
- `agent_document_generator.py` (raiz) — agente FAP legado, ainda importado por `petitions.py` para geração de petições FAP via python-docx. Funcional mas não evoluir.

**Estado dos módulos:**

| Módulo | Estado | Observação |
|---|---|---|
| cases, knowledge_base, fap_panel, fap_reasons | **Estável** | Código limpo, sem TODOs |
| documents, petitions, clients, lawyers, courts, benefits | **Estável** | CRUD simples, funcional |
| process_panel, disputes_center, fap_review | **Em desenvolvimento ativo** | Lógica complexa, bem estruturada |
| assistant | **Limitado** | Pattern-matching apenas — não usa agentes de IA |

---

## Arquitetura da Aplicação

### Entry Point e Configuração

`main.py` carrega `.env` manualmente (não usa `python-dotenv` em runtime), define timezone global `America/Sao_Paulo`, escolhe SQLite/MySQL via `ENVIRONMENT`, e registra **todos os blueprints** e middlewares. Instâncias de teste/scripts que precisam do contexto Flask devem fazer `from main import app` e usar `with app.app_context():`.

### Blueprints Registrados

`auth`, `dashboard`, `cases`, `clients`, `lawyers`, `courts`, `benefits`, `documents`, `petitions`, `assistant`, `tools`, `settings`, `knowledge_base`, `admin_users`, `access_audit`, `process_panel`, `disputes_center`, `case_comments`, `fap_reasons`, `fap_panel`, `fap_review`, `docs`, `communications`, `dou`, `jurisprudence`, `process_knowledge`, `public_api`, `minha_api`, `prompt_library`, `fap_review_arquivos`. Cada um em `app/blueprints/<nome>.py`, expondo `<nome>_bp`.

**Função de cada blueprint:**

| Blueprint | Prefixo de rota | Função |
|---|---|---|
| `auth` | `/` | Login, logout, registro |
| `dashboard` | `/` | Dashboard com estatísticas gerais |
| `cases` | `/cases` | Gestão de casos, templates, KB por caso |
| `clients` | `/clients` | CRUD de clientes (CNPJ, contatos) |
| `lawyers` | `/lawyers` | CRUD de advogados |
| `courts` | `/courts` | CRUD de varas/tribunais |
| `benefits` | `/cases/<id>/benefits` | Benefícios associados a casos |
| `documents` | `/cases/<id>/documents` | Documentos de casos com análise IA |
| `petitions` | `/cases/<id>/petitions` | Geração e versionamento de petições |
| `assistant` | `/assistente-juridico` | Chat com pattern-matching básico (sem IA avançada) |
| `knowledge_base` | `/knowledge-base` | KB global com busca vetorial, chat, categorias, tags |
| `process_panel` | `/process-panel` | Painel de processos judiciais com fases, teses, impugnação |
| `disputes_center` | `/disputes-center` | Gestão de contestações FAP (benefícios, CATs, folha, vínculos) |
| `fap_panel` | `/fap-panel` | Sincronização com FAP Web, download de PDFs em lote |
| `fap_review` | `/fap-review` | Revisão de petições FAP com IA, score de qualidade por advogado |
| `fap_reasons` | `/cases/fap-reasons` | Catálogo de motivos FAP configurável |
| `case_comments` | — | Threads de comentários em casos |
| `settings` | `/settings` | Perfil do usuário, dados do escritório, **Notificações** por e-mail e **Google Drive** (arquivos compartilhados com a conta de serviço; admin) |
| `admin_users` | — | Gerenciamento de usuários (admin-only) |
| `access_audit` | `/admin/access-audit` | Atividade de usuários (admin-only): último login, telas acessadas, online agora. Visitas de tela agregadas por dia em `user_page_visits`, gravadas pelo middleware no mesmo commit de `last_activity`. O uso da **API** (`kind='api'` em `user_mcp_calls`) aparece na coluna MCP como linha à parte e no modal, sem somar nas chamadas do MCP. Coluna **MCP** (conectado = token de renovação válido em `mcp_oauth_tokens`; cliente; uso de hoje) e botão **MCP** com as funções usadas — `user_mcp_calls`, agregado por (usuário, ferramenta ou comando, dia), gravado pelo `UsoMcpMiddleware` (`mcp_server/usage_log.py`) a cada `tools/call` e `prompts/get`, **sem os argumentos** (CPF, texto de petição); falha no registro só vai para o log. Exceção: o `usar_prompt` que deu certo é gravado como `kind='prompt'` no **nome do item** da Biblioteca de IA (o argumento `nome`), na mesma linha do comando digitado com "/" — um uso, uma chamada; o modal mostra título e tipo (`prompt_library_service.descrever_comandos`; item pessoal sem título) |
| `docs` | `/docs` | Manual de uso dos painéis (renderizado dos markdowns) + assistente "pergunte ao manual" |
| `dou` | `/dou` | **Diário Oficial**: acervo do DOU capturado do INLABS (Imprensa Nacional). Captura diária dos ZIPs de XML das seções `DO1 DO2 DO3 DO1E DO2E DO3E` mais os PDFs assinados, quebrando cada edição matéria a matéria. Acervo em três níveis — edições por data (espelha a listagem do INLABS, com o PDF assinado) → edição do dia (aba por seção, salto para o dia vizinho **do acervo**, busca em título/ementa, filtro por órgão-raiz e tipo, atalho por linha para a **folha** daquela página) → matéria (o inteiro teor, em texto) — mais o **leitor** e a tela de captura (cobertura, falhas, reprocesso). O **leitor** (`/dou/edicao/<data>/pagina/<n>?secao=DO1`) é a folha assinada em tela cheia, no modelo do visualizador da Imprensa Nacional: aba por caderno, `‹ ›`, "ir para a página" e **Sumário da edição** (`_sumario_da_edicao`: órgão-raiz → primeira página, conferido linha a linha contra o `<select>` do portal oficial). **O texto do ato não entra no leitor** — a folha é A3 e qualquer coisa dividindo espaço com ela fica ilegível; a ponte de volta é a lista de matérias da página, no rodapé. O "ir para" é GET sem JavaScript e **redireciona para o endereço canônico** `/pagina/<n>`, para o que fica na barra do navegador ser copiável. A folha do leitor vem de `/dou/edicao/<id>/pagina/<n>.pdf`, **uma página por vez** (`_entregar_recorte(..., vizinhas=False)`) — no leitor o `›` já leva à seguinte, e mandar três fazia a folha escolhida dividir a tela com duas que ninguém pediu; a tela da matéria continua com as vizinhas (`/dou/materia/<id>/pagina.pdf`), porque um edital começa numa página e termina na outra. `_total_paginas` lê o `page_count` do PDF a cada requisição (1–4 ms mesmo nos 44 MB da Seção 3 — não vale coluna no banco). Órgão é sempre recortado na **raiz** da hierarquia (`dou_search_service.orgao_raiz`), no filtro, no agrupamento e no sumário: a hierarquia completa tem ~104 valores por seção contra ~27 raízes, e agrupar por ela dava 36 grupos para 50 linhas. **Alertas** (`/dou/alertas`) têm duas origens no mesmo registro: os CNPJs da carteira cruzados com cada matéria capturada (seção "Alertas de cliente no DOU") e as **regras de palavra-chave** configuradas em `/dou/regras` (seção "Alertas por palavra-chave no DOU"). A matéria que casa as duas é **um** alerta com dois motivos |
| `communications` | `/comunicacoes` | **Monitoramento de Processos**: comunicações processuais por fonte de informação (`ProcessCommunication.source` — hoje só `comunica_pje`; novas fontes = nova constante `SOURCE_*` + rótulo em `SOURCE_LABELS`). Radar por OAB, inteiro teor, controle de lidas, descoberta automática de processos. O nome de exibição é "Monitoramento de Processos"; endpoint/URL/módulo permanecem `communications` |
| `jurisprudence` | `/process-panel/jurisprudencia` | **Base de Jurisprudência** (submódulo do Painel de Processos, permissão `process_panel`): decisões FAP (sentença, acórdão, embargos) classificadas por tese e resultado — importadas da planilha do escritório (formato Banco Mestre FAP) ou lidas de PDF pela IA — com pesquisa por processo, correspondência de teses com o catálogo e uso na geração da impugnação. Ver a seção "Base de Jurisprudência" |
| `public_api` | `/api/v1` | **API do IntellexIA**: os dados do escritório em JSON para telas e automações do usuário (Claude Code, scripts). Autenticação **só** por `Authorization: Bearer` (token pessoal); cookie de sessão não vale e o `check_session` desvia o prefixo inteiro. CORS aberto (`*`, sem credenciais). Ver a seção "API do IntellexIA" |
| `minha_api` | `/minha-api` | Tela **Minha API** (módulo `api`): criar/revogar tokens, aba "Tokens do escritório" (admin) e a **documentação** gerada do registro de rotas. Botão **{ }** no cabeçalho, ao lado do Claude, abre `partials/api_modal.html` (mini documentação + tokens por `fetch` em `/minha-api/tokens.json`, criar e `revogar.json`); nome de token entra por `textContent`, nunca `innerHTML` |
| `prompt_library` | `/prompts` | **Biblioteca de IA**: prompts, agentes e skills de cada pessoa e do escritório, em cards com cópia rápida, e os mesmos itens como comando no Claude. Qualquer usuário logado (não é módulo). Ver a seção "Biblioteca de IA" |
| `process_knowledge` | `/process-panel/base-conhecimento` | **Base de Conhecimento do Painel de Processos** (permissão `process_panel`): item único do menu que junta a Jurisprudência e as Peças-modelo em abas, com Visão geral (pendências das duas bases e cobertura por tese) e busca nas duas. Ver a seção "Base de Conhecimento do Painel de Processos" |

### Documentação do usuário (Manual + Assistente "pergunte ao manual")

O manual de uso dos painéis tem **fonte única em Markdown**: `docs/MANUAL_DASHBOARD.md`, `docs/MANUAL_PAINEL_FAP.md`, `docs/MANUAL_PAINEL_CONTESTACOES.md`, `docs/MANUAL_REVISOR_PETICOES.md`, `docs/MANUAL_BASE_CONHECIMENTO.md` (Base de Conhecimento do Painel de Processos: jurisprudência e peças-modelo). **Edite apenas esses `.md`** (novo manual = novo `.md` + registrar em `_MANUALS` no `manual_renderer.py` e em `_MANUAL_FILES` no `manual_assistant_service.py`) — a página `/docs/manuais` é renderizada em runtime a partir deles (cache por mtime). Não há HTML a gerar/manter manualmente; não existe mais `docs/manual_paineis.html`.

- **Catálogo do MCP**: o modal "Conectar sua IA" (header) lista ferramentas e comandos lidos das tabelas do `docs/MANUAL_MCP.md` (`mcp_catalog_service`) — não há lista no template. Ferramenta ou prompt novo no `mcp_server/server.py` = linha na tabela do manual + ajuste do "**N ferramentas**"; `uv run python tests/test_mcp_catalogo.py` compara o servidor (por AST) com o manual e falha no que faltar.
- **Pipeline de render**: `app/services/manual_renderer.py` (markdown-it-py + BeautifulSoup) → template `templates/docs/manuais.html`. Rota em `app/blueprints/docs.py`.
- **Convenções de realce no markdown** (interpretadas pelo renderer):
  - Avisos coloridos: citação (`>`) com marcador na 1ª linha — `> [!DOU]` (dourado/Diário Oficial), `> [!ALERTA]` (âmbar), `> [!INFO]` (azul), `> [!IA]` (roxo); `>` sem marcador = callout neutro.
  - Pílulas de origem: numa célula de tabela, escrever só o rótulo `FAP Web` / `IA` / `Sistema` / `Relatório` / `Cálculo` (ou lista separada por vírgula) vira pílula colorida.
  - Índice lateral: gerado automaticamente dos títulos `##`.
  - Ícone do Claude: `:claude:` no texto ou no título (no título, o ícone também vai para o índice).
  - Botões de ação: `:btn-<estilo>[Texto]` vira réplica visual do botão da tela com as cores do Bootstrap do app (`success`, `primary`, `danger`, `secondary`, `warning` e variantes `outline-*`) — ex.: `:btn-success[Aprovar petição]`. Ao citar um botão de ação num manual, use o marcador com o estilo que o botão tem em tela.
  - Endereços: `:url_mcp:` e `:url_app:` viram a URL real da instalação em runtime. **Nunca escreva o domínio fixo** em manual, template ou doc de usuário — dev e produção têm domínios diferentes; use `app/utils/urls.py` (`mcp_public_url()` / `app_public_url()`, expostos aos templates via context processor).

### Domínio da instalação

`APP_PUBLIC_URL` no `.env` é a única variável de domínio necessária: dela saem os links dos e-mails do cron, o endereço que o MCP anuncia no OAuth (`+ /mcp`) e o domínio usado por `deploy/deploy_mcp.sh`. O `main.py` carrega o `.env` **por cima** do ambiente do processo, então o `.env` vence até o systemd — por isso a unit do MCP não declara domínio.

- **Em requisição** (telas, modal do conector, manual): o domínio vem do Host acessado (`app/utils/urls.py`, lendo `X-Forwarded-*`), então uma instalação nova nunca mostra endereço errado, mesmo com `.env` copiado de outro ambiente.
- **Fora de requisição** (cron, servidor MCP): só o `.env` resolve. No MCP isso é intrínseco — o OAuth fixa `issuer`/`resource` nos handlers no start, e um issuer variável por Host quebraria clientes que cachearam a metadata.
- **Assistente** (`ManualAssistantService` em `app/services/`, endpoint `POST /docs/chat`): chat flutuante na própria página, responde **só com base nos manuais** (lidos inteiros no prompt, sem RAG), modelo `DEFAULT_MODEL_MINI` (override via env `MANUAL_ASSISTANT_MODEL`). Lê os mesmos `.md`, então página e chat nunca dessincronizam.
- **Acesso**: `/docs/*` exige login, mas o prefixo `docs.` não está mapeado a módulo de permissão — qualquer usuário logado acessa.

### Multi-Tenancy (CRÍTICO)

O sistema é multi-tenant por **escritório de advocacia** (`LawFirm`). Quase todas as tabelas de negócio carregam `law_firm_id`. Toda query de listagem DEVE filtrar por `law_firm_id`:

```python
law_firm_id = session.get('law_firm_id')  # ou get_current_law_firm_id()
Case.query.filter_by(law_firm_id=law_firm_id)...
```

Uploads também são segregados por escritório (ex.: `uploads/cases_knowledge_base/{law_firm_id}/`). O helper `get_current_law_firm_id()` aparece duplicado em vários blueprints — é o padrão corrente.

### Autenticação e Middlewares

Sessão Flask (cookie) com `user_id` + `law_firm_id`. `app/middlewares.py::check_session` é um `before_request` global que redireciona para `auth.login` se não autenticado (exceto endpoints `public_endpoints`). Também atualiza `User.last_activity` a cada request autenticada. Para APIs JSON, retorna `401`.

Decorator `@require_law_firm` garante que há escritório na sessão.

**Autocadastro fechado**: `auth.REGISTRATION_ENABLED = False` bloqueia `/register` (GET volta ao login com aviso, POST recusa antes de tocar o banco) e o link "Criar conta" saiu da tela de login. Contas são criadas pelo admin em Administração de Usuários. Para reabrir: flag para `True` + restaurar o link em `templates/login.html` (a tela `register.html` continua no lugar).

**Login com Google** (OpenID Connect via Authlib, config isolada em `app/services/google_oauth.py`): rotas `GET /login/google` e `GET /login/google/callback` (ambas em `public_endpoints`). O Google só **autentica** — a autorização continua no IntellexIA: o e-mail verificado tem de existir em `users` (busca case-insensitive), senão o login é recusado; **nunca cria usuário ou escritório**. O `sub` do Google é gravado em `users.google_sub` no primeiro login e **revinculado automaticamente** se mudar (conta recriada/migrada para Workspace) — o `sub` é auditoria, a garantia efetiva é o `email_verified` do Google. Habilitado só com `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` no `.env` (sem eles o botão não aparece). O `redirect_uri` sai de `app_public_url()` e **não** de `_external=True` — a app não usa ProxyFix. Ambas as portas de login usam `auth._start_user_session()`, fonte única das chaves de sessão. Erros voltam como `/login?erro=<código>` (a tela de login não renderiza flash). A adoção é medida em `users.google_last_login_at` + `users.google_login_count` (só o caminho do Google incrementa, via `_start_user_session(..., via_google=True)`) e aparece na tela de Atividade de Usuários — coluna "Login com Google", marcador no "Último login" e contador "X de Y já entraram com Google".

**Avatar do usuário**: a claim `picture` do Google é gravada em `users.google_picture_url` a cada login com Google (reescrita sempre, inclusive para `NULL` — se a pessoa remover a foto lá, ela some aqui) e exposta em `session['user_picture']` pelo `_start_user_session`, então vale também para quem entra depois por senha. A imagem é **servida direto do CDN do Google**, sem cópia local; `google_oauth.sanitize_picture_url()` só aceita `https` em `googleusercontent.com` porque o valor vai para o `src` de um `<img>`. A macro `templates/partials/user_avatar.html` — `user_avatar(picture, name, size, font_size, extra_classes='', seed=None)` — mantém a inicial em círculo no DOM (escondida por `d-none`) e a revela no `onerror` da imagem: URL que virou 404 ou rede que bloqueia o domínio caem no fallback em vez de mostrar ícone quebrado. **Esconder a inicial por `style="display:none"` não funciona** — as utilities de display do Bootstrap são `!important` e o estilo inline perde para o `d-inline-flex` do próprio span; os dois avatares aparecem lado a lado. Use a macro para qualquer avatar novo: foto e nome são sempre explícitos (a header passa os da sessão; listas passam os do registro). Dois modos de dimensionamento — **com `size`/`font_size`** a macro desenha o círculo (header, listas administrativas); **sem `size`** quem manda é o CSS de `extra_classes`, para telas que já têm classe própria de avatar (`.pr-reviewer-avatar` do Revisor) receberem a foto sem mudar nada no visual de quem não tem foto. A paleta da inicial vem de `extra_classes` ou, em lista, de `seed=<id do usuário>` — cor estável por pessoa, para a tabela não virar uma parede de círculos idênticos. Já em uso na header, em Administração de Usuários, em Atividade de Usuários (`access_audit_service.get_users_activity` expõe a chave `picture`) e no Revisor de Petições (`latest_reviewer_picture` no `petition_rows`).

**Permissões por módulo** (`app/utils/permissions.py`): `settings` e `admin_users` são **admin-only duros** (`ADMIN_ONLY_MODULES` — removidos na normalização mesmo se concedidos a não-admin); os cadastros (`clients`, `lawyers`, `courts`) ficam **fora dos defaults** de não-admin, mas podem ser concedidos por usuário na tela de Administração de Usuários. `settings.profile*` (perfil do próprio usuário) é isento de módulo — qualquer usuário logado acessa. Telas admin-only dentro de módulos liberados (ex.: Dashboard de Tokens, Configurações/Treinamento do Revisor) usam `@require_admin_user` + ocultação do link por `session.user_role`.

### Notificações por e-mail

SMTP configurado **só via `.env`** (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_FROM_NAME`, `SMTP_USE_TLS`) — senha nunca vai para o banco. Sem configuração, `email_service.send_email()` apenas loga e retorna `False` (degradação graciosa).

- **Config por escritório**: tabela genérica `notification_settings`, uma linha por `(law_firm_id, notification_type)`. Tela admin-only em `/settings/notifications`, um card por tipo. Novo tipo de notificação = novo `notification_type` + função `send_<tipo>` registrada em `notification_service.SENDERS` — sem schema novo. Tipos atuais: `fap_digest` (Resumo FAP), `communications_digest` (Comunicações DJEN), `radar_digest` (Radar da Mesa de Trabalho), `procuracoes_digest` (resumo diário de procurações FAP), `procuracoes_alert` (alerta de mudança em procuração) e `dou_digest` (clientes citados no Diário Oficial).
- **Notificação de evento vs. agendada**: os tipos em `notification_service.EVENT_TYPES` (hoje só `procuracoes_alert`) são disparados pelo script que produz o dado, não pelo cron horário — e por isso são **excluídos de `due_settings`**. Sem essa exclusão o `send_notifications.py` os reenviaria no `send_hour` (default 8h), duplicando o e-mail. O card desse tipo na tela não tem frequência/horário e salva por `_save_event_setting`, não por `_save_digest_setting` (que exigiria os campos de agendamento e recusaria o form).
- **Instantes comparados com `last_sent_at` têm de estar em UTC.** O `main.py` define `TZ=America/Sao_Paulo`, então `datetime.now()` devolve hora local — 3 h atrás do UTC em que `last_sent_at` é gravado. Gravar a coluna de janela (`synced_at`, `created_at` usados como corte) em hora local deixa a janela no futuro e a notificação só sai em rajadas atrasadas. `fap_procuracoes_service._utcnow()` é o padrão a seguir.
- **Resumo do Radar**: reusa `process_radar_service` (fonte única do widget Radar do Painel de Processos). O e-mail mostra o **estado atual** do Radar (pendências abertas), mas só dispara quando há item novo desde o último envio (`has_novidades = novos > 0`). Decisões/sentenças aparecem destacadas — critério via `datajud_snapshot_service.DECISION_WORDS`, o mesmo do radar da tela. O digest de Comunicações também marca `is_decision`/`decisoes` com essa lista.
- **Disparo**: `scripts/send_notifications.py` roda de hora em hora no cron e envia o que está no horário (`is_due`). Sem novidades no período não envia e-mail (só avança `last_sent_at`); falha de envio **não** avança a janela, para a próxima execução tentar de novo.
- **Resumo FAP**: reusa `fap_digest_service`, o mesmo código do widget do dashboard — nunca duplique essas queries. Templates de e-mail em `templates/emails/` usam tabelas + CSS inline (cliente de e-mail não roda Bootstrap); links absolutos via `APP_PUBLIC_URL` + `test_request_context`.

### API do IntellexIA (`/api/v1`)

Resposta ao "não faz sentido construir tela se o usuário monta a dele": a base
do escritório como API, para o usuário pedir ao Claude Code a tela que quiser.
Design em `docs/superpowers/specs/2026-10-22-api-publica-e-biblioteca-de-prompts-design.md`;
manual em `docs/MANUAL_API.md`.

- **Ferramenta nova vai aos três lugares**: a tool no `server.py`, a rota na
  API (`ROTAS` + campos em `public_api_campos`) e a linha no `MANUAL_MCP.md`
  **com a coluna Nome** — é dela que saem os cards de "Ferramentas do IntellexIA"
  da Biblioteca de IA, e `test_mcp_catalogo.py` cobra.
- **Rota nova = uma linha em `public_api_catalogo.ROTAS`**, chamando o
  **handler da ferramenta MCP** equivalente, com os **mesmos nomes de
  parâmetro** da ferramenta. O blueprint monta a view, e o OpenAPI
  (`/api/v1/openapi.json`), a página de documentação e a ferramenta
  `documentacao_api` saem do mesmo registro. Nunca reescrever a query na API:
  os números da tela, do Claude e da API não podem divergir.
- **Token** (`api_tokens`, `api_token_service`): `itx_` + aleatório, mostrado
  uma vez; o banco guarda o SHA-256 e os 4 últimos caracteres. Validade 30, 90
  (padrão), 180 dias ou sem. **Permissões lidas do usuário a cada requisição**
  (diferente do MCP, que guarda retrato no token): desativar o usuário ou
  tirar o módulo vale na chamada seguinte.
- **Módulo `api`** entra nos padrões de todos os papéis, mas padrão só vale para
  `module_permissions` vazio: `database/add_api_tokens_table.py` acrescenta
  `api` a quem tem lista gravada.
- **`executar`** (`public_api.py`) é o funil de toda rota: autentica, confere o
  módulo, limite por minuto, converte erro para `{"erro": ...}` (400 parâmetro,
  401 token, 403 módulo — inclusive `ToolError` "Acesso negado" —, 404, 429,
  500 sem traceback) e registra o uso em `user_mcp_calls` com `kind='api'` e
  `name='GET /fap/beneficios'`, **sem argumentos**. Resposta de handler que é só
  `{"erro"}` vira 400 (404 em rota de detalhe com "não encontrado").
- **Consulta compartilhada, apresentação da API.** O handler do MCP é dono de
  filtros, escritório, ordenação e total; a API só muda o canal: **teto de
  página** (`TETO_PAGINA` = 1000; o MCP para em 200 porque enche o contexto do
  agente) aplicado por `pagination.teto_da_pagina` em volta do handler — sem
  mudar assinatura —, com `limite` acima do teto da rota = 400 (a Base de
  Conhecimento vai a 50, decisões parecidas a 20); e `para_api` tira `dica` e
  `proximo_passo`, que mandam chamar ferramentas do MCP. Ajuste de texto de uma
  rota (ex.: `ver_todos` da contestação apontando para a rota da API) fica no
  adaptador dela no registro, nunca no handler.
- **Campos de resposta declarados** em `public_api_campos` (`Rota.resposta`):
  deles saem a tabela "Resposta" e o exemplo de JSON da página, o schema 200 do
  OpenAPI e o "Devolve:" da `documentacao_api`. `tests/test_api_campos.py`
  confere a resposta real contra a declaração (campo novo não declarado, campo
  sumido, tipo trocado) na amostra do teste e no escritório com mais dados do
  banco local — mexeu no handler do MCP, a API acusa. `null` é sempre aceito.
- **Handler que pagina por página inteira não serve à API**: a lista do cálculo
  FAP montava a janela com duas `svc.pagina`, cortada em 200 pela tela — com
  `limite` maior devolvia linhas de outra posição sem erro. Usa
  `fap_calculo_query_service.janela(query, deslocamento, limite)`.
- **Parâmetro desconhecido é 400**, nunca ignorado: `?tipo_benefico=B91`
  devolveria a base inteira. Tipo inválido e parâmetro simples repetido também.
- **Limites**: `API_LIMITE_POR_MINUTO` (120, por token, em memória por worker
  — o teto real vai até N workers × o limite) e a cota de revelar nome
  **somada com o MCP** (`origem` `mcp` + `api`). Status HTTP do `ToolError` sai
  da causa (`raise ToolError(...) from e`): `status_http` de
  `NomeNaoRevelavel` (404, 429 com `Retry-After` até a meia-noite) e 503 para
  fornecedor indisponível.
- **`POST /base-conhecimento/perguntar` fica fora da API**: a busca do
  `KnowledgeQueryAgent` não filtra escritório (pendência da coleção
  `knowledge_base`), e a API a tornaria scriptável. A pesquisa
  (`kb_search_handler`) filtra pelos arquivos do escritório e está na API.
- **Escritório desativado** derruba o token, como no login e no OAuth do MCP.
- A migration libera o módulo `api` **só quando cria a tabela** (ou com
  `--aplicar-modulo`): rodar de novo não desfaz o módulo tirado por um admin.
- Testes: `tests/test_api_tokens.py`, `test_api_nucleo.py`, `test_api_rotas.py`
  (paridade com o handler do MCP), `test_api_campos.py`, `test_api_documentacao.py`,
  `test_minha_api_tela.py`, `test_mcp_api_tokens.py`.

### Biblioteca de IA (`/prompts`)

Nome de exibição "Biblioteca de IA" (prompt é só um dos três tipos); endpoint,
URL, tabelas e as ferramentas do MCP (`biblioteca_prompts`, `usar_prompt`,
`salvar_prompt`) continuam `prompt`.

Cada colaborador tinha os próprios prompts, "agentes" e skills na conta do
Claude; a biblioteca os guarda no IntellexIA — independe do plano do Claude — e
os entrega pelo conector MCP. Design na Parte 2 de
`docs/superpowers/specs/2026-10-22-api-publica-e-biblioteca-de-prompts-design.md`;
manual em `docs/MANUAL_BIBLIOTECA_IA.md`. Tabelas `prompt_library_items`,
`prompt_library_versions` e `prompt_library_favorites`
(`database/add_prompt_library_tables.py`); regras em `prompt_library_service`,
fonte única da tela e do MCP.

- **Um tipo só por baixo**: prompt, agente e skill são etiquetas. Campos
  `{{campo}}` são lidos do corpo (nunca guardados à parte); a regex do JS
  (`\p{L}`) e a do Python (`[^\W\d]\w`) aceitam acento — mexeu numa, mexa na outra.
- **Pessoal é só do dono, nem o admin vê** (como no Claude). Do escritório:
  editar é do dono ou de admin; recomendar só admin; tornar pessoal tira o selo.
- **Compartilhar confere CPF/CNPJ válido (DV)** no texto e nos anexos e pede
  confirmação; o `salvar_prompt` do MCP recusa e manda salvar pessoal.
- **Toda mudança de título, descrição, texto ou anexos vira versão**; restaurar
  cria uma versão nova.
- **O `slug` é o nome do comando, escolhido no editor** (campo "Comando no
  Claude", preenchido do título enquanto a pessoa não mexe); o prefixo de escopo
  e tipo é calculado (`prefixo_comando`), não gravado. Renomear o título
  **não** troca o comando — é o que as pessoas decoram; trocar tipo ou quem vê
  troca o prefixo. Escolhido e ocupado é
  erro; automático ganha sufixo; arquivar libera o nome.
- **Comandos no Claude**: `mcp_server/prompt_library.py`
  (`BibliotecaPromptsMiddleware`, **depois** do `UsoMcpMiddleware`, que os conta)
  acrescenta `meu_<tipo>_<slug>`/`escritorio_<tipo>_<slug>` (ex.: `escritorio_agente_triagem`) ao `prompts/list` de cada usuário e
  responde esses nomes no `prompts/get`. Como cliente nem sempre relê a lista,
  há também `biblioteca_prompts`, `usar_prompt` e `salvar_prompt`.
- **Aba "Do IntellexIA"**: os `@mcp.prompt` do `server.py` lidos por AST e
  executados isolados (só montam texto) com cada argumento como `{{argumento}}` —
  não importar o `server.py` no Flask, que monta o FastMCP e o OAuth.
- **Ferramentas do conector na tela**: modal em cards (`templates/prompt_library/_ferramentas.html`,
  macro `modal_ferramentas(id, modo, dados)` + `static/js/prompt_library_ferramentas.js`),
  aberto por "Ferramentas do IntellexIA" no topo (modo `ver`, "Usar num agente") e por
  "Inserir ferramenta" no editor (modo `inserir`, evento `plb:inserir-ferramenta`).
  Área, descrição e o **nome curto** do card vêm do `MANUAL_MCP.md` — coluna "Nome"
  das tabelas de ferramentas, cobrada pelo `test_mcp_catalogo.py` —, via
  `mcp_catalog_service`; módulo e "só admin" lidos do `require_module`/`require_admin`
  de cada tool no `server.py`, por AST (`_modulos_das_ferramentas`). Com acesso
  primeiro; sem o módulo, cinza no fim com o motivo. O editor insere a linha
  "Chame a ferramenta X do IntellexIA para "
  e mostra as citadas (`ferramentas_citadas`, palavra inteira — todo nome de tool
  tem "_") com os módulos que exigem; citar uma marca `usa_intellexia`. Ao fechar o
  modal, o foco volta ao texto num `setTimeout` depois do `hidden.bs.modal`: o
  Bootstrap devolve o foco ao botão num ouvinte que roda depois, e o espaço digitado
  reabria o modal.
- **Janela rápida na header** (botão "Biblioteca" ao lado de Claude e API, e
  **Ctrl/Cmd+K** de qualquer tela): `templates/partials/biblioteca_modal.html` +
  `static/js/biblioteca_rapida.js`; os itens vêm de `/prompts/rapido.json` só na
  primeira abertura (a header não carrega nada). Favoritos, recomendados e mais
  usados; busca, ↑ ↓ e Enter copia ou abre o preenchimento.
- **Foco em modal: `setTimeout` no `shown.bs.modal`.** O AdminLTE escuta
  `shown.bs.modal` no `document` e foca o 1º elemento da janela (o X) — depois do
  ouvinte do próprio modal, que perde o foco. Sem o `setTimeout`, a busca abre sem
  cursor e o que se digita some.
- **Skill do Claude** entra (`.zip`/`SKILL.md`) e sai (`<nome>/SKILL.md` + anexos)
  no formato dele, **só com arquivos de texto**: script compartilhado rodaria na
  máquina dos colegas. Nada do upload vai a disco.
- **"Abrir no Claude" manda só a linha que chama o item** (`Use o item "X" da
  Biblioteca de IA do IntellexIA (<comando>):`, com os campos preenchidos), e o
  Claude busca o texto pelo `usar_prompt` — pedido do escritório em 27/10/2026:
  o texto inteiro na caixa confundia, disparava o aviso de segurança do Claude e
  podia ser apagado sem querer. Depende do conector ativo; o "Copiar" continua
  com o texto completo. O uso é contado pelo `usar_prompt`, não pelo botão. A
  linha é montada em `prompt_library.js` (`linhaDoItem`) e em `biblioteca_rapida.js`.
  O `q` não é documentado na web e já parou de preencher (2025) — a cópia é a garantia.
- **Ferramenta citada para proibir não conta como usada**: `ferramentas_proibidas`
  (negação antes do nome na mesma frase: "não chame X", "nunca use X"; espelhada
  no JS do editor) e `prompt_library_items.ferramentas_ignoradas` (JSON; NULL =
  automático, lista = escolha feita clicando no selo da ferramenta no editor;
  `database/add_prompt_library_ferramentas_ignoradas_column.py`). É só exibição
  e o "usa dados do IntellexIA": o Claude enxerga todas as ferramentas do
  conector de qualquer jeito, quem proíbe é o texto do item.
- **Skills do escritório sincronizadas com o GitHub** (`skills_github_service` +
  `skills_git_client`; design em `docs/superpowers/specs/2026-11-27-skills-github-sincronizacao-design.md`):
  a pasta `plugins/intellexia/skills` do repositório privado `advrodriguez/skills-intellexia`
  (plugin do Claude da organização) ↔ itens `skill` do escritório
  `SKILLS_GIT_LAW_FIRM_ID`. **`git` por SSH** (apelido `github-skills` no
  `~/.ssh/config`, chave `~/.ssh/github_skills_intellexia`, conta `intellexiaSC`),
  cópia em `instance/skills_github/<escritório>/`; todo acesso ao `git` no client,
  com tempo-limite e `push` **sem force**. **Só produção envia à `main`**
  (`SKILLS_GIT_ENVIAR=true`): produção e homologação dividem servidor, usuário e
  chave, então quem separa é a configuração — senão salvar uma skill em hml
  publicaria no Claude de todos (o plugin da organização lê a `main`). A
  homologação usa o ramo próprio `homologacao` (`SKILLS_GIT_BRANCH=homologacao`)
  e pode enviar a ele para testar o fluxo inteiro; o ramo não recebe sozinho o
  que muda na `main` — recriá-lo a partir dela à mão quando for testar. Dev só
  traz. **Do GitHub vem tudo; da Biblioteca
  só texto** (`SKILL.md` + anexos de texto): o texto chama funções do script, e
  texto novo com script velho é skill quebrada. Script e `.docx` são servidos da
  cópia no `commit_sha` da skill (`git show`), nunca do disco; tabela
  `prompt_library_github` (`database/add_prompt_library_github_table.py` — **rodar
  antes de reiniciar o app no deploy**: o modelo lê `github_commit_sha` e `nota`
  das versões em toda consulta ao histórico).
  Ida e volta sem edição = zero commits (frontmatter e corpo voltam byte a byte);
  `plugin.json` sobe a versão a cada envio; conflito (mudou nos dois lados) vale
  o GitHub e a edição fica no histórico. **Aprovação**: skill que chega ao Claude
  de todos passa por admin (pedido → `pedido_estado`; chip "Skills" na header);
  CPF/CNPJ válido bloqueia o envio; item sincronizado sai do `prompts/list` do
  conector (senão a skill apareceria duas vezes). Uma rodada = `trava` (`flock`,
  reentrante na thread, em `SKILLS_GIT_DIR/.skills_github.lock` — por instalação)
  + `trazer` + `enviar_pendentes` (`skills_github_service.rodada_completa`); a
  tela ("Sincronizar agora") só traz. O trazer **não arquiva nada** se a pasta
  das skills não existir no GitHub ou se mais da metade das skills sumir numa
  rodada (erro no controle; arquivar à mão se foi de propósito). Envio feito
  na tela tem prazo total de ~20 s (`PRAZO_TELA`); passou, fica pendente para
  o cron. Cron a cada 5 minutos, com `cd` na pasta da instalação (o crontab é
  mantido à parte; produção como exemplo — **sem `flock` de fora em `/tmp`**:
  produção e homologação dividem o servidor, e a trava interna já é por instalação):
  `*/5 * * * * cd /sites/intellexia && uv run python scripts/sincronizar_skills_github.py >> /var/log/intellexia/sincronizar_skills_github.log 2>&1`
  (`--so-trazer` não reenvia; saída 0 ok ou trava ocupada, 1 sem configuração,
  3 rodada com erros). Testes: `tests/test_skills_github.py` (remoto git local,
  sem rede).
- Teste: `tests/test_prompt_library.py`.

### Integração Comunica PJe (DJEN)

API pública do CNJ consumida por `app/services/comunica_pje_client.py` (todo acesso isolado nesse arquivo). **Documentação oficial**: https://comunicaapi.pje.jus.br/swagger/index.html — cópia local do spec em `docs/comunica_pje_djen_openapi.yaml` (OpenAPI 1.0.4).

Regras oficiais que o client implementa — não as contorne:

- **Rate limit por IP** com headers `x-ratelimit-limit` / `x-ratelimit-remaining` nas respostas 200. O client pausa preventivamente (60s) quando a janela esgota e mantém intervalo mínimo de 1s entre todas as requisições (`COMUNICA_PJE_MIN_INTERVAL`).
- **HTTP 429**: orientação oficial é aguardar **1 minuto** antes de retomar (`COMUNICA_PJE_429_WAIT`); usar múltiplos IPs para contornar o limite é abuso e pode gerar bloqueio do CNJ.
- **`itensPorPagina`**: só aceita **5 ou 100**.
- Toda consulta precisa de ao menos um filtro (`siglaTribunal`, `texto`, `nomeParte`, `nomeAdvogado`, `numeroOab`, `numeroProcesso`) ou `itensPorPagina=5`; consultas por OAB/texto/parte/processo são **limitadas a 10.000 resultados**.
- Endpoints públicos além de `GET /comunicacao`: `GET /comunicacao/{hash}/certidao` (certidão), `GET /comunicacao/tribunal` (tribunais + data do último envio) e `GET /caderno/{sigla}/{data}/{meio}` (caderno diário compactado por tribunal, disponível a partir das 03:00). Login/POST/DELETE são exclusivos dos Tribunais.

**Sincronização por caderno (modo alternativo)**: `sync_law_firm_from_cadernos` baixa o caderno diário de cada tribunal (zip de JSONs, mesmo schema de `/comunicacao`) e filtra localmente pelas OABs do escritório — 1 download por tribunal em vez de 1 consulta por advogado; não sofre o limite de 10.000 resultados. Tribunais padrão vêm do histórico do escritório (`firm_tribunal_siglas`). Usa o mesmo upsert por hash, então rodar junto com a sincronização por OAB não duplica. CLI: `scripts/sync_process_communications.py --caderno [--data YYYY-MM-DD] [--tribunais TRF4,TRF3]`. Escala: caderno do TRF4 ≈ 20 MB / 32 mil comunicações, varredura local ≈ 4s.

### Integração Google Drive (conta de serviço)

O escritório compartilha com `intellexia-drive@intellexia-503416.iam.gserviceaccount.com`
(Leitor), **arquivo por arquivo**, os PDFs da planilha "Petições protocoladas
(pós inicial)". Todo acesso autenticado ao Drive fica em
`app/services/google_drive_client.py` (puro, sem Flask). Design em
`docs/superpowers/specs/2026-10-14-google-drive-conta-servico-design.md`.

- **Config só no `.env`**: `GOOGLE_DRIVE_SERVICE_ACCOUNT_FILE` (JSON da chave em
  `instance/`, fora do git — nunca no banco) e `GOOGLE_DRIVE_LAW_FIRM_ID`. A
  credencial é **da instalação, não do escritório** (mesmo padrão do
  `FAP_SYNC_LAW_FIRM_ID`): só o escritório configurado vê a tela.
- **Arquivo não compartilhado responde 404, não 403.** A conta só enxerga o que
  foi compartilhado com ela; sem acesso à pasta-mãe, `parents` vem vazio.
- **Sem `google-auth`**: o JWT é assinado com `joserfc` (dependência do Authlib)
  e trocado por token com `requests`. O `AssertionSession` do Authlib funciona,
  mas emite aviso de API obsoleta a cada token.
- **Download só vira arquivo depois de conferido** (`.part` → rename): nem página
  HTML de erro nem download menor que o `size` anunciado chegam ao disco.
- **Tela `/settings/google-drive`** (admin): lista **ao vivo** (sem cron) cruzada
  com `drive_ingestions`, e "Ingerir em…" peça-modelo, decisão (Jurisprudência)
  ou Base de Conhecimento — `drive_ingestion_service`. Cada destino entra pela
  porta que a base já usa (`ingest_reference`, `receber_baixado`, `KnowledgeBase`
  `pending`); a situação exibida é lida da linha de destino, nunca copiada. Um
  registro por envio: o mesmo arquivo pode ir a destinos diferentes, nunca duas
  vezes ao mesmo; conteúdo idêntico (`file_hash`) aponta para o existente.
- **`download_drive_file(..., law_firm_id=)`** (importação de peças em lote e "Buscar PDFs no Drive"
  da Jurisprudência) tenta a conta primeiro e cai no download anônimo — **só
  para o escritório configurado**: sem a trava, outro escritório que importasse
  uma planilha com os ids desses arquivos os baixaria pela conta.
- Conferência real sob comando: `uv run python scripts/drive_conferir_acesso.py`.
- **Importação automática das petições** (`drive_peticao_service` +
  `scripts/importar_peticoes_drive.py --gravar`, de hora em hora no cron, com
  trava contra rodada simultânea): o escritório autorizou importar tudo o que
  compartilhar. O Drive **não entrega caminho** (`parents` vazio) **nem nº do
  processo no nome** (medido em 21/10/2026, 0 de 34): a ficha sai do nome
  (`TIPO - EMPRESA _ PROTOCOLO.pdf`) e do texto, pelo `PeticaoProtocoladaAgent`
  (modelo em Configurações de IA, `drive_peticao_extractor`), **com as mesmas
  chaves de `dados` do lote .md** — e grava pelas mesmas funções do lote
  (`_criar_na_base`: "Petições protocoladas", Qdrant + Meilisearch, link do
  Drive em `source_url`; impugnação também em `_criar_peca`). O nº do processo
  vem de `lote.processo_do_texto` (o rotulado após o endereçamento — a peça
  cita precedentes); o da IA só vale se a regra não achar e o número estiver
  no texto. O que já veio pelo lote (mesmo id do Drive no link) só é
  **registrado** em `drive_ingestions`, sem IA. **Decisões vão para a
  Jurisprudência** (o escritório compartilha a pasta de decisões também): até
  05/11/2026 o importador só conhecia petição e as ~130 decisões ficaram
  paradas como "Base de Conhecimento · Erro no envio". Agora o **nome decide
  primeiro** (`tipo_pelo_nome`: SENTENÇA/SETENÇA/ACÓRDÃO/DECISÃO/DECRESP sem
  "PROTOCOLO", que toda petição do escritório traz e vence — "ED ao Acórdão _
  PROTOCOLO" é petição), sem a leitura da petição; o resto o agente classifica
  em `tipo_documento` (`peticao`/`decisao`/`outro`). A decisão entra pela
  `_para_decisao` do "Ingerir em…" **só enfileirada** e o próprio script a lê
  (`ler_decisoes`): a thread que a tela dispara morreria com o script. Só
  `outro` e PDF sem texto ficam para a pessoa, num registro de destino
  `triagem` ("Importação automática · Escolha o destino") — nunca como erro de
  uma base para a qual nada foi enviado. `--reabrir-recusados` apaga as
  recusas da importação automática (`created_by` vazio; envio de pessoa fica)
  para a rodada reclassificar. Falha
  **passageira** (Drive fora, limite do provedor, Qdrant/Meilisearch sem
  conexão) não é registrada: a próxima rodada tenta de novo e **retoma o mesmo
  registro** da Base. Na tela, o envio aparece como "importação automática"
  (`created_by` vazio).

### Prints das petições protocoladas (`peticao_prints_service`)

Ferramenta `prints_das_peticoes` (MCP, módulo `knowledge_base`), rota
`GET /api/v1/base-conhecimento/prints` e a imagem em
`/knowledge-base/<id>/print/<ordem>` (login + escritório). Acha os prints que o
escritório **já usou** nas petições (CONBAS, INFBEN, laudo do INSS, CAT, tela do
FAP...) pela legenda padronizada — "CONBAS – B94 nº 6322736802 (ev. 1:16)" — e
entrega a imagem tirada do PDF original no Drive.

- **Nada é pré-processado.** O índice é o .md da Base (a conversão guardou a
  legenda e o texto lido da imagem); a imagem sai do PDF na hora do pedido, e a
  primeira abertura grava **todos** os prints da petição em
  `instance/prints_peticoes/<escritório>/` — a segunda é imediata. Medido: busca
  por NB em 1.168 .md ≈ 3,6 s; primeira imagem ≈ 3 s.
- **A conversão põe a legenda em três lugares** (linha antes do bloco da imagem,
  1ª linha lida da imagem, meio do bloco da figura anterior) e cola o rodapé do
  timbre ("CEP 88010-301") na frente; `legenda()` trata os três. Legenda é curta,
  começa em maiúscula e termina na referência "(ev. …)" — item de lista e frase
  da peça não contam.
- **No PDF** o timbre se repete em toda página e cada print vem numa moldura de
  sombra (faixas de imagem mais largas atrás dele): as duas ficam de fora
  (`_decorativa`). Figura sem texto entre ela e a anterior é continuação e sai
  emendada numa imagem só. Casamento .md ↔ PDF pela legenda normalizada (`chave`).
- **`pdf_disponivel` é por arquivo (`metadados`), nunca pela listagem**: a
  listagem do Drive só traz o que foi compartilhado com a conta, e o PDF aberto
  "para qualquer pessoa com o link" baixa sem aparecer nela.
- **Cobertura (18/11/2026)**: 248 petições com print legendado (a legenda
  padronizada é costume de 2025–2026; 2023–2024 quase não têm), 171 com PDF que
  abre. Print sem legenda não é achado — a figura não tem como ser identificada.
- Teste: `tests/test_peticao_prints.py` (PDF montado no teste, sem Drive).

### Print da Consulta do FAP (`fap_portal_print_service`)

Ferramenta `print_consulta_fap` (MCP, módulo `fap_panel`), rota
`POST /api/v1/fap/consulta/print` e a imagem em `/fap-panel/print-portal/<nome>`.
Abre a Consulta do FAP no portal com a sessão do `FAP_AUTH_JSON`, escolhe
vigência, empresa e estabelecimento como a pessoa faria e tira o print da tela
do cálculo, da lista de B91–B94/CAT (ou só a linha de um NB, pelo filtro do
próprio portal), da massa salarial ou dos vínculos — do cálculo atual ou do
original. Complementa `prints_das_peticoes`, que acha o print **já usado**.

- **O navegador roda num subprocesso** (`python -m app.services.fap_portal_navegador`,
  uma linha de JSON na saída, tempo-limite de 180 s): o Playwright síncrono não
  roda no loop asyncio do MCP, e Chromium travado morre com o processo.
  **Um navegador por vez** na máquina (trava de arquivo `instance/prints_fap/.navegador.lock`).
- **Só o escritório do `FAP_SYNC_LAW_FIRM_ID`** (a sessão do portal é da
  instalação) e **só CNPJ da base** dele — estabelecimento do cálculo FAP ou raiz
  de empresa do Painel FAP, que pode estar gravada sem os zeros da frente.
- **Print cru**, como o escritório faz; quem capturou e quando vão na resposta e
  no `.json` ao lado da imagem, em `instance/prints_fap/<escritório>/`, apagados
  depois de 7 dias.
- **Roteiro mapeado na tela real (18/11/2026)**, detalhes na docstring do
  navegador: autocompletes `#anoVigencia`/`#cnpjRaiz`/`#estabelecimentos` só
  acham digitando o número **pontuado** (a lista desenha só as opções visíveis);
  número zerado não é clicável (`sem_itens`); o detalhe é `.modal-table` com
  DataGrid que só desenha as colunas que cabem — o B91 tem 17 e a 1920 px
  mostram 12, então sai uma **2ª parte com a tabela rolada até o fim** (DIB, DCB,
  CPF, NIT); **Escape fecha a janela inteira**, o painel de filtro fecha com
  clique no título; o rótulo do cálculo exibido é o `li.timeline-selected` do
  Histórico (o cartão do FAP no alto não muda ao trocar de cálculo).
- **Homologação não tem sessão viva** (o `FAP_AUTH_JSON` de lá é antigo): a
  ferramenta responde "sessão expirada" até alguém copiar a sessão ou logar.
- Teste: `tests/test_fap_portal_print.py` (navegador substituído; não abre o portal).

### Nome do segurado (consulta de CPF)

O FAP não informa nome — relatório e Consulta do FAP trazem CPF, NIT e
nascimento. As telas de Benefícios (Central e cálculo FAP) têm o botão
**"Revelar nome"**, que consulta um fornecedor pago por CPF e guarda o
resultado em `segurado_nomes` (`database/add_segurado_nomes_table.py`).
Fonte única: `segurado_nome_service`; acesso ao fornecedor isolado em
`cpf_nome_client` (hoje `api.cpf-brasil.org`, header `X-API-Key`). Trocar de
fornecedor (ex.: SERPRO) é reescrever só o client.

- **Config só no `.env`**: `CPF_NOME_API_KEY` (em branco esconde o botão) e
  `CPF_NOME_API_URL`. O token do fornecedor **expira a cada 30 dias**.
- **Só o nome é guardado.** O fornecedor devolve sexo e nome da mãe; o client
  descarta tudo menos nome e nascimento (LGPD: mínimo necessário).
- **Uma consulta por (escritório, CPF)**, inclusive "não encontrado". Falha de
  token, cota ou rede **não** grava, para a próxima tentativa consultar.
- **Só CPF da base do escritório** (benefício ou item do cálculo) e com DV
  válido — sem isso o botão viraria consulta avulsa paga de qualquer CPF.
- Nascimento do fornecedor diferente do FAP grava `nascimento_diverge` e a tela
  avisa: pode ser outra pessoa.
- `consultado_por_id` é `ON DELETE SET NULL`: apagar o usuário não apaga o nome.
- Nada cruza `segurado_nomes` com `benefits` por JOIN de texto (buscas por lista
  de CPFs) — sem depender de collation alinhada, a lição do cálculo FAP.
- **MCP**: `segurado_nome` vem do que já foi revelado e a busca por nome
  (`segurado`/`nome`) também casa os nomes revelados. `revelar_nome_segurado`
  faz a consulta paga **de um CPF**, só quando o usuário pede explicitamente o
  nome de uma pessoa (a docstring proíbe lote e iniciativa própria), com
  **limite diário por usuário** (`CPF_NOME_LIMITE_DIARIO_MCP`, padrão 30, dia de
  São Paulo). O limite conta `origem` `mcp` **e** `api` juntas
  (`consultas_automatizadas_hoje`; a rota `POST /api/v1/segurados/revelar-nome`
  usa o mesmo handler) — a coluna `origem` separa o clique na tela, que fica
  fora da cota — e nome já salvo não conta.
- **Consulta completa de CPF** (`consultar_cpf` no MCP, `POST /api/v1/segurados/consultar-cpf`,
  `segurado_nome_service.consultar_completo` → `cpf_nome_client.consultar_completo`):
  exceção às duas regras acima, decidida pelo Thiago em 22/10/2026 — **qualquer CPF
  válido** (mesmo fora da base) e a **resposta inteira** do fornecedor (nome,
  nascimento, sexo, nome da mãe), para quem tem `fap_panel`. **Nada é gravado**
  (nem em `segurado_nomes`), então cada pedido é pago; entra no **mesmo limite
  diário** do revelar nome (`consultas_usadas_hoje` = nomes revelados + consultas
  completas), contado pelo `user_mcp_calls` (chamadas sem erro de
  `consultar_cpf` e `POST /segurados/consultar-cpf`), já que não há linha própria.
  Em tela: **Ferramentas → Consulta de CPF** (`/tools/consulta-cpf`, exige também
  `fap_panel` — a tela não é porta lateral), **fora do limite** como o botão
  "Revelar nome" (o limite é contra o Claude/script em loop, não contra quem
  clica). Os três canais dizem se o CPF é `segurado_da_base` e se o nascimento
  diverge do FAP. Ao lado,
  `consulta_cpf_receita` é o link gratuito da Receita já preenchido
  (`app/utils/cnpj.link_consulta_cpf_receita`; falta o captcha).

### Integração INLABS / Diário Oficial da União

Portal de dados abertos da Imprensa Nacional. Todo acesso isolado em
`app/services/inlabs_client.py`, com o mecanismo conferido contra a
implementação de referência oficial (`github.com/Imprensa-Nacional/inlabs`).

- **Login**: `POST /logar.php` com form `{email, password}` → cookie
  `inlabs_session_cookie`. Downloads exigem os headers `Cookie` e
  `origem: 736372697074`.
- **Arquivos**: XML em `YYYY-MM-DD-<SECAO>.zip` (seções em MAIÚSCULAS,
  `DO1 DO2 DO3 DO1E DO2E DO3E` — as terminadas em `E` são as edições extras,
  arquivos separados); PDF assinado em `YYYY_MM_DD_ASSINADO_<secao>.pdf`
  (minúsculas, `do1 do2 do3` — o PDF **já contempla as extras**).
- **"Não publicado" chega de DUAS formas, e só uma é 404.** Data existe e o
  arquivo não (edição extra que não saiu) → **404**. Data inteira não existe
  (fim de semana, feriado) → **HTTP 200 com a página HTML do portal** (~37 KB).
  As duas significam "não publicado"; tratar só o 404 fazia o HTML chegar ao
  `zipfile` e estourar `BadZipFile` em todo sábado e domingo. O client decide
  pelo `Content-Type`: `text/html` = página, não arquivo.
- **Nada é gravado em disco antes de provar que é ZIP.** O `rollback` do banco
  não desfaz escrita em disco — foi assim que 12 páginas HTML viraram arquivos
  `.zip` de 37 KB em `uploads/dou/`.
- **5xx é indisponibilidade, não credencial errada.** O portal responde 502 com
  "Sistema em Manutenção"; o login checa o status antes do cookie e levanta
  `InlabsUnavailable`, para o log do cron não mandar caçar problema na senha.
- **Janela móvel**: o portal mantém ~4 meses de edições e descarta o resto. O
  que não for capturado se perde — daí o `--backfill`.
- **O INLABS reescreve datas passadas** (republicações, suplementos). Por isso
  toda execução reconfere os últimos `DOU_RECHECK_DAYS` dias comparando o
  SHA-256 do ZIP com `dou_editions.content_signature`. Um cron que só olha
  "hoje" perde essas republicações.
- **Identidade da matéria** é `(edition_id, art_id, id_materia)` — é a chave
  UNIQUE **e** a chave do upsert, e as duas têm de continuar iguais. O `hash`
  do conteúdo serve só para detectar mudança, nunca para identificar: quando a
  unicidade ficou nele, uma matéria idêntica reaparecendo em outra edição
  colidia e derrubava a ingestão do dia inteiro.
- **XML sempre por `defusedxml`**, nunca `xml.etree`: o conteúdo vem de um ZIP
  baixado da rede, e o parser da stdlib expande entidades — uma bomba
  "billion laughs" consumiria toda a memória do servidor.
- **Exceção de multi-tenancy**: `dou_editions`, `dou_articles` e
  `dou_sync_runs` **não têm `law_firm_id`**. O DOU é dado público federal,
  idêntico para todo escritório; replicá-lo por tenant custaria ~32 GB/ano por
  escritório sem proteger sigilo nenhum. É um catálogo público compartilhado.
  O que for específico de escritório (watchlist, marcação de leitura) entra em
  tabela própria, com `law_firm_id` — o invariante continua valendo para todo
  dado de negócio.
- **Retenção**: `DOU_PDF_RETENTION_MONTHS` (padrão 24) poda apenas os PDFs;
  XML, texto e metadados nunca são podados.

**Busca (`dou_search_service`)** — índice Meilisearch `dou_articles`, um
documento por matéria. O MySQL é a fonte da verdade e o índice é descartável:
`scripts/reindex_dou.py` reconstrói. Indexar nunca derruba a captura; buscar
nunca derruba a tela.

- **CNPJ e número de processo não podem ser buscados como texto.** O
  tokenizador quebra `19.630.496/0001-05` na pontuação, e quem digita
  `19630496000105` não acharia nada — em 32% do acervo. Os identificadores são
  extraídos, normalizados para só dígitos e guardados nos campos `cnpjs` e
  `processos`, com tolerância a erro desligada neles (número aproximado é
  número errado). A consulta é roteada por `classificar_consulta()`: 14 dígitos
  → CNPJ, 17 → processo, resto → texto. O identificador só é reconhecido quando
  o termo **inteiro** é o número, senão "portaria 19630496000105 de agosto"
  viraria busca de CNPJ.
- **O total exibido vem da soma das facetas, não de `estimated_total_hits`.**
  O estimado satura no teto de paginação do Meilisearch (1.000): "licitação"
  reportaria 1.000 quando tem 5.139. As contagens de faceta não têm esse teto.
  `total_navegavel` é o que a paginação alcança de fato.
- **Faceta de órgão usa só a raiz da hierarquia** (`orgao_raiz`): a hierarquia
  completa tem centenas de valores e não vira faceta usável; a raiz tem ~43.
- **`aguardar_indexacao` recebe o nome do índice e nunca chama `get_index`** —
  aquela função reconfigura atributos e ficaria na fila atrás dos documentos
  que está esperando.
- **Índice de teste é sempre `dou_articles_test`, nunca o de produção.**
- **MCP** (`mcp_server/tools/dou.py`, permissão `dou`, só leitura): `pesquisar_dou`,
  `ler_materia_dou`, `valores_de_filtro_dou`, `ultimas_edicoes_dou`,
  `sumario_edicao_dou` (acervo, sem tenant) e `resumo_dou_escritorio`,
  `alertas_dou`, `detalhar_alerta_dou`, `regras_dou`, `testar_termo_dou`
  (escritório, sempre por `law_firm_id`), mais os prompts `dou_do_dia` e
  `radar_regulatorio_fap`. Tudo pelos serviços da tela: `search(...,
  deslocamento=, sem_termo=True)` (o MCP pagina por offset e aceita só
  filtros), `dou_edicao_service` (sumário e contagem por órgão, antes presos no
  blueprint), `consulta_alertas` (a query do `listar`, com período e lista de
  `client_ids` — "Santander" são dezenas de cadastros) e o `build_digest` do
  e-mail. **Aspas mudam o número**: sem elas o Meilisearch casa as palavras
  soltas e com tolerância a erro — "fator acidentário de prevenção" dá 748
  matérias, entre aspas 7; "FAP" sem aspas traz FAPESP. A docstring, o prompt e
  a própria resposta (`dica`) orientam a IA. Resultado vazio pode ser captura
  atrasada: `ultimas_edicoes_dou` devolve `aviso` quando `health_counters`
  acusa parada ou falha. Os editais do CRPS **não têm cabeçalho de tabela** —
  `detalhar_alerta_dou` explica a ordem das colunas em vez de tratar a 1ª linha
  de dados como cabeçalho. Teste: `tests/test_mcp_dou.py`.

**Alertas de cliente no DOU (`dou_alert_service`)** — cruza os CNPJs da
carteira de clientes com o texto de cada matéria capturada. Fonte única da tela
`/dou/alertas`, do gancho na ingestão e de `scripts/gerar_alertas_dou.py`.

- **`dou_client_alerts` e `dou_client_alert_matches` TÊM `law_firm_id`**, ao
  contrário do resto do módulo: o acervo é público, mas a carteira que gera o
  alerta é do escritório. O invariante de tenant volta a valer aqui.
- **A unidade do alerta é a matéria, nunca o par (cliente, matéria).** Um
  edital do CRPS cita 52 clientes de uma vez; por par o mesmo documento viraria
  52 linhas na tela e no e-mail. Medido em 7 dias de acervo: **41 alertas por
  matéria contra 1.333 por par — 32x**. Os clientes citados ficam na tabela
  filha e a tela agrupa os chips por empresa (`clientes_citados`), com a
  contagem de estabelecimentos como sufixo. O agrupamento é **pelo nome**, não
  pelo `client_id`: a carteira tem um cadastro por estabelecimento e o Santander
  ocupa dezenas deles com o mesmo nome — por id, um edital com 31 filiais rendia
  três chips idênticos antes do "+21". Pelo mesmo motivo o **filtro de cliente
  é select2 com o `cnpjSelect2Matcher`** e mostra o CNPJ no rótulo: são 336
  opções, 328 delas estabelecimentos do Santander — sem o número ficam
  indistinguíveis, e o matcher deixa procurar com ou sem pontuação. O tema
  `select2-bootstrap-5-theme` é folha à parte do `select2.min.css` que o
  `base.html` traz; sem ela o widget fica sem estilo.
- **CNPJ sem dígito verificador válido não vigia nada** (`cnpj_valido`, mod 11,
  rejeita repetidos). A HAVAN estava cadastrada com `00000000000000`, cuja raiz
  casa com `00.000.000/0001-91` — o Banco do Brasil, presente em todo convênio
  de folha de pagamento do país; ela aparecia em acordos do TRE de Rondônia e
  da Polícia Rodoviária Federal. O DV derrubou o ruído de 54 para 41 alertas.
  O mesmo filtro vale para o número extraído do texto, senão protocolo e valor
  viram CNPJ de cliente. Quem fica de fora aparece **na tela**: cobertura que
  não existe é pior que alerta nenhum.
- **Casamento por raiz (8 dígitos) entra, com selo próprio e filtro**: são 25
  dos 41 alertas — outro estabelecimento do grupo que não está cadastrado.
- **A varredura é em memória, sem Meilisearch**: `extrair_cnpjs` já existe e o
  acervo inteiro levou 8,4 s (≈2 s por edição). O índice serve à tela de busca;
  o alerta não pode depender dele. O gancho fica em `ingest_date` **depois do
  commit da edição** e trata a própria falha — mesma regra do índice: alerta é
  derivado da captura, nunca dono dela.
- **Reprocessar casa CNPJ a CNPJ, não `clear()` + reinsert**: o `clear()`
  emitia os INSERT antes dos DELETE no mesmo flush e estourava a unique
  `(alert_id, cnpj)` — e reescreveria as 103 linhas de um edital a cada
  execução. A triagem (`status`) sobrevive ao reprocessamento.
- **O volume é espasmódico**: 32 dos 41 alertas caíram num único dia e os
  outros seis tiveram de 1 a 3; 28 dos 41 vieram do Ministério da Previdência
  Social, em DO3. Qualquer digest ou tela nova tem de aguentar os dois extremos.
- **E-mail diário (`dou_digest`)**: `build_digest` tem **duas janelas
  diferentes, de propósito**. O *conteúdo* é fixo nas **3 últimas edições
  publicadas** (`datas_do_digest`, lido de `dou_editions` e não dos alertas,
  para o dia sem citação aparecer); o *gatilho* é o `last_sent_at`. Sem a trava
  do gatilho o mesmo e-mail sairia toda manhã até a edição sair da janela — por
  isso cada empresa e o total carregam `novos`, e o selo **NOVO** é o que separa
  o que chegou hoje do que já foi lido. Agrupado por **nome de empresa**: o dia
  de 32 matérias e 1.320 decisões vira **7 linhas** (Itaú 16 matérias/786 CNPJs,
  Santander 12/509…). O assunto leva o desfecho, não a contagem — "250
  deferimentos FAP" faz abrir, "3 novidades" não. **O bloco do topo abre por
  cliente, não pelos milhares**: "5 clientes tiveram recurso julgado, 4 deles
  com algum deferimento" cabe na cabeça e é sobre isso que se age; "250 e
  1.070" sozinhos não dizem de quê estão contando. A unidade é o **recurso** e
  não "deferimento": medido no acervo, as 1.320 linhas de edital têm 1.320
  números de processo distintos e nenhum CNPJ repetido na mesma matéria — cada
  linha é o processo de um estabelecimento. A explicação disso fica uma vez sob
  o bloco, não colada em cada número. **`created_at` do alerta é
  gravado em UTC** (`_utcnow`), não no default local do modelo: `last_sent_at` é
  UTC e a hora local está 3 h atrás, o que faria o alerta das últimas 3 horas
  parecer mais velho que a marca d'água e ser pulado em silêncio.
- **"Ver trecho" recorta o HTML, não o texto** (`trechos_do_alerta`): pega os
  **blocos** do `texto_html` que citam o cliente — `<tr>` na tabela, `<p>` na
  prosa — sanitiza (`sanitizar_html`) e marca (`grifar_html`), a mesma dupla da
  página da matéria. 28 das 41 matérias com alerta têm tabela, e a linha do
  edital do CRPS traz processo, ano, CNPJ, instância e o **resultado**
  ("Indeferimento Total") — em texto corrido isso vira paredão. O bloco é o
  `<tr>`, nunca o `<p>` da célula, senão sairia só o número sem as colunas que
  interessam; `<tr>` solto é embrulhado em `<table>`, senão não renderiza. O
  recorte em texto puro (`trecho_do_identificador`) ficou de reserva, para
  matéria capturada sem `texto_html`.
- O fragmento é buscado por `fetch` num modal único da página — os 30 inteiros
  teores de uma listagem passariam de 60 KB cada. **Uma área de rolagem só**: o
  modal é `modal-dialog-scrollable` e um segundo container rolável dentro dele
  escondia a barra (o navegador desenha a de sobreposição do container interno,
  que só aparece com o ponteiro em cima). As ações vêm no fragmento e o JS as
  move para o `.modal-footer` fixo — no fim do corpo, uma tabela de 103 linhas
  as empurraria para fora do alcance.
- O escape vem do `destacar`/`grifar_html`, **nunca depois**: o texto do DOU tem
  `<` de verdade e o fragmento entra no template com `| safe`.
- **Resultado de recurso FAP é o alerta de maior valor** e tem tratamento
  próprio. O edital do CRPS traz, na mesma linha do CNPJ, o desfecho —
  `dou_client_alert_matches.resultado` guarda a decisão daquele estabelecimento
  e `dou_client_alerts.tem_resultado` marca a matéria, para badge, filtro e
  ordenação não abrirem a tabela filha. Medido no acervo: **1.070 "Indeferimento
  Total", 249 "Deferimento Parcial", 1 "Deferimento Total"** — 28 dos 41
  alertas. `eh_resultado` compara a **célula inteira**, nunca por substring:
  procurar o termo dentro de texto qualquer marcaria a ementa de qualquer
  matéria que mencione a palavra. **Deferimento é ganho de causa** (o FAP da
  empresa cai) e indeferimento é prazo para recorrer — a cor separa os dois na
  pílula da linha e na célula do modal, porque é essa a pergunta que o alerta
  responde. Na listagem, quem tem decisão vem **primeiro dentro do dia**: é
  desfecho, não notícia, e num dia de 32 alertas a ordem por id o enterraria.
  O filtro `fap` tem quatro formas — `com` (houve decisão), `deferimento` (onde
  ganhamos), `indeferimento` (prazo correndo) e a **decisão exata**, oferecida
  só quando existe na carteira. `indeferimento` é `NOT ilike('deferimento%')`
  e não `ilike('indeferimento%')`: diligência e prejudicado também não são
  ganho de causa. A linha leva o **badge `FAP`** vermelho antes do título, e
  clicar nele filtra. Dois cuidados na cor: o par `--dou-fap`/`--dou-fap-ink`
  existe porque **um vermelho só não serve nos dois temas** — no escuro ele
  precisa clarear para não sumir no fundo, e aí texto branco cai para 3,8:1,
  abaixo do mínimo de 4,5 (fundo claro leva texto branco; vermelho-claro leva
  texto quase preto — medido em 5,62:1 e 5,95:1). E a regra é escopada em
  `.dou-page .dou-tag-fap` porque o app declara `[data-bs-theme="dark"] a` com
  especificidade (0,1,1), que vencia o `color` de uma classe só.
  O `texto_html` só é lido para matéria que já casou, e só quando tem `<table` —
  é LONGTEXT, e são ~8 matérias por dia contra as milhares da edição.

### Alertas por palavra-chave no DOU (`dou_rule_service`)

Na tela a área se chama **"O que vigiar"** — rota, endpoint e módulo continuam
`regras`. O nome de exibição fala do propósito e não do mecanismo, e não promete
configurar o alerta por CNPJ, que nasce da carteira de clientes e não se mexe
ali. Botão em `/dou` (junto com **Alertas**, que leva a fila de não lidos) e em
`/dou/alertas`, sempre com o ícone `bi-binoculars`.

A segunda origem do alerta, ao lado do CNPJ. O alerta por CNPJ só pega cliente
**cadastrado e citado nominalmente**; ficava de fora justamente o que muda o
jogo antes de virar processo — portaria que altera a metodologia do FAP, pauta
de julgamento do CRPS, revisão do NTEP. Nada disso escreve CNPJ de ninguém.
Tela em `/dou/regras`; o motor de casamento é módulo à parte do
`dou_alert_service`, que continua sendo o dono único do registro de alerta.

- **O motor é próprio, não o Meilisearch**, embora o acervo já esteja indexado.
  O índice busca com tolerância a erro e trata o termo como prefixo: medido em
  7 dias, `FAP` devolve **92** matérias pelo índice e **12** pelo motor — as 80
  de diferença são **FAPED (82×), FAPEG (34×), FAPESP, FAPEMIG, FAPERJ**,
  fundações de amparo à pesquisa. Para busca isso é recall; para alerta são 80
  falsos positivos que fazem desligar a regra e nunca mais voltar. De quebra o
  alerta não passa a depender do índice, que já era invariante do módulo.
- **Não existe modo OU.** É ele o 107×: sem aspas, `Fator Acidentário de
  Prevenção` casa "Fator" e "Prevenção" sozinhos e devolve **748** contra **7**.
  Quem quiser OU cria duas regras — e aí vê o volume de cada uma separado.
- **Não existe "procurar só no título".** Medido: `titulo` está vazio em
  **100%** do acervo e `ementa` em **98%** — o DOU põe o cabeçalho em
  `identifica` e todo o resto em `texto`. O corpus é `identifica + ementa +
  texto`, sem knob.
- **A fronteira é `(?<!\w)`/`(?!\w)`, nunca `\b`**: um termo que começa ou
  termina em pontuação ("art. 22") faria o `\b` exigir uma transição que não
  existe, e a regra nunca casaria.
- **O teste antes de salvar é a peça central**, porque o problema do recurso é
  volume, não casamento: `licitação` geraria **660 alertas/dia** contra os ~6
  da carteira inteira de clientes. A tela roda a regra no acervo e mostra o
  número **antes** do botão Salvar. Avisa e deixa salvar (decisão do produto):
  há caso legítimo de volume alto, e limitar a colheita deixaria um buraco
  silencioso, pior que ruído. Os cortes do veredito (`CORTE_OK`, `CORTE_ALTO`)
  são ancorados nos ~6 alertas/dia reais, não chutados.
- **O teste chama o mesmo `casar()` da colheita**, de propósito: implementações
  separadas divergiriam e o número mostrado viraria mentira — destruindo a peça
  que resolve o volume.
- **Cada exemplo do teste mostra o trecho onde casou**
  (`trecho_do_casamento`), com a janela centrada no achado — num edital de 10
  mil caracteres o começo da matéria não diria nada sobre o porquê do acerto.
  O casamento roda no texto normalizado, então o recorte usa um **mapa de
  índices** de volta ao original (`_normalizar_com_mapa`): o `NFKD` preserva o
  comprimento em letra acentuada, mas não em ligadura (`ﬁ`→`fi`) nem em
  compatibilidade (`º`→`o`), e um desses antes do achado deslocaria o recorte.
  O trecho sai do servidor **já escapado e com `<mark>`** (`MARCA_INI` →
  `destacar`), e o JS o injeta como HTML — passá-lo pelo `escapar()` da tela
  mostraria `&lt;mark&gt;`. Regra sem termo mostra o início do **texto**, nunca
  o `identifica`, que já é a linha de cima do exemplo.
- **A peneira SQL** faz o teste caber num botão: `LIKE` com a **maior corrida
  sem acento** do termo (`licitação` → `licita`, `Fator Acidentário de
  Prevenção` → `fator acident`). Esse pedaço está literalmente no texto, então
  é superconjunto seguro — quem contém `\bfap\b` contém `fap` — e vale igual no
  SQLite e no MySQL **sem depender de collation**. De 12 s para 0,5–1,9 s. O
  `LIKE` cobre os **três** campos do corpus: peneirar só `texto` perderia a
  matéria cujo termo está no cabeçalho, e aí o teste mostraria menos do que
  chegaria.
- **A janela do teste é de edições publicadas, não de dias corridos.** Com o
  acervo indo até 11/08 e "hoje" em 14/08, os "7 dias" pegavam duas datas — uma
  com 356 matérias em vez das ~3.000 — e `licitação` anunciava **110/dia**
  quando o real é **660**. Seis vezes menos, em silêncio, no número que decide
  se a pessoa salva a regra; fim de semana faz o mesmo buraco toda semana. Sem
  edição capturada, `testar` devolve `nivel='sem_acervo'`: dizer "0 alertas"
  acusaria o termo por um problema que é do acervo.
- **A unidade continua sendo a matéria.** `dou_alert_rule_hits` é tabela filha,
  e a matéria que casa CNPJ **e** regra é **um** alerta com dois motivos — a
  mesma lição do 32×. `match_type` virou nullable: alerta só de palavra-chave
  não tem CNPJ, e declarar `'exato'` poluiria filtro e contador (por isso o
  `resumo` usa `elif`, não `else`).
- **`dou_alert_rules` e `dou_alert_rule_hits` têm `law_firm_id`**, como as
  tabelas de alerta: o acervo é público, o que se decide vigiar é do escritório.
  A regra é do escritório e guarda **quem a criou** — sem dono registrado,
  ninguém se sente responsável por desligar a que faz ruído; editar e excluir
  são do dono ou de admin.
- **`podar` separa a varredura completa da parcial.** O backfill de uma regra
  recém-criada (`carteiras={}`, `podar=False`) conhece uma origem só: sem essa
  distinção ele apagaria os hits das outras regras do mesmo alerta e derrubaria
  alerta de cliente que a regra nova não casou.
- **Excluir a regra também zera `tem_regra`** dos alertas que sobrevivem pelo
  CNPJ: a coluna é denormalizada e não cai com o cascade dos hits.
- Ao salvar, a regra gera sozinha os alertas das últimas `DIAS_TESTE` edições —
  o que foi testado é o que aparece; o acervo inteiro fica num botão à parte.
- **`.dou-cta` precisa de `.dou-page a.dou-cta` para o `color` valer.** O app
  declara `[data-bs-theme="dark"] a` com especificidade (0,1,1), que vencia o
  `color: #fff` de uma classe só: no tema escuro o texto do botão sólido virava
  `#a5b4fc` sobre o próprio azul — **2,24:1 medido**, contra os 4,5 exigidos.
  É a mesma armadilha do badge FAP. No escuro o sólido também escurece o fundo
  (`#3730a3`) em vez de clarear o texto, porque ali `--bs-primary` é um índigo
  claro. A variante `--vazado` usa `--bs-primary-text-emphasis` e não
  `--bs-primary`: o segundo dá **4,27:1** sobre o painel claro, e reprovar por
  pouco é reprovar.
- Na tela de alertas, o chip da regra tem **cor própria e nunca o vermelho**,
  que continua exclusivo do desfecho FAP. O "ver trecho" reaproveita o caminho
  inteiro (`sanitizar_html` → montar → `grifar_html`); muda só o que se procura
  (`_blocos_com_termos` quando não há CNPJ) e o que se marca.
- No e-mail é **um bloco a mais no mesmo `dou_digest`, não um segundo e-mail**,
  com a mesma janela de 3 edições e o mesmo selo NOVO. `has_novidades` também
  acorda pela regra — senão um dia sem citação de cliente e com portaria nova
  sairia como "nada a relatar".

### Base de Jurisprudência (`jurisprudence_*`)

Submódulo do Painel de Processos (`app/blueprints/jurisprudence.py`,
`/process-panel/jurisprudencia`). Traz para dentro do sistema a base de
decisões que os advogados mantinham numa planilha Google alimentada por IA (o
"Banco Mestre FAP", 515 decisões de 289 processos). Design em
`docs/superpowers/specs/2026-09-22-base-jurisprudencia-design.md`. Tabelas
`jurisprudence_decisions`, `jurisprudence_theses` (+ ligações N:N com a decisão
e com o catálogo `judicial_legal_theses`) e `jurisprudence_uploads`, todas com
`law_firm_id` — criadas por `database/add_jurisprudence_tables.py`.

- **Duas portas, um formato.** Planilha (`jurisprudence_import_service`: conferir
  → importar) e PDF (`jurisprudence_upload_service` + `JurisprudenceDecisionExtractorAgent`)
  passam pelo mesmo `jurisprudence_service.normalizar_registro`. A normalização é
  pura, em `jurisprudence_normalizer`: medido na planilha, pedir padronização
  no prompt não bastou — 155 textos de tribunal para 8 siglas, SENTENÇA e
  SENTENCA misturados, 251 grafias de tese para 219 chaves. Resultado e
  instância são valores fechados; tribunal vira sigla + órgão + UF (a UF sai do
  número CNJ: TRF4 70 PR, 71 RS, 72 SC; TRF3 60 MS, 61 SP).
- **Duplicata = processo (dígitos) + instância + data.** A planilha real tem 6
  decisões processadas duas vezes pela ferramenta anterior; a segunda é pulada.
  No PDF (`jurisprudence_upload_service._duplicata`), repetido é só **o mesmo
  arquivo** (conteúdo idêntico já lido, ou o nome de arquivo de uma decisão do
  mesmo processo — a planilha guarda o nome do PDF e a data lida pela IA às
  vezes erra um dia) **ou a mesma decisão** (processo + instância + data). Vai
  para "revisar" com a leitura em `extracted_json`, e o advogado decide (manter,
  substituir, guardar as duas) — nunca descartar em silêncio. **Outra data no
  mesmo processo e instância é outra decisão e entra**: ED1/ED2/ED3, o agravo
  interno depois da apelação (pedido do escritório em 13/11/2026; até então ia
  para "revisar" e ficava fora da base). **Repetido de decisão da planilha
  ainda sem arquivo não vai para "revisar": o arquivo é anexado a ela**
  (`anexavel`, o mesmo efeito do "manter a da base", sem tocar nos dados —
  autorizado pelo escritório em 18/11/2026); a que já tem arquivo continua indo,
  porque arquivo não se troca sem alguém ver.
- **ED julgado na vara vem com cabeçalho "SENTENÇA"** e a IA segue o cabeçalho
  (44 de 87 itens em "Revisar" na homologação, 12/11/2026). O tipo é corrigido
  depois da leitura (`jurisprudence_upload_service.tipo_corrigido`) pelo nome do
  arquivo do escritório ("Decisão ED", "SENTENÇAED1", "ACÓRDÃOEDSTJ") e pela
  classe processual lida ("Embargos de Declaração em …"); a leitura original
  fica em `tipo_documento_lido`. Regra mudou? `scripts/reavaliar_revisar_jurisprudencia.py`
  (simula por padrão) reaplica as regras atuais ao que está em "Revisar", sem
  reler o PDF, e corrige o tipo das decisões já gravadas com nome/classe de ED.
- **Correção manual sobrevive ao reprocessamento**: o campo editado entra em
  `manual_fields_json` e `atualizar_da_ia` não o sobrescreve.
- **Placar de teses (PRC-24 e PRC-25, pedido do escritório em 06/11/2026).**
  Duas colunas: `tipo_julgamento` (`merito`/`homologacao`/`sem_merito`; NULL =
  ainda não lida) e `resultado_por_tese_json` (`[{"tese", "resultado"}]`, a tese
  na grafia de `teses_brutas_json`, resultado `favoravel`/`parcial`/
  `desfavoravel`/`homologada`/`nao_julgada`) — `database/alter_jurisprudence_decisions_add_placar_columns.py`.
  **Decisão mista (PRC-28, 30/11/2026)**: a União reconhece uma tese, o juízo só
  homologa e julga as outras no mérito — a decisão é `merito`, mas a tese vai
  `homologada` e, no recorte dela, conta em `placar.homologacao`. As já lidas se
  corrigem com `scripts/preencher_placar_jurisprudencia.py --homologacao-mista`
  (mérito que fala em homologação; grava **só** as teses que voltarem homologadas).
  A leitura nova devolve os dois; `normalizar_registro` só os grava quando a
  fonte os traz (a planilha não traz, e reimportar não pode apagar). A conta é
  `jurisprudence_service.resultado_para_placar`, fonte única da tela ("Como tem
  decidido" e órgão julgador), do `panorama_jurisprudencia` e da cobertura por
  tese: homologação e sem mérito ficam fora; com tese no filtro vale o resultado
  daquela tese (várias teses no recorte: todas ganhas = favorável, todas
  perdidas = desfavorável, misto = parcial; não julgada não pesa e, sozinha,
  tira a decisão da conta); decisão ainda sem resultado por tese entra pelo
  resultado da decisão (`placar.pela_decisao`, a tela avisa). As decisões que
  já estavam na base são preenchidas por `scripts/preencher_placar_jurisprudencia.py`
  (simula por padrão), com o `JurisprudenceThesisResultAgent`, que lê o texto e
  devolve **só** os dois campos para as teses que a decisão já tem — reler com o
  extrator completo trocaria teses, resultado e ementa e desfaria a
  correspondência com o catálogo. Texto: `texto_integral` → `pdf_path` → lote de
  Markdown (`instance/importacao/lote_md/decisoes`, índice CSV: "PDF de origem"
  = `original_filename` da planilha). A tela manda códigos (`sem_merito`): o
  normalizador os aceita direto — pela chave, "SEM_MERITO" contém "MERITO" e
  virava mérito. A geração da impugnação ainda escolhe e rotula a decisão pelo
  resultado da decisão inteira.
- **Teses: texto livre + correspondência curada.** A decisão guarda a tese como
  veio; `jurisprudence_theses` liga N:N ao catálogo do painel, que é mais fino
  ("ACIDENTE DE TRAJETO" ↔ Trajeto B91/B92/B93/B94). Nome idêntico ao do
  catálogo liga sozinho; o resto a IA sugere (`JurisprudenceThesisMapperAgent`)
  e a pessoa confirma. Variantes se **mesclam** (`merged_into_id`) e a grafia
  mesclada continua resolvendo para a canônica nas próximas importações;
  desfazer usa `teses_brutas_json`. **No prompt do mapeador, `catalogo_id` e
  `tese_id` têm nomes diferentes de propósito**: com os dois chamados `id`, o
  modelo trocava um pelo outro ("id 6" era ERRO NA BASE ESTATISTICA na base e
  "60 DIAS" no catálogo) e sugeria ligação absurda com motivo coerente.
- **Catálogo do escritório (PRC-23)**: o escritório mantém o catálogo numa
  planilha (abas CATÁLOGO e EQUIVALÊNCIAS — equivalência é **por grafia
  inteira**, não por termo). `scripts/importar_catalogo_teses.py PLANILHA
  --escritorio N` (simula por padrão; `--aplicar`; `--juntar`; `--descricoes`)
  via `catalogo_teses_service`: amplia o mesmo `judicial_legal_theses` do Painel
  (casa pelo código, na 1ª vez pelo nome), grava `code` (fixo, nunca muda),
  `area` e liga as grafias. Colunas de `database/alter_judicial_legal_theses_add_catalog_columns.py`
  — **rodar antes do deploy**: o modelo já as lê em toda consulta ao catálogo.
  **Juntar tese do catálogo não é desativar**: "sem decisões ligadas" na planilha
  fala só da Jurisprudência, mas a tese está em benefícios do Painel, análises da
  contestação e peças-modelo (banco, payload do Qdrant e Meilisearch, pela
  **chave**), e a geração ignora tese inativa. `juntar_tese` leva tudo ao destino
  e grava `merged_into_id`; a tela não reativa tese juntada. **Área**: só FAP (ou
  sem área) entra no seletor de tese do benefício e no extrator
  (`JudicialLegalThesis.filtro_de_beneficio()`); processual e tributária são
  teses da decisão. Teste: `tests/test_catalogo_teses.py`.
- **Dois campos de tese, dois filtros.** *Tese original* é o texto exato que
  veio da decisão (`teses_brutas_json`, N por decisão, gravado sem mudar caixa
  nem acento). O filtro agrupa só por acento e maiúsculas (`norm.chave`) — a
  ferramenta anterior gravava ora "PRORROGAÇÃO", ora "PRORROGACAO", e separadas
  o filtro devolveria parte das decisões sem avisar — com o rótulo na grafia
  **mais frequente** (empate fica com a acentuada). Nunca por sentido, e nunca
  pela mescla da correspondência. *Tese do catálogo* é a padronizada, usada na
  geração e na cobertura. O antigo interruptor "ver teses como vieram" filtrava
  a tese agrupada/mesclada e foi removido; `?tese_livre=` continua só para o
  link de contagem da tela de Teses.
- **Busca em SQL + Python, sem Meilisearch**: escala de centenas a poucos
  milhares de decisões por escritório; nada de índice para reconstruir. Todos
  os termos (E), cada um expandido pelos sinônimos da ferramenta antiga; número
  de processo com ou sem pontuação; facetas disjuntivas. **Um cartão por
  processo** com a trilha sentença → acórdão → embargos (162 dos 289 processos
  têm mais de uma peça) e selo "virou no acórdão".
- **Leitura do PDF**: saída estruturada (57% das falhas da ferramenta anterior
  eram JSON malformado/cortado). Resposta cortada ou inválida ganha UMA nova
  tentativa sem raciocínio e com a ementa resumida — marcada `ementa_modo =
  'resumo'`, e a tela e o prompt da geração avisam para não citar paráfrase
  como transcrição. Modelos em Configurações de IA (`jurisprudence_extractor`,
  `jurisprudence_thesis_mapper`, padrão `DEFAULT_MODEL_ROBUST`).
- **Fila persistida**, lida em thread; `processing` parado há mais de 20 min é
  travado. `scripts/process_jurisprudence_uploads.py` retoma a fila depois de
  restart (seguro para cron).
- **Índice próprio, fora da base de conhecimento** (`jurisprudence_index_service`):
  coleção Qdrant e índice Meilisearch `jurisprudence` (env
  `JURISPRUDENCE_COLLECTION` / `JURISPRUDENCE_MEILI_INDEX`; teste sempre
  `jurisprudence_test`). Separado de propósito: não disputa as respostas do chat
  da base de conhecimento, e nasce com `law_firm_id` em todo ponto — a coleção
  `knowledge_base` **não guarda o escritório no payload e a busca dela não filtra
  por tenant** (pendência conhecida, fora deste módulo). Cada decisão = um ponto
  **ficha** (campos estruturados; existe sem PDF) + um ponto por **página** do
  inteiro teor. O texto é extraído sem IA (pdfplumber → Docling) e guardado em
  `texto_integral` (MEDIUMTEXT, páginas separadas por `\f`): o índice se
  reconstrói do banco (`scripts/reindex_jurisprudence.py`) sem reler PDF. Ids dos
  pontos são determinísticos (decisão + posição), então ligar/mesclar tese só
  troca payload, sem embedding. Indexar nunca derruba leitura/importação/correção
  (falha vira `index_status='erro'`); PDF sem texto extraível entra pela ficha.
  Número de processo na busca do inteiro teor vira filtro exato em
  `processo_digits`, nunca texto (a lição do DOU). Colunas criadas por
  `database/alter_jurisprudence_decisions_add_index_columns.py`.
- **PDF das decisões da planilha**: a pasta do Drive do escritório **não é
  pública** (medido em 24/09/2026: os links respondem "sem compartilhamento"),
  então o caminho principal é **anexar em lote** — cada PDF casa com a decisão
  pelo `nome_arquivo` da planilha (511 nomes distintos, nenhum repetido entre
  decisões). "Buscar PDFs no Drive" usa o baixador anônimo das peças-modelo e
  **para depois de 3 bloqueios seguidos**, para não martelar 500 links que vão
  falhar igual.
- **MCP** (`mcp_server/tools/jurisprudence.py`, permissão `process_panel`, só
  leitura e só esta base): `pesquisar_jurisprudencia` (modo `campos` ou
  `inteiro_teor`; sem termo é a listagem completa paginada),
  `detalhar_decisao`, `panorama_jurisprudencia` (resultado por tribunal e
  instância, viradas no acórdão, favoráveis recentes),
  `valores_de_filtro_jurisprudencia`, `decisoes_parecidas` e
  `exportar_jurisprudencia_excel`. Todas passam por
  `jurisprudence_search_service.decisoes_filtradas` — os mesmos filtros e
  sinônimos da tela, com a ordem da tela e desempate pelo id. Filtro recebe
  texto livre (tese pelo nome sem acento, "favorável", "sentença") e valor
  inexistente vira `ToolError` apontando para `valores_de_filtro_jurisprudencia`.
  No inteiro teor o índice não dá total exato (`total_e_minimo`) e só filtra
  tribunal, resultado e instância — os demais filtros voltam em `filtros_ignorados`.
- **Número de processo citado em texto sai por `norm.numero_cnj`**, nunca por
  "todos os dígitos": em "TRF4 AC 5003321-10.2023…" o "4" do tribunal entrava na
  frente e o precedente nunca casava com a base (medido: 0 de 1.710 precedentes
  ligados; com o padrão CNJ, 199).
- **Na geração da impugnação** o passo "Documentos" ganha "Jurisprudência a
  citar" por tese do catálogo (favoráveis, mesmo TRF, instância mais alta e mais
  recentes primeiro; desfavoráveis aparecem desmarcadas). A escolha vai em
  `confirmed_documents_json['jurisprudence']` (pares decisão + tese, sem coluna
  nova) e `jurisprudence_generation_service.bloco_do_prompt` entra no prompt
  **antes** das peças-modelo (o `_shrink_user_prompt` corta pelo fim). Decisão
  desfavorável marcada vai rotulada CONTRÁRIA: para rebater, nunca citar a favor.
  **O bloco declara prioridade sobre o catálogo da Seção 6** do
  `system_prompt_impugnacao_v2.md`: o prompt do sistema manda usar
  "prioritariamente" a jurisprudência do catálogo, e sem a regra no bloco o
  modelo podia trocar a decisão escolhida pelo precedente do catálogo. A regra
  mora no código do bloco, não no `.md`. Depois da geração (e do
  enriquecimento), `avisos_de_citacao` confere pelo **número do processo** —
  só dígitos, qualquer pontuação — se cada decisão marcada chegou ao texto; a
  que faltou vira item `- [ ]` nas notas internas ("não foi citada", ou "não
  foi enfrentada" para a contrária). O `ImpugnacaoEnrichmentAgent` **não**
  recebe a Base: a fonte dele continua sendo a jurisprudência garimpada das
  peças-modelo (`impugnacao_models`).
- **A seleção do wizard acompanha as versões da peça.** O card "Documentos
  Utilizados" do detalhe mostra o que foi **selecionado** (lido do
  `confirmed_documents_json` da versão atual), não o que o modelo usou; na
  jurisprudência, a que não aparece no texto da versão ganha o selo "não
  citada". Salvar edição manual e "Regerar" copiam a seleção da versão atual
  (`_selecao_da_versao_atual`): antes, a versão nova nascia sem ela — o card
  sumia depois de editar, e o regerar voltava ao modo automático (peças-modelo
  escolhidas pelo sistema, nenhuma jurisprudência da Base).

### Base de Conhecimento do Painel de Processos (`process_knowledge`)

Um item só no menu do Painel de Processos para as duas bases que a IA usa na
impugnação: **Jurisprudência** (precedente citado) e **Peças-modelo**
(estrutura e estilo). Antes as peças-modelo nem tinham item de menu — só um
botão dentro de Configurações de IA. As telas de cada base **continuam nos
endereços de sempre** (`/process-panel/jurisprudencia`, `/referencias-impugnacao`);
o hub só acrescenta a Visão geral e a busca nas duas, e as abas comuns vêm de
`templates/partials/process_knowledge_header.html` (macro `cabecalho(aba, trilha)`,
importado **`with context`** — sem isso o macro não enxerga o context processor
das contagens e a tela dá 500).

- `process_knowledge_service` só lê e cruza; cada base continua dona dos dados e
  do motor de busca. A busca nas peças usa o Meilisearch da própria base e, fora
  do ar, o mesmo `LIKE` nos trechos que a lista de peças já usa, com aviso.
- **Cobertura por tese** (o que só existe com as duas juntas): por tese ativa do
  catálogo, peças-modelo (`thesis_catalog_ids`, que guarda as **chaves**) e
  decisões (pela correspondência de teses). Situações: coberta, sem peça-modelo,
  sem decisão, descoberta, e **maioria contra** (≥ 3 decisões e mais da metade
  desfavorável). Decisão só conta pela tese **ligada** ao catálogo — enquanto a
  correspondência estiver pendente, "sem decisão" pode ser só ligação faltando,
  e a tela avisa.
- O nome **"Base de Conhecimento" também é o do grupo do módulo `knowledge_base`**
  no menu principal (chat e documentos). Foi escolha do produto; se confundir,
  trocar é mudar o rótulo no `sidebar.html` e no macro do cabeçalho.

### Sessão do portal FAP e automação de navegador (Playwright)

**A sessão do `FAP_AUTH_JSON` pode estar viva e mesmo assim incompleta.** O
portal só devolve o que envolve o CNPJ do escritório (e as empresas que o CPF
representa) enquanto a sessão guarda as **empresas vinculadas** do gov.br —
campo `empresasVinculadas` de `GET /gateway/oauth2/token`. Quando elas somem, o
campo vira `{"errors":[{"code":"ACCESSTOKEN_MUSTBENOTEXPIRED"}]}` e:

- `/procuracoes` traz só as outorgadas ao CPF do login (medido: 2830 contra
  3029) — foi o que atrasou o alerta da SMARTFIT em 09/09/2026;
- `/procuracoes/empresas` perde empresas (613 contra 653), e a poda do
  `sync_companies` apaga as que não têm contestação;
- `/vigencias/{ano}/empresa/{cnpj}/contestacoes` responde **403** para essas
  empresas, e o `fap_sync_cron.py` registra como "acesso negado (sem
  procuração)" — a procuração existe, falta a sessão (96 empresas em 10/09).

Medido em 10–11/09/2026: um login rendeu ~10h30 de lista completa ao longo do
dia, com uma queda de 25 min no meio, e depois ficou parcial a noite toda.
**Nada além de login novo no gov.br recupera**: keep-alive, filtro
`cnpjRaizOutorgado`, header `X-Authz`, trocar `ROUTEID` (sessão só existe num
nó; outro dá 401), `POST /gateway/oauth2/refresh-token` (500), abrir ou navegar
no portal — com Playwright ou com o navegador real. **Relogar derruba a sessão
anterior** (401 na hora): a troca do `FAP_AUTH_JSON` e do cookie do keep-alive
tem de vir junto do login. O gov.br **não faz login silencioso** (pede senha de
novo); automatizar só com certificado A1, e guardar cookie de sessão do gov.br
no servidor dá acesso a todos os serviços gov.br do CPF — não fazer.

**Automação de navegador** — referência em `scripts/fap_navegar_portal.py`,
para reaproveitar em outros portais (logar, navegar, tirar prints):

- **Playwright não está no pyproject**: `uv run --with playwright python ...`.
  No servidor, instalar o Chromium uma vez:
  `uv run --with playwright playwright install --with-deps chromium`.
- **Entrar logado no FAP só com cookie não basta.** O frontend exige
  `idp=fapgovbridp` e um `sessionId` qualquer no `sessionStorage`
  (`add_init_script`); sem eles mostra a tela de login e não chama a API.
- **Navegar é clicando.** Abrir `/procuracoes` pelo endereço faz o portal voltar
  para `/`. Menu: `button[aria-label="Abrir Menu Principal"]` → `a[href="/procuracoes"]`,
  `/contestacoes-eletronicas`, `/consultar-fap` — cada link existe duas vezes no
  DOM, então `:visible` + `.first`.
- **Ler o dado do tráfego da página**, com `page.expect_response(...)` em volta
  do clique, em vez de disparar requisição paralela.
- **O servidor de desenvolvimento não tem tela** (acesso pelo VSCode remoto):
  `--visivel` não aparece para ninguém. Para demonstrar, `--gravar PASTA` grava
  vídeo `.webm` + um print por passo em câmera lenta, que o VSCode abre direto.
- **Prints e vídeo mostram dados de clientes**: gravar em `instance/` (ignorado
  pelo git), nunca em pasta versionada.

### Benefícios do cálculo FAP (`fap_calculo_*`)

A Consulta do FAP do portal traz, por estabelecimento e vigência, os benefícios (B91–B94) e as CATs que entraram no cálculo — inclusive os que o escritório nunca contestou. Tabelas `fap_calculo_estabelecimentos` (um cálculo atual por CNPJ14 + ano) e `fap_calculo_itens` (um item por benefício/CAT), ambas com `law_firm_id`. Cliente em `fap_calculo_client`, parser em `fap_calculo_parser`, sincronização em `fap_calculo_sync_service`.

- **Endpoints** (base `https://fap-mps.dataprev.gov.br/gateway/fap/v1`, Referer `/consultar-fap`): `/vigencias/anos`, `/vigencias/{ano}/empresa/{raiz8}/estabelecimentos`, `/vigencias/{ano}/empresa/{cnpj14}/calculos`, `.../calculos/{id}/beneficios/` (**com a barra final**: sem ela precisa informar a espécie) e `.../calculos/{id}/cats`. 404 = sem cálculo, 403 = sem acesso (sessão parcial ou sem procuração), 401 = sessão expirada.
- **`EXCLUIDO` = o portal tirou o item do cálculo no recálculo — a contestação ganhou.** O item aparece com `estado_original` `ORIGINAL` (estava no cálculo original) e `estado_atual` `EXCLUIDO`. É por essa diferença que se enxerga o que foi ganho; o estado original sai do cálculo original, buscado só quando o cálculo atual mudou (`calculo_atual_id` gravado).
- **"Contestado" = mesmo número e mesma vigência na Central** (`benefits` pela vigência da FK `fap_vigencia_cnpj_id`; `fap_contestation_cats.cat_number` + `vigencia_year`). O mesmo NB em vigências diferentes são situações diferentes.
- **Nunca apagar por ausência.** Item que não veio numa execução fica com o `last_seen_at` antigo; 401/403/404 de uma empresa ou estabelecimento não apaga nada.
- **Escala medida**: 874 raízes e 20.320 estabelecimentos em 2026. A estimativa antiga (~1 h por vigência, 15–20 h para todas) não se confirmou: na carga de 21–22/10/2026 foram 44.600 estabelecimentos em ~25 h com `--workers 16`, porque o pool só recebia uma empresa por vez e os workers ficavam parados. Agora a fila é contínua entre empresas (até 2 × workers na fila, listagens adiantadas num pool à parte). Medido em 23/10/2026 nas mesmas 40 raízes (962 estabelecimentos, vigência 2026, sem gravar): antiga 338 s com 8 workers (4,4 chamadas abertas em média), nova 122 s com 8, 88 s com 16 e 80 s com 20. O portal **não** é lento por chamada (mediana do `/calculos` 0,5 s, picos de 20–25 s), mas a latência sobe com a carga (0,5 → 0,7 → 0,9 s): **16 workers** é o ponto bom, ~30 min de rede por vigência; acima de 20 não rende. Erro de estabelecimento vai ao log com o motivo (os 50 primeiros) e o resumo conta por motivo. A busca é paralela (`FAP_CALCULO_SYNC_WORKERS`, padrão 8, máx 20) e o banco só é tocado no fluxo principal, com commit por estabelecimento; falha ao gravar um estabelecimento faz rollback, entra em `erros` e a execução segue.
- **Carga inicial**: `uv run python scripts/fap_calculo_sync.py --somente-novos` — **retomável** (pula o que já tem situação `ok` ou `sem_calculo` na vigência), então sessão expirada no meio (saída 2) se resolve com login novo e o mesmo comando. Filtros `--vigencia`, `--empresa`, `--estabelecimento`; ao fim completa CPF, nascimento, RMI e total pago da Central (`completar_central`), salvo `--sem-completar`.
- **Política incremental**: diária com `--vigencia <ano atual> --vigencia <ano atual + 1>` (as vigências em contestação; ~20 mil chamadas a `/calculos` cada, da ordem de 45–90 min com 8 workers) e completa mensal, sem `--vigencia`. O repositório não traz entrada de crontab — os crons de produção são mantidos à parte.
- **Códigos de saída**: 0 ok, 1 configuração, 2 sessão expirada, **3 incompleta** (`incompleta` no resultado: `erros` > 0, ou a lista de vigências ou a de estabelecimentos de uma raiz falhou; o motivo vai para o log). Se a lista de vigências falha, o script sai com 3 sem completar a Central. 403 e 404 não tornam a execução incompleta.
- **Cálculo refeito por decisão judicial traz o processo no protocolo**: `Processo Judicial nº <CNJ>` (46 caracteres). Com `protocolo` em `VARCHAR(40)` o estabelecimento não gravava (DataError 1406, 23/10/2026); hoje é 80 (`database/alter_fap_calculo_protocolo_length.py`). Erro de gravação vai ao log com código e coluna, nunca o valor (`_motivo_do_banco`).
- **Item que sai de um cálculo mais novo** (recálculo que o deixa de listar) é mantido e aparece na tela como "Ausente no cálculo atual" (`calculo_id` do item diferente do `calculo_atual_id` do estabelecimento), com a data do último `last_seen_at`. A linha expandida mostra o cálculo de origem, o protocolo e o histórico de cálculos do estabelecimento.
- **Collation: nunca fixar no modelo, alinhar à de `benefits` de cada ambiente.** A tela e o MCP comparam `identificador` com `benefits.benefit_number` e `fap_contestation_cats.cat_number` dentro do MySQL, e collations diferentes dão "Illegal mix of collations" (1267). Fixar `utf8mb4_unicode_ci` — a da base local — quebrou a homologação em 20/10/2026, onde `benefits` está em `utf8mb4_0900_ai_ci`. Depois de criar as tabelas, rodar `database/alter_fap_calculo_collation.py`, que lê a collation de `benefits.benefit_number` ali e converte só as duas tabelas novas (idempotente).

### Timezone

Todas as datas de exibição usam `America/Sao_Paulo`. Filtros Jinja: `datetime_sp`, `date_sp`. Helper: `app.utils.timezone.now_sp()`. Datetimes sem `tzinfo` são tratados como UTC antes da conversão.

---

## Arquitetura de Agentes de IA

### Padrão Principal: Composição Sequencial

Agentes são classes Python especializadas, orquestradas em pipelines pela camada de serviços. **Não há framework de orquestração externo** — a composição é feita diretamente em código.

### Padrão de criação de agentes

```python
agent = create_agent(
    model=ChatOpenAI(...),
    response_format=ToolStrategy(PydanticSchema),
    system_prompt="..."
)
response = agent.invoke({"messages": [...]})
result = response.get("structured_response")  # instância do Pydantic model
```

Fallback quando há limite de recursão:
```python
llm = ChatOpenAI(...).with_structured_output(PydanticSchema)
result = llm.invoke([...messages...])
```

### Agentes por Domínio

#### Processamento de Documentos (`app/agents/document_processing/`)

| Agente                         | Responsabilidade                                               |
| ------------------------------ | -------------------------------------------------------------- |
| `AgentDocumentReader`          | Análise técnico-jurídica livre de documentos                   |
| `AgentDocumentExtractor`       | Extração estruturada: número do processo, partes, vara, tipo   |
| `AgentInitialPetitionAnalysis` | Análise de petições iniciais: pedidos, benefícios, fundamentos |
| `AgentDocumentSummary`         | Resumo sintético                                               |
| `AgentPetitionSummary`         | Resumo de petições                                             |
| `AgentSentenceSummary`         | Resumo de sentenças                                            |

**Fluxo:**
```
Arquivo → FileAgent → DocumentProcessorService (Docling/pdfplumber)
       → AgentDocumentExtractor (FAISS local + LLM)
       → AgentInitialPetitionAnalysis (se petição inicial)
       → KnowledgeIngestionAgent (Qdrant + Meilisearch)
```

#### Base de Conhecimento / RAG (`app/agents/knowledge_base/`)

| Agente                         | Responsabilidade                                             |
| ------------------------------ | ------------------------------------------------------------ |
| `ContextRetrievalRoutingAgent` | Decide se busca contexto e qual modo (semântico / full-text) |
| `QueryEnhancerAgent`           | Reescreve a pergunta para otimizar busca semântica           |
| `KeywordExtractionAgent`       | Extrai CPF, CNPJ, número de processo para busca textual      |
| `KnowledgeQueryAgent`          | Orquestrador principal: busca + geração de resposta          |
| `KnowledgeIngestionAgent`      | Ingere documentos no Qdrant e Meilisearch                    |
| `CaseKnowledgeIngestor`        | Ingere base de conhecimento específica do caso               |

**Fluxo de consulta:**
```
Pergunta do usuário
  → ContextRetrievalRoutingAgent (buscar? semântico ou full-text?)
  → QueryEnhancerAgent OU KeywordExtractionAgent
  → Qdrant (semântico) OU Meilisearch (full-text)
  → KnowledgeQueryAgent (gera resposta com fontes + sugestões)
  → TokenUsageService (rastreia custo)
```

#### Geração de Documentos (`app/agents/legal_drafting/`)

- **`AgentTextGenerator`**: Gera petições usando OpenAI Assistants API com `file_search` sobre templates DOCX enviados.
- **`AgentAppealGenerator`**: Gera recursos/apelações.

#### FAP (`app/agents/fap/`)

- **`FapCaseClassifierAgent`**: Classifica um benefício em motivo FAP. Detecta "null tokens" (`"nada consta"`, `"NL"`, `"sem observação"`) e retorna `unable_to_classify=True` nesses casos.
- **`FAPContestationClassifierAgent`**: Classifica justificativas de contestação em tópicos jurídicos. Usa `temperature=0.0`. Limiar mínimo `MIN_CONFIDENCE = 0.80`. Retorna array de tópicos — um benefício pode ter múltiplos tópicos simultâneos. Os tópicos são whitelist configurável (ex: `"ACIDENTE DE TRAJETO"`, `"NEXO TÉCNICO PREVIDENCIÁRIO PENDENTE DE JULGAMENTO"`, `"ERRO DE ESTABELECIMENTO"`, `"PRÉ-FAP"`, ~20 ao total). Prompt e reference são **versionados por law_firm** (tabelas `FapContestationClassifierPromptVersion` e `FapContestationClassifierReferenceVersion`).
- **`FapContestationJudgmentMetadataAgent`**: Extrai metadados estruturados de decisões judiciais FAP (número processo, data, órgão, decisão, fundamentação).
- **`FapSectionGeneratorAgent`**: Popula template DOCX com dados reais. Coleta todos os textos com índices, envia em uma única requisição IA, aplica substituições preservando 100% da formatação. Placeholders não resolvidos são mantidos.
- **`FapPetitionReviewerAgent`** (`app/agents/fap/`): Revisa petições FAP. Suporta análise simples (documento único) e análise comparativa (original vs revisado). Retorna `findings[]`, `missing_documents[]` e `benefits_check{}`. Achados descartados pelo usuário são ignorados por fingerprint em revisões futuras.

> **FAP Review**: agente revisor usa `temperature=0.0` (determinístico).

**Revisão feita no Claude (`review_origin='claude'`).** Pelo MCP, quem revisa é o Claude da conversa, com o modelo que a pessoa escolheu — não o do escritório. Por isso a revisão gravada leva o selo "Feita no Claude" (`templates/fap_review/_selo_origem.html`) e: (1) fica fora de `build_lawyer_statistics` (pontuação e `estatisticas_revisor`); (2) não envia para aprovação — a triagem "versão final" é recusada e o não-admin não muda o status para aprovação quando a última revisão é do Claude (o admin pode); (3) não vira ponto de atenção da revisão seguinte (`_build_prior_attention_points` filtra `intellexia_reviews_only()`). Número, histórico, triagem por achado e "não pertinente" valem igual. **`mudar_status_peticao`** (MCP) muda o status só a pedido do usuário, pelo mesmo `change_petition_status` da tela, com o papel **relido do banco** a cada chamada (o token do MCP guarda um retrato das permissões) e auditoria "via Claude"; fica fora da API, como o resto do Revisor. **`triar_achados_revisao`** (MCP) registra a triagem que o usuário disser — pertinente = "revisado", não pertinente = descarte por impressão digital para o Id Wrike — e conclui a triagem se ele pedir, pelas mesmas `triage_findings`/`complete_triage` do `fap_review_service` que as rotas `check`, `dismiss-feedback` e `complete-triage` da tela chamam; número inválido recusa a chamada inteira. O fluxo anterior (RPI-37: revisão no servidor com o arquivo por link de envio, `curl` ou Drive) saiu em 28/10/2026 — a tabela `fap_review_upload_links` fica no banco até rodar `database/remove_fap_review_upload_links_table.py`.

**Risco do resumo executivo só com achado (RPI-38).** O contrato de saída pede
`main_legal_risks: [{"risk", "findings": [n]}]`, com o número do achado na lista do
próprio JSON. `_parse_findings` leva a posição original pelo saneador (repetição
juntada pela R2 continua valendo pelo original) e `_riscos_com_achados` converte
para a numeração final, guardada em `main_legal_risks_findings`. Sai risco em texto
solto, sem achado, ou apoiado só em achado que conclui estar correto
(`finding_sanitizer.achado_conclui_correto` — não descarta o achado, só tira o apoio).
A tela mostra "achado N" com link para `#ponto-N`; no Claude, a conferência avisa em
`riscos_fora_do_resumo`, sem pedir reenvio.

**Arquivos da revisão gravada** (`fap_review_arquivos_service`, blueprint `fap_review_arquivos`, `/revisao/arquivos/<token>`, desviado no `check_session`): o Claude não manda arquivo pelo MCP — reescreveria 5–10 MB (medido nos DOCX do Revisor) como texto. A gravação devolve `envio_dos_arquivos`: link assinado (`itsdangerous`, 24 h, sem tabela) que aceita o `curl -F peticao=@… -F revisada=@… -F planilha=@…` do ambiente do Claude e a página de soltar arquivos, e preenche as colunas que a tela já usa (`main_document_path`, `compared_document_path`, `benefits_spreadsheet_json`) **uma vez cada** — o link não troca arquivo. Tudo ou nada por envio; tipo conferido pelo conteúdo; permissão relida no envio. O Claude tenta o `curl` uma vez e, se a rede falhar, mostra o link: o ambiente de código do claude.ai só sai pelo proxy da Anthropic, e sessão sem rede responde `Could not resolve host` — mandar por IP ou abrir porta não resolve. **Tabela dos dados dos benefícios**: `conferir_revisao_peticao(beneficios_conferidos=...)` refaz `conferencia_beneficios_service.conferir` e grava `benefits_data_check` no resultado (sem nome do segurado), exibida em `revision_result.html`.

**Resposta cortada no limite de saída (não existe teto de raciocínio).** Nos modelos com thinking o raciocínio sai do **mesmo** orçamento de saída que o JSON; quando consome tudo, o JSON vem cortado no meio e a revisão morre. O `reasoning.max_tokens` do OpenRouter é **aceito e ignorado** pelo `anthropic/claude-sonnet-5` — medido em 09/09/2026 com orçamento pedido de 1.024: 2.699 e 3.813 do jeito que a produção mandava, 3.288 com `max_tokens` no campo que a documentação exige, 2.998 com o provedor fixado em `anthropic`. A documentação promete o contrário; **a medição vence**. O que o provedor honra é `effort` (`medium` → 182, `low` → 0, sem parâmetro → 2.785), que reduz mas não limita — o gasto acompanha a dificuldade da tarefa. Por isso a defesa é `_invocar_com_retomada`: detectar `finish_reason == 'length'` e refazer **uma vez** sem raciocínio (`reasoning.enabled: false`), quando o orçamento inteiro fica para o JSON. A tentativa cortada é contabilizada em `<action>_truncada` — os tokens foram cobrados, e sumir com eles esconderia o custo real. Duas armadilhas na hora de investigar isso: `langchain-openai` envia **`max_completion_tokens`**, não `max_tokens`, então regras do provedor ancoradas nesse campo nunca se aplicam; e a mensagem de erro precisa separar "JSON malformado" de "saída cortada" — trocar uma pela outra custou um mês de investigação no alvo errado. Em produção o raciocínio saltou de 8–13k (até 11/08/2026) para 35–65k (de 14/08 em diante) sem nenhuma mudança nossa e com o mesmo modelo: qualquer defesa aqui tem de sobreviver a o provedor mudar de comportamento sozinho.

**Regras de negócio FAP embutidas no código:**
- Status bruto do FAP Web é normalizado: `"em andamento"`, `"EM ANÁLISE"` → `"analyzing"`.
- Tópicos FAP de um benefício ficam em `Benefit.fap_contestation_topics_json` (array JSON). Campo legado `fap_contestation_topic` (string única) ainda existe.
- `FapWebContestacao` com mesmo `(law_firm_id, contestacao_id)` → UPDATE, não INSERT (deduplicação; a raiz fica fora da chave).
- **A raiz da contestação sai sempre de `app.utils.cnpj.raiz_contestacao_fap`.** O portal manda `cnpj`/`cnpjRaiz` como número: 07.718.633/0081-63 chega como `7718633008163`, e os 8 primeiros dígitos disso (`77186330`) esconderam 370 contestações da UNIDASUL do filtro por raiz de 02/07 a 20/10/2026 (E01 da R09). Completar o `cnpj` para 14 antes de cortar também não serve sozinho — nas vigências antigas o item não traz `cnpj` e a raiz da empresa virava `00000079`. Procurações guardam a raiz **sem** o zero (decisão de `c9c90eb`); quem compensa é o filtro (`filtrar_por_outorgante` na tela, `filtrar_por_raiz_outorgante` no MCP).
- **Relatórios do mesmo CNPJ + vigência nunca processam em paralelo.** A linha de 1ª e a de 2ª instância do portal compartilham o protocolo e baixam o mesmo PDF; processados juntos, cada um procurava o NB antes de o outro gravar e os dois inseriam (27/08/2026, relatórios 33389/33390). `process_single_report` abre a transação em **READ COMMITTED** e `_upsert_benefits_from_report` trava a linha de `fap_vigencia_cnpjs` em `FOR UPDATE` até o commit. As duas peças são necessárias: no REPEATABLE READ a trava serializa mas o segundo relatório continua lendo o snapshot anterior e duplica igual (`tests/test_fap_report_corrida_beneficio.py`, precisa de MySQL). Duplicatas antigas: `database/remove_duplicate_benefits.py` mescla na linha **mais adiantada** (2ª instância decidida vence), não na mais antiga — depois da duplicata só a de menor id recebia os relatórios seguintes.
- Marcar primeira instância como deferida pode ser feito em lote para todos os benefícios de uma vigência.
- Prompt do classificador é customizável por escritório sem alterar código.
- **Categoria FAP sai da justificativa da empresa, uma chamada por texto distinto** (`classify_benefits_by_justification`, script `scripts/classificar_categoria_fap.py`, simula por padrão). Texto = justificativa da 1ª instância, a da 2ª só sem a da 1ª, nunca o parecer (`_justificativa_para_categoria`, também usado pelo botão "Classificar"). Textos iguais — modelos do escritório, recurso que reitera a 1ª instância — vão à IA uma vez: na homologação, 30.905 textos para 64.628 benefícios (~US$ 84) contra 119.906 decisões (~US$ 326) do caminho antigo por decisão (`classify_fap_benefits.py`). Um texto genérico pode valer para dezenas de benefícios: conferir a amostra (`--limite 50`) antes do `--aplicar`.

**Workflows FAP:**

```
# Sincronização + Classificação
FapPanel → FapWebService.fetch_contestacoes(cnpj, year)
  → cria/atualiza FapWebContestacao + ChangeHistory
  → FAPContestationClassifierAgent.classify(benefit_description)
     → carrega prompt + reference ativos (por law_firm)
     → OpenAI temperature=0.0
     → retorna selected_topics (confidence >= 0.80)
  → salva em Benefit.fap_contestation_topics_json

# Geração de Petição
Petitions.generate → AgentDocumentGenerator (raiz legado)
  → carrega template DOCX
  → FapSectionGeneratorAgent.populate_template(case_data)
     → textos + dados → OpenAI → mapeamento → aplica
  → salva Petition (DOCX)

# Revisão de Petição
FapReview.revision [POST]
  → upload DOCX (+ opcional: comparativo + planilha XLSX)
  → cria FapReviewExecution (status=processing)
  → FapPetitionReviewerAgent.review()
     → findings, missing_documents, benefits_check
  → persiste result_json; workflow_status evolui até "ready_for_filing"
```

---

## Camada de Serviços

| Serviço                                | Responsabilidade                                          |
| -------------------------------------- | --------------------------------------------------------- |
| `DocumentProcessorService`             | Conversão de documentos, extração de tabelas, FAISS local |
| `KnowledgeBaseProcessingService`       | Orquestra pipeline completo: arquivo → banco de dados     |
| `TokenUsageService`                    | Rastreia tokens e calcula custo USD por chamada LLM       |
| `TokenAnalyticsService`                | Agregações/relatórios de uso de tokens                    |
| `FapContestationJudgmentReportService` | Processa relatórios de julgamento FAP                     |
| `FapWebService`                        | Integração web para dados FAP                             |
| `email_service`                        | Envio de e-mail por SMTP (`smtplib`); config no `.env`    |
| `fap_digest_service`                   | Contestações recentes — fonte única do widget do dashboard e do e-mail |
| `fap_procuracoes_service`              | Procurações FAP: upsert com diff campo a campo (`TRACKED_FIELDS`), histórico de mudança e os dois builders de e-mail — fonte única do script dedicado, da etapa do cron completo e da rota `POST /fap-panel/sync/procuracoes`. Só `ALERT_FIELDS` (situação e vigência) gera alerta; o resto fica como auditoria. **"Nova" no alerta exige `data_cadastro` recente** (`NOVA_CADASTRO_DIAS`): o portal oscila e às vezes devolve pela primeira vez procurações de anos atrás (09/09/2026: 38 de 2022–2025 junto com a única nova de verdade). Essas vão para o bloco "Apareceram agora no portal" (`descobertas`) e não disparam o e-mail sozinhas |
| `fap_company_sync_service`             | Empresas do Painel FAP (`fap_companies`) — fonte única do cron, do botão do Painel FAP e da importação da Central. A lista é a **união** que o seletor "CNPJ Raiz" da tela de contestações do portal usa: `/procuracoes/empresas` **mais** `empresasVinculadas` do `/oauth2/token` (empresas vinculadas ao CPF no gov.br, com ou sem procuração). Só com a primeira o grupo Vale ficava fora da sincronização — a API devolve as contestações delas normalmente (29/09/2026: 16 vinculadas, 9 sem procuração). **Poda suspensa quando as vinculadas vêm com erro** (sessão parcial), senão as empresas só por vínculo seriam apagadas |
| `fap_calculo_client` / `fap_calculo_parser` | Consulta do FAP do portal (os insumos de cada cálculo: `/calculos`, `/calculos/{id}/beneficios/` com a barra final = B91–B94 juntos, `/cats`) pelo mesmo `_get` do `FapWebService`; 404 = sem cálculo (lista vazia), 403 = sem acesso, 401 = sessão expirada. CNPJ/CPF/NB chegam como número — o parser devolve os zeros |
| `fap_calculo_sync_service`             | Sincroniza a Consulta do FAP para `fap_calculo_itens`: `buscar_estabelecimento` (só rede, thread-safe), `gravar_estabelecimento` (só banco), `sincronizar` (todas as vigências/empresas em paralelo, retomável com `somente_novos`) e `completar_central` (CPF, nascimento, RMI e total pago dos benefícios da Central, sem rede). Script `scripts/fap_calculo_sync.py`. Ver a seção "Benefícios do cálculo FAP" |
| `fap_anexos_service`                   | Anexos das contestações (FB-08): `GET .../calculos/{id}/anexos` lista o que a empresa juntou à contestação que gerou cada recálculo ("Visualizar Anexos" da Consulta do FAP; por benefício, massa salarial, vínculos, rotatividade) e `.../anexos/{id}/download` devolve JSON `{nome, base64}`. **A lista pela contestação (`/anexos?idContestacao=`) é da Dataprev: 403 para o escritório** — contestação sem recálculo publicado não tem anexo visível. Duas etapas: `executar` copia para `instance/fap_anexos/<escritório>/<vigência>/<CNPJ>/<recálculo>/` (`_anexos.json` + `indice.csv`, sem banco) e `registrar` carrega em `fap_contestacao_anexos` (`database/add_fap_contestacao_anexos_table.py`): liga ao benefício da Central **em Python** (vigência + CNPJ + NB → `benefit_id`, nunca JOIN de texto), lê o texto pelo PyMuPDF (amostra: 40 de 40 com texto, sem OCR) e classifica por regra em `fap_anexos_conteudo` (CONBAS, INFBEN, HISMED com CID, CAT com tipo, CNIS, eSocial). Script `scripts/fap_baixar_anexos.py` — **simula por padrão**, `--baixar` copia e registra, `--registrar` só registra; retomável. **Digitalizados**: na GIASSI 76 de 318 sem texto (a amostra aleatória de 40 não tinha nenhum — varia por empresa); o tipo sai do nome do arquivo (`tipo_pelo_nome`) e o texto do OCR (`--ocr --minutos N`, RapidOCR que veio com o Docling — o servidor não tem Tesseract; ~8 s/página com o servidor carregado, perde acento e cola palavras, então leva `ocr: true` em `campos_json` e a tela/o Claude avisam). A fila do OCR vai por valor (HISMED, CAT e não identificados antes; CONBAS/INFBEN, que a busca acha pelo NB, por último) e cada PDF é tentado uma vez (`ocr_tentado`). **Rotina em produção (crontab do root, 19/11/2026)**: 21h todo dia, `fap_calculo_sync.py` das vigências do ano e do seguinte (é ela que descobre os recálculos novos) seguido de `--baixar --somente-novos` (pula recálculo com `_anexos.json`, inclusive o vazio de quem não tem anexo — os anexos de um recálculo publicado não mudam); 01h30 `--ocr --minutos 240`; 1º domingo do mês, 02h, varredura completa (`--baixar`), para recálculo de vigência antiga. As três usam `flock` (`/tmp/fap_anexos.lock` nas de download). **Um download por anexo**: o portal lista os anexos da contestação em **cada estabelecimento** da empresa (medido em 24/11/2026: 244.990 entradas nas listas para 82.185 anexos distintos); o mesmo id em outro recálculo vira link físico para o arquivo já baixado (`encaminhar`/`concluido` em `executar`), e `--deduplicar` troca por link as cópias que a primeira carga gravou (76 GB, ~2/3 repetição). Downloads em `ProcessPoolExecutor` (spawn, 500 tarefas por processo) quando é o script que baixa: numa thread de vida longa o custo por arquivo crescia sem parar (de 1.000 em 1,5 min para 1.000 em 25 min, CPU no sistema). Medido em 18/11/2026: 36.389 recálculos em produção; amostra de 400 (2026) = 1.628 anexos, 216 MB |
| `fap_anexos_busca_service`             | Anexos das contestações: índice Meilisearch próprio (`FAP_ANEXOS_MEILI_INDEX`, teste `fap_anexos_test`, `law_firm_id` em todo filtro; NB/CNPJ/raiz como filtro exato), busca com queda para `LIKE` no banco, documentos do benefício e o recorte "Deferimento × documento" (por instância, agregado no banco — `CASE` com subconsulta no `GROUP BY` quebra o `only_full_group_by`) — fonte única da Central (botão do clipe, filtro com/sem documento, cartão; a página como PNG em `/disputes-center/anexos/<id>/pagina/<n>.png`, `url_paginas` no MCP/API, para o "print" colado na peça), da linha do cálculo FAP e das tools `pesquisar_documentos_contestacao`/`ler_documento_contestacao` + `GET /api/v1/fap/documentos-contestacao[/{id}]`, módulo `disputes_center` (o HISMED tem CID) |
| `fap_beneficio_portal_service`         | Completa CPF, nascimento, RMI e total pago dos benefícios da Central pela Consulta do FAP (E02/E04 da R09): duas chamadas por vigência (CNPJ + ano da `fap_vigencia_cnpjs`), casa pelo NB; CPF e nascimento o portal sobrescreve, RMI e total pago só preenchem vazio. Script `scripts/fap_completar_beneficios.py` — **simula por padrão**, grava com `--aplicar`. Na base local: 2.899 de 2.899 benefícios achados, 527 vigências em 144 s com 8 workers |
| `conferencia_beneficios_service`       | Conferência de dados de benefícios (o que uma petição/planilha diz × a base): número + CPF, NIT, espécie, DIB, DCB, nascimento, CNPJ, vigência, nome e CAT contra a Central e o cálculo FAP do escritório, sem IA e **sem gravar a entrada** — fonte única de `conferir_dados_beneficios` (MCP), `POST /api/v1/fap/beneficios/conferir` e da etapa 2 do Revisor no Claude (divergência vira achado). Alertas da base: excluído do cálculo, fora do cálculo (**só** em estabelecimento sincronizado `ok` com itens — ausência sem cálculo lido não quer dizer nada), não contestado, CNPJ atribuído diferente, deferido, indeferido nas duas. Nome só do já revelado. O corpo da API usa o tipo de parâmetro `objetos` (lista JSON) |
| `fap_review_service`                   | Regras do Revisor (status da petição, auditoria, fingerprint de achado, estatísticas por advogado) — fonte única da tela e do MCP. `check_new_revision_allowed`/`running_revision`/`describe_new_revision_block` recusam Id inválido, petição travada e revisão em dobro; `fail_if_stuck` (watchdog); `change_petition_status` (regras de mudança de status, fonte única da rota da tela e do `mudar_status_peticao` do MCP; levanta `StatusChangeRefused` com o status HTTP). Triagem dos achados: `triage_state`, `set_finding_checked`, `set_finding_dismissed`, `triage_findings` (lote) e `complete_triage` — fonte única das rotas de triagem da tela e do `triar_achados_revisao`; levantam `TriageRefused`. Origem da revisão: `REVIEW_ORIGIN_CLAUDE`, `is_claude_review`, `intellexia_reviews_only()` (filtro SQL), `latest_revision_is_claude` |
| `fap_review_claude_service`            | **Revisão feita no Claude**: o Claude do usuário revisa o anexo na conversa com as instruções do agente do escritório e o IntellexIA só confere e grava. `instrucoes` (prompt do `FapPetitionReviewerAgent.montar_prompt_sistema` + mensagem da tarefa, em partes de até 40 mil caracteres cortadas em fim de linha; **casos de referência sob consulta** por `ler_manual_revisor` — em homologação eram 197 mil caracteres, 60% das instruções, e a conversa compactava e perdia o formato do JSON; formato repetido no fim), `conferir` (chaves de primeiro nível do contrato, `formato_esperado` em erro e aviso, reenvio pedido quando item sai por formato, `montar_resultado` = mesmo parse/saneador do agente sem o texto da petição, rascunho em `fap_review_drafts` por 24 h, "não pertinente" marcado) e `gravar` (só o dono do rascunho, idempotente, petição nova exige Id Wrike, `review_origin='claude'`). **Planilha de benefícios**: nem planilha nem petição chegam ao IntellexIA, então `script_planilha` entrega ao Claude o próprio `app/utils/planilha_beneficios.py` (fonte única da tela também; só stdlib + openpyxl, sem nada do app) sem docstring nem anotação, para ele rodar no ambiente dele; a conferência só aceita o resultado com a `script_versao` atual (hash do código) — sem ela seria comparação de olho — e o grava como `benefits_spreadsheet_review`, o bloco da tela. Spec `docs/superpowers/specs/2026-10-28-revisor-no-claude-design.md` |
| `fap_review_arquivos_service`          | Arquivos da revisão feita no Claude, anexados depois de gravar: link assinado de 24 h (curl do Claude ou página de soltar), conferência do tipo pelo conteúdo, colunas da tela preenchidas uma vez cada — ver "Arquivos da revisão gravada" |
| `notification_service`                 | Agendamento e envio das notificações (hoje: Resumo FAP)   |
| `api_token_service`                    | Tokens pessoais da API: criar (texto só na resposta), listar, revogar (dono ou admin do escritório), autenticar com as permissões atuais do usuário — fonte única da tela Minha API, do MCP e do `public_api` |
| `public_api_catalogo`                  | Registro das rotas da API (`Rota`/`Param` → handler do MCP), leitura e validação de parâmetros, teto de página, OpenAPI, resumo por linha e exemplo `curl` — fonte única das rotas e da documentação |
| `prompt_library_service`               | Biblioteca de IA: visibilidade, edição, versões, favoritos, recomendado, aviso de CPF/CNPJ, campos `{{...}}`, importar/baixar skill do Claude e os comandos do IntellexIA lidos por AST — fonte única da tela `/prompts` e do MCP |
| `skills_git_client`                    | Skills no GitHub: todo acesso ao `git` por SSH isolado aqui (clone/atualização em `instance/skills_github/`, leitura no commit, commit e `push` sem force, tempo-limite; distingue push recusado, autenticação e rede) |
| `skills_github_service`                | Skills do escritório ↔ GitHub: pasta ↔ item, trazer, enviar, conflito, aprovação pelos admins, trava, `rodada_completa` (cron) e `sincronizar_agora` (tela). Ver "Biblioteca de IA" |
| `public_api_campos`                    | Campos de resposta de cada rota da API (`Campo`): conferência contra a resposta real, schema do OpenAPI, tabela e exemplo de JSON da documentação |
| `peticao_prints_service`               | Prints das petições protocoladas: legendas lidas do .md da Base, figura extraída do PDF do Drive na hora (cache em `instance/prints_peticoes/`), acesso ao PDF por arquivo — fonte única do `prints_das_peticoes`, da rota da API e da imagem na Base. Ver a seção "Prints das petições protocoladas" |
| `fap_portal_print_service`             | Print da Consulta do FAP ao vivo: valida escritório e CNPJ da base, roda o `fap_portal_navegador` (Playwright) num subprocesso com trava de um navegador por vez, guarda as imagens por 7 dias — fonte única do `print_consulta_fap`, da rota da API e da imagem no Painel FAP. Ver a seção "Print da Consulta do FAP" |
| `access_audit_service`                 | Auditoria de acesso: registro de visitas de tela, estatísticas de atividade/online e uso do MCP (`record_mcp_call`, conexão por usuário, funções usadas) — fonte única do dashboard admin |
| `comunica_pje_client`                  | Cliente HTTP da API pública do Comunica PJe/DJEN — todo acesso isolado aqui; pacing global + regras de rate limit (ver seção "Integração Comunica PJe") |
| `communication_monitor_service`        | Monitoramento de Processos: sincronização por OAB e por caderno (dedup por hash da API), descoberta de processos (`origin='comunica_auto'` + triagem), explicação IA com cache (`explain_communication`), queries da tela e das tools MCP — fonte única |
| `google_drive_client`                  | Google Drive pela conta de serviço — todo acesso autenticado isolado aqui: token JWT, listagem, metadados, download/exportação conferidos (ver seção "Integração Google Drive") |
| `drive_ingestion_service`              | Tela do Google Drive: lista ao vivo do que foi compartilhado + envio a peça-modelo, decisão ou Base de Conhecimento pelas portas que cada base já usa |
| `drive_peticao_service`                | Importação automática do Drive: petição protocolada pela ficha do `PeticaoProtocoladaAgent` no formato do lote .md (gravação pelas funções do lote), decisão para a fila da Jurisprudência (lida no próprio script), o resto em triagem; registro em `drive_ingestions` — ver seção "Integração Google Drive" |
| `lote_md_import_service`               | Lote de Markdown do escritório (`decisoes/` + `peticoes_protocoladas/`, cada uma com `_INDICE_*.csv`) → Jurisprudência, Peças-modelo e Base de Conhecimento pelas portas de cada base. Arquivo entra **como veio** (cópia byte a byte, nome original); a ligação sai do CSV — "PDF de origem" = `nome_arquivo` do Banco Mestre, "Link" = `source_drive_file_id`. Impugnação vai às Peças-modelo **e** à Base. A Base é indexada pelo próprio lote e já entra concluída, com categoria e tags do CSV — **não passa pelo `process_knowledge_base`**, que pediria extração à IA e ligaria petição protocolada a processo judicial (criando processo/cliente). O "Link" do CSV vai para `knowledge_base.source_url` (`database/add_knowledge_base_source_url_column.py`): botão "Abrir original no Drive" no detalhe e `url_original` nas tools MCP da Base. `planejar` só lê, `executar` grava; rodar de novo pula o que já entrou, retoma peça/arquivo interrompido no meio e só completa o link do que entrou sem ele. Script: `scripts/importar_lote_md.py` (pasta padrão `instance/importacao/lote_md/`) |
| `inlabs_client`                        | Cliente HTTP do INLABS (Imprensa Nacional) — todo acesso isolado aqui: login, cookie de sessão, montagem de URL, retry com teto, timeout e relogin transparente |
| `dou_xml_parser`                       | XML do DOU → dicts. Função pura, sem rede/banco/Flask — a peça que muda se a Imprensa Nacional alterar o schema |
| `dou_ingestion_service`                | Ingestão do DOU: download → disco → parse → upsert → auditoria. Dedup por chave da matéria, janela de reverificação e retenção de PDF — fonte única da tela e do cron |
| `dou_edicao_service`                   | Edição do dia do DOU: sumário por órgão-raiz (primeira página), contagem por órgão e tipo, últimas datas e período do acervo — fonte única da tela da edição, do leitor e das tools MCP de edição |
| `dou_search_service`                   | Busca no acervo do DOU (Meilisearch): extração e normalização de CNPJ/processo, indexação e consulta com facetas — fonte única da tela de busca |
| `dou_alert_service`                    | Alertas no DOU: validação de CNPJ (mod 11), carteira do escritório, casamento exato e por raiz, gravação dos hits de regra, geração e triagem — fonte única da tela `/dou/alertas`, do gancho na ingestão, do digest e do backfill |
| `dou_rule_service`                     | Regras de palavra-chave do DOU: normalização, casamento por fronteira de palavra (sem modo OU), peneira SQL e o teste antes de salvar — **não sabe o que é alerta**, devolve `{article_id: [rule_id]}`. Ver a seção "Alertas por palavra-chave no DOU" |
| `jurisprudence_normalizer`             | Base de Jurisprudência: normalização pura (instância, resultado, tribunal/órgão/UF, vigência, sinônimos da busca, citação pronta) |
| `jurisprudence_service`                | Base de Jurisprudência: registro bruto → decisão (planilha, PDF e correção manual pelo mesmo caminho), resolução de teses, duplicata |
| `jurisprudence_import_service`         | Importação da planilha Banco Mestre FAP: conferência sem gravar + importação idempotente |
| `jurisprudence_search_service`         | Pesquisa da base (SQL + Python): sinônimos, facetas disjuntivas, cartão por processo, trecho grifado — fonte única da tela e da busca do wizard |
| `jurisprudence_thesis_service`         | Correspondência de teses: ligar, mesclar/desfazer, sem equivalente, sugestões da IA em segundo plano |
| `jurisprudence_upload_service`         | Fila dos PDFs lidos pela IA: envio, leitura, duplicata para revisar, tentar de novo, reprocessar decisão |
| `jurisprudence_generation_service`     | Jurisprudência na impugnação: sugestões por tese para o wizard e o bloco do prompt |
| `process_knowledge_service`            | Base de Conhecimento do Painel de Processos: contagens das abas, pendências das duas bases, cobertura por tese e busca nas duas — fonte única do hub |
| `process_radar_service`                | Radar da Mesa de Trabalho (providências IA + publicações não lidas + movimentação DataJud) — fonte única do widget do Painel de Processos (`build_radar`) e do e-mail Resumo do Radar (`build_radar_digest`) |
| `JudicialSentenceAnalysisService`      | Análise de sentenças judiciais                            |
| `DataJudApi`                           | Integração com API DataJud do CNJ                         |
| `SgtTpuService`                        | Integração com SGT-TPU (tabelas processuais unificadas)   |
| `OpenCnpjService`                      | Consulta CNPJ via API pública                             |

`app/services/knowledge_base/` contém helpers menores: `chat_context`, `search_helpers`, `session_helpers`.

---

## Variáveis de Ambiente Importantes

```bash
# Ambiente e secrets
ENVIRONMENT=development          # ou 'production'
SECRET_KEY=...                   # ALTERE em produção
OPENAI_API_KEY=...
MEILISEARCH_API_KEY=...

# Login com Google (opcional — em branco desativa o botão na tela de login)
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...

# MySQL (produção; ou quando DATABASE_TYPE=mysql)
DATABASE_TYPE=mysql
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=...
MYSQL_PASSWORD=...
MYSQL_DATABASE=intellexia

# Modelos LLM
QUERY_MODEL=gpt-4o-mini
KB_ROUTER_MODEL=gpt-5-nano
KB_QUERY_MODEL=gpt-4o-mini
EMBEDDING_MODEL=text-embedding-3-small
VECTOR_SIZE=1536
OPENAI_MAX_TOKENS=2000
OPENAI_TEMPERATURE=0.7

# Serviços externos
QDRANT_HOST=localhost
QDRANT_PORT=6333
QDRANT_COLLECTION=knowledge_base
MEILISEARCH_HOST=http://localhost:7700

# Config do agente KB
KB_MAX_CONTEXT_RESULTS=10
KB_MAX_CONTEXT_CHARS_PER_SOURCE=3000
KB_AGENT_RECURSION_LIMIT=10
KB_MAX_HISTORY_MESSAGES=10
KB_MAX_HISTORY_CHARS=12000

# Processamento de documentos
MAX_CHARS_PER_CHUNK=1500
SUMMARY_MAX_CHARS=50000

# Nome do segurado por CPF (opcional — em branco esconde o botão "Revelar nome")
CPF_NOME_API_KEY=...                    # token do fornecedor; expira a cada 30 dias
CPF_NOME_API_URL=https://api.cpf-brasil.org
CPF_NOME_LIMITE_DIARIO_MCP=30           # consultas pagas por usuário/dia pelo MCP + API, somados

# API do IntellexIA (/api/v1)
API_LIMITE_POR_MINUTO=120               # por token, em memória por worker

# Skills do escritório ↔ GitHub (opcional — sem REMOTE e LAW_FIRM_ID a sincronização fica desligada)
SKILLS_GIT_REMOTE=git@github-skills:advrodriguez/skills-intellexia.git
SKILLS_GIT_BRANCH=main
SKILLS_GIT_PATH=plugins/intellexia/skills
SKILLS_GIT_LAW_FIRM_ID=1
SKILLS_GIT_ENVIAR=false                 # true só em produção (main) e em hml no ramo homologacao; dev apenas traz
SKILLS_GIT_DIR=instance/skills_github   # cópia local do repositório (relativa ou absoluta); a trava fica dentro

# INLABS / Diário Oficial da União (opcional — em branco desativa a captura)
INLABS_EMAIL=...
INLABS_PASSWORD=...
DOU_SECOES=DO1,DO2,DO3,DO1E,DO2E,DO3E   # padrão: todas
DOU_RECHECK_DAYS=7                      # janela de reverificação
DOU_PDF_RETENTION_MONTHS=24             # 0 = nunca podar
DOU_DOWNLOAD_TIMEOUT=120                # segundos
DOU_MEILI_INDEX=dou_articles            # índice da busca
```

---

## Convenções do Projeto

- **Blueprints**: um por módulo de negócio, com sufixo `_bp`. Registrar em `main.py` e exportar em `app/blueprints/__init__.py`.
- **Saída estruturada**: agentes retornam Pydantic models, não strings livres.
- **Degradação graciosa**: todo agente tem fallback (regex, LLM direto sem tools, resposta simplificada).
- **Rastreamento de tokens**: toda chamada LLM deve passar por `TokenUsageService`.
- **Model Picker de IA (frontend)**: usar componente padronizado e reutilizável, sem duplicar modal por tela.
  - Macro: `templates/partials/model_picker_modal.html`
  - CSS: `static/css/model-picker-modal.css`
  - JS: `static/js/model-picker-modal.js`
  - Regra: telas devem instanciar `window.ModelPickerModal(...)` e usar callbacks (`onSelect`, `getSelectedModelId`) para integrar estado local.
  - Não copiar HTML/JS/CSS do modal para templates de feature; evoluções devem ocorrer no componente compartilhado.
- **Tabelas PDF**: lógica de carry-over para células vazias (CNPJ/NIT que se repetem em linhas).
- **Dual vector store**: Qdrant para busca conceitual, Meilisearch para busca por termos exatos (CPF, CNPJ, número de processo).
- **Filtro de tenant obrigatório**: toda query de listagem filtra por `law_firm_id`. Nunca expor dados de outro escritório.
- **Permissão no MCP**: `require_module(k)` espelha o módulo; `require_admin(k)` espelha também o `require_admin_user` das telas (dados restritos a admin, como desempenho individual). O MCP não pode ser porta lateral para o que a tela protege.
- **Número de processo no MCP**: `buscar_por_numero_processo` procura um número em todas as bases (Base de Conhecimento, Jurisprudência, Peças-modelo, Painel de Processos), cada uma com o módulo da tela. Toda busca por número passa por `app/utils/cnj.filtro_numero_processo` (só dígitos, completo = igual, parcial = contém, mínimo 7) — `varios_numeros=True` para coluna que guarda mais de um número, como `knowledge_base.lawsuit_number`.
- **Paginação das tools MCP**: listagens usam `mcp_server/tools/pagination.py` (`limite`/`deslocamento`, envelope com `tem_mais` + `proximo_deslocamento`). Todo `order_by` paginado **precisa terminar no `id`** — os dados vêm de carga em lote e empates no critério de ordenação fazem `LIMIT/OFFSET` pular e repetir linhas sem avisar.
- **Datetimes em UTC no banco**; exibição em SP via filtros Jinja.
- **Poppler** é dependência externa para converter PDF → imagem em petições (`pdf2image`). Instale via chocolatey/scoop/apt/brew.

---

## Convenções Frontend

- **Base de layout**: `templates/layout/base.html`. Todos os templates herdam dele.
- **Painel de notificações (header)**: os contadores de pendência por módulo ficam **agrupados no lado esquerdo** da header (`templates/partials/header.html`, container `.module-counters`), um chip por módulo com nome + badges coloridos por fila (cores dos status em tela; badge some quando zerado). É o padrão para qualquer novo contador de módulo — **não criar ícones soltos no lado direito**. Receita: (1) função de contagem na camada de serviço (um `COUNT` barato, filtrado por `law_firm_id`); (2) `app_context_processor` no blueprint do módulo injetando os números (sensível a papel quando aplicável — ex.: fila de aprovação do Revisor só para admin); (3) chip no header gated por `can_view_module('<módulo>')`. Exemplos: `communications` (não lidas), `fap_review` (filas aguardando ajustes/aprovação) e `dou` (saúde da captura).
  **Badge é pendência, nunca volume.** O chip do `dou` fica sempre visível (atalho para o módulo), mas **não mostra contagem de matérias**: o acervo só cresce, e um número que nunca desce ao lado de badges de pendência ensina a ignorar a área. Os badges dele são captura falhada (âmbar) e captura parada (vermelho), e o destino do clique muda com o estado — Captura quando há pendência, acervo quando não há. A tolerância de "parada" é em **dias úteis** (2), porque o DOU não sai no fim de semana e uma contagem em dias corridos alarmaria toda segunda-feira.
- **Componentes compartilhados**: reutilizar o que existe em `templates/partials/` antes de criar novo.
- **CSS/JS sem versão no endereço ficam velhos no navegador**: o modal da Biblioteca de IA chegou ao usuário com o HTML novo e o CSS antigo (sem estilo nenhum nos cards). `static_versionado('css/x.css')` (global Jinja, em `prompt_library.py`) acrescenta `?v=<mtime>` — usar em estático novo ou que muda junto com o template.
- **`page_hero`**: se a tela já usa esse padrão, mantê-lo. Preservar breadcrumbs, mensagens flash e estados de carregamento/erro.
- **Responsividade**: garantir funcionamento em desktop e mobile sem quebrar o layout existente.
- **JavaScript**: evitar frameworks novos; priorizar JS nativo no padrão atual do projeto. Reutilizar helpers existentes antes de criar utilitários paralelos. Tratar estados vazios e falhas de API com mensagens claras ao usuário.
- **CSS**: preferir estilos locais da página apenas quando necessário. Evitar colisão com estilos globais e manter nomenclatura clara. Preservar consistência visual entre módulos (cards, badges, formulários, tabelas).

---

## Boas Práticas de Alteração

- Fazer mudanças pequenas, focadas e consistentes com o estilo local do arquivo.
- Evitar refatoração ampla sem necessidade funcional clara.
- Preservar compatibilidade com o fluxo atual baseado em blueprints.
- Reutilizar serviços e helpers existentes antes de criar lógica paralela.
- Evitar novas dependências sem necessidade clara.
- Priorizar funções pequenas e reutilizáveis em vez de duplicação.
- Em caso de conflito entre documentação e código atual, o código prevalece.

---

## Domínio Jurídico

- **FAP**: Fator Acidentário de Prevenção — índice que ajusta alíquota previdenciária da empresa.
- **Benefício B91/B94**: auxílio-acidente / auxílio-doença acidentário.
- **NIT**: Número de Identificação do Trabalhador.
- **Polo ativo/passivo**: partes do processo (autor/réu).
- **Pedidos**: lista de requerimentos da petição inicial.
- **DataJud**: API do CNJ para consulta de processos judiciais.
- **SGT-TPU**: sistema de tabelas processuais unificadas do CNJ.
- **CAT**: Comunicação de Acidente de Trabalho.
- **CNIS / INFBEN**: extratos previdenciários do segurado/benefício.
