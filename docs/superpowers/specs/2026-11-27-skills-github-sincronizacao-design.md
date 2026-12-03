# Skills do escritório sincronizadas com o GitHub

Card: [Integração das Skills do Intellexia com o GitHub](https://trello.com/c/IVF82ht1).

## Por quê

O escritório mantém as skills do Claude no repositório privado
`advrodriguez/skills-intellexia` (organização GitHub `advrodriguez`). O
repositório é um **plugin do Claude** ligado à organização no claude.ai
("Plugins & skills → Sync from GitHub"): o que entra na `main` vira skill de
todo mundo do escritório, sem instalar nada. Hoje quem edita é a Daniella, pelo
Claude Code.

A Biblioteca de IA (`/prompts`) também guarda prompts, agentes e skills do
escritório. A direção do produto é o **IntellexIA virar a fonte oficial** das
skills e o GitHub passar a ser o **canal de entrega** para o Claude da
organização. Enquanto a transição acontece, a Daniella continua editando no
GitHub, então a sincronização é **nos dois sentidos**:

- editou no GitHub → aparece na Biblioteca como versão nova;
- editou na Biblioteca → vai **direto para a `main`** (decisão do Thiago em
  27/11/2026: sem pull request de aprovação, porque o IntellexIA será a fonte
  oficial).

## Confirmado com a Daniella (card, 27/11 e 03/12/2026)

- Commit direto na `main`: a aprovação na Biblioteca já é a conferência.
- A versão do `plugin.json` **sobe sempre** (regra que ela pôs no passo a passo
  do README).
- Podemos acrescentar no README que editar pela Biblioteca também publica.
- **Do GitHub para a Biblioteca vem tudo**, inclusive scripts (`.py`) e modelos
  (`.docx`); **da Biblioteca para o GitHub, só os textos** — código só se muda
  pelo GitHub. Motivo: o texto da skill chama funções do script (a Organização da
  Inicial 0.4 usa `preparar_ocr()` e `grifar_campo()`, que só existem no
  `grifo_foxit.py` novo); texto novo com script velho é skill quebrada. 9 dos 10
  últimos envios mexeram em `.py`.

## O repositório hoje (lido em 03/12/2026)

```
.claude-plugin/marketplace.json          # marketplace "skills-intellexia", 1 plugin
README.md                                # tabela das skills + regras
plugins/intellexia/.claude-plugin/plugin.json   # {"name","description","version": "1.5.7"}
plugins/intellexia/skills/
  criacao-inicial-fap/{SKILL.md, assets/modelo_inicial_fap_v3.docx (610 KB),
                       references/*.md|.txt, scripts/{docx_fap,montar,pdf_fap,preparar}.py}
  fap-juris/SKILL.md
  maestro-intellexia/{SKILL.md, licoes.md, mapa.md, relato-correcao.md}
  organizacao-da-inicial/{SKILL.md, scripts/grifo_foxit.py, teses/*.md}
  relato-de-correcao/SKILL.md
  revisor-de-peticoes-iniciais/{SKILL.md, "Modelo", "Relato de uso"}
  verificador-de-inconsistencias/{SKILL.md, "Regras do verificador"}
```

Tamanho da pasta de skills ≈ 1,1 MB. Commits da Daniella no formato
`plugin 1.5.7: organizacao-da-inicial v0.4 e maestro v1.5.3 (…)`; skill nova sobe
o MINOR do plugin (1.4.x → 1.5.0), ajuste sobe o PATCH.

- **Frontmatter** só com `name` (= nome da pasta) e `description`; às vezes a
  description vem entre aspas simples. Tem de voltar **igual**.
- **Linha de versão** é a primeira linha do corpo que começa com `Versão`:
  `Versão 1.3.1 · 26/11/2026 (o que mudou…) · créditos`. A versão tem 2 ou 3
  partes (`0.3`, `1.0`, `0.7.1`).
- **Anexos sem extensão** (`Modelo`, `Relato de uso`, `Regras do verificador`)
  são texto UTF-8 — a regra de "é texto" não pode ser só pela extensão.
- **Subpastas** (`teses/`, `scripts/`, `references/`, `assets/`), **scripts
  Python** e **modelo `.docx`**.
- Commits da Daniella com `daniella@advrodriguez.com.br`.

## Objetivos

- As skills de `plugins/intellexia/skills/` aparecem na Biblioteca como skills
  do escritório, com o mesmo conteúdo, e continuam em dia sozinhas.
- Salvar uma skill sincronizada na Biblioteca publica no Claude da organização
  em minutos.
- Uma skill nova da Biblioteca pode ser publicada no Claude da organização.
- Nada se perde em silêncio: edição simultânea nos dois lados vira aviso, e as
  duas versões ficam no histórico.

## Fora do escopo

- Prompts e agentes (só o tipo `skill` sincroniza).
- Skills pessoais — nunca vão ao repositório.
- Webhook do GitHub (pode entrar depois).
- Editar scripts pela Biblioteca.
- README do repositório e as descrições do `marketplace.json`/`plugin.json`
  (listam as skills por nome): a sincronização não mexe neles.

## Anti-objetivos (seria fracasso mesmo funcionando)

- A sincronização **apagar ou reescrever um arquivo que não controla** (scripts,
  `.docx`, o README, os manifestos fora a versão do plugin).
- A Biblioteca mostrar ou entregar o **texto de uma versão com o script de
  outra** — skill quebrada.
- O `SKILL.md` **mudar de forma** a cada ida e volta. Ida e volta sem edição =
  **zero** commits.
- CPF/CNPJ de cliente chegar ao repositório (regra do README).
- Criar `bin/` na raiz do plugin (o Claude recusa o plugin).
- **Homologação ou desenvolvimento publicar no Claude de todos.**
- A mesma skill aparecer duas vezes no Claude (skill da organização + comando
  `escritorio_skill_*` do conector).

## Abordagens consideradas

1. **API REST do GitHub com token** — escolhida primeiro. Caiu porque o token
   *fine-grained* exige a conta `intellexiaSC` como **membro** da organização e
   a organização aceitando esse tipo de token, e hoje ela é só colaboradora do
   repositório (o menu "Resource owner" só oferece a própria conta). O token
   clássico daria escrita em todo repositório que a conta acessa.
2. **API + webhook** — mesma dependência de token, mais um endpoint público.
3. **Cópia do repositório no servidor, com `git` por SSH (escolhida em
   27/11/2026).** Chave SSH própria em cada servidor, cadastrada na conta
   `intellexiaSC`, que hoje só tem acesso a este repositório (confirmado pelo
   Thiago). Não depende da Daniella e a chave não vence. Custo aceito: o
   alcance da chave é o da conta — se a `intellexiaSC` ganhar acesso a outro
   repositório, a chave também ganha.

## Restrições

- **Chaves já criadas e testadas (27/11/2026)**: `~/.ssh/github_skills_intellexia`
  nesta máquina (dev) e no servidor de produção/homologação (usuário `root`),
  com o apelido `github-skills` no `~/.ssh/config` (`IdentitiesOnly yes`).
  `ssh -T github-skills` responde "Hi intellexiaSC!" nos dois. Remoto:
  `git@github-skills:advrodriguez/skills-intellexia.git`.
- Produção e homologação estão no **mesmo servidor, mesmo usuário**: a chave não
  separa as duas, quem separa é a configuração.
- Limites da Biblioteca: corpo 200 mil caracteres, 20 anexos de até 200 mil, 1
  milhão no total.
- Toda chamada ao `git` com tempo-limite; a requisição da tela nunca espera
  mais que alguns segundos.

## Desenho

### Configuração (`.env`)

```
SKILLS_GIT_REMOTE=git@github-skills:advrodriguez/skills-intellexia.git
SKILLS_GIT_BRANCH=main
SKILLS_GIT_PATH=plugins/intellexia/skills
SKILLS_GIT_LAW_FIRM_ID=1
SKILLS_GIT_ENVIAR=false        # só produção liga; hml/dev apenas trazem
```

Sem `SKILLS_GIT_REMOTE` ou sem escritório: nada sincroniza e a tela não mostra
nada do GitHub. Com `SKILLS_GIT_ENVIAR=false` a instalação **só lê**: traz as
skills, mas salvar na Biblioteca não publica (a tela diz "publicação desligada
neste ambiente").

### Peças

- `app/services/skills_git_client.py` — **todo** acesso ao `git` isolado aqui,
  puro (sem Flask), por `subprocess` com tempo-limite: clonar/atualizar a cópia
  em `instance/skills_github/` (fora do git do projeto), ler arquivos do commit,
  commitar e dar `push` **sem force**. Distingue push recusado porque a branch
  andou, falha de autenticação e rede/GitHub fora.
- `app/services/skills_github_service.py` — regras: pasta ↔ item, trazer,
  enviar, conflito, estado.
- `scripts/sincronizar_skills_github.py` — cron a cada 5 min com `flock`; saída
  em `/var/log/intellexia`. Mesmo `flock` envolve o envio feito pela tela, para
  dois envios nunca usarem a cópia ao mesmo tempo.
- Tabela `prompt_library_github` (`database/add_prompt_library_github_table.py`),
  com `law_firm_id`, uma linha por skill sincronizada:
  - `item_id` (FK, único), `pasta` (única por escritório);
  - `arquivos_json`: `{caminho_relativo: blob_sha}` de **todos** os arquivos da
    pasta no último estado sincronizado;
  - `frontmatter_bruto`: o texto do frontmatter como está no arquivo (aspas,
    ordem), para reescrevê-lo igual quando nem `name` nem `description` mudaram;
  - `commit_sha` do último estado sincronizado;
  - `estado` (`ok`, `pendente`, `conflito`, `erro`), `mensagem`,
    `sincronizado_em` (UTC).
  - O `head` da última rodada fica numa linha de controle por escritório, para
    a rodada sem mudança parar no `git fetch`.

### Pasta ↔ item da Biblioteca

| No repositório | Na Biblioteca |
|---|---|
| nome da pasta (`fap-juris`) | `slug` com `_` (`fap_juris`); comando **travado** enquanto sincronizada |
| `description` | `descricao` ("quando usar"). Mais de 1.000 caracteres: a coluna cresce na migration (as atuais vão a ~900) |
| corpo do `SKILL.md` | `corpo`, **byte a byte**, sem acrescentar título nem seção |
| outros arquivos de texto | anexos, com o **caminho relativo** como nome (`teses/trajeto.md`) — editáveis |
| scripts (`.py`, `.sh`, `.js`…) e arquivos que não são texto (`.docx`…) | **vêm junto, só leitura** (ver abaixo) |

"É texto" = decodifica como UTF-8 e não tem extensão de script; arquivo **sem
extensão** que é texto entra (os anexos do Revisor e do Verificador). Para item
sincronizado o nome do anexo aceita caminho relativo (sem `..`, sem `/`
inicial); o resto da Biblioteca continua com `basename`.

### Scripts e modelos: vêm do GitHub, só leitura (pedido da Daniella, 03/12)

- **Não vão para o banco.** São servidos da cópia do repositório no servidor
  (`instance/skills_github/`), lidos **no `commit_sha` sincronizado da skill**
  (`git show <commit>:<caminho>`), nunca do que estiver no disco naquele
  momento — assim texto e script são sempre da mesma versão. `arquivos_json` já
  lista esses arquivos com o `blob_sha`.
- **Na tela**: a skill lista todos os arquivos; script e `.docx` abrem só para
  ver (script com realce de código, `.docx` para baixar), com o selo "alterado
  só pelo GitHub".
- **"Baixar skill"** de uma skill sincronizada entrega a pasta inteira daquele
  commit (`git archive`), com scripts e modelos — não o `.zip` montado pelo
  `exportar_skill`, que só tem texto.
- **Mudança só em script** (sem tocar no texto) também vira versão nova na
  Biblioteca, para o histórico mostrar quando o código mudou; a versão guarda o
  `commit_sha`, e restaurar uma versão antiga **não** volta o script (código só
  se muda pelo GitHub) — a tela avisa quando o texto restaurado é de um commit
  com outro script.
- **Exceção à regra "só texto" da Biblioteca**, que existe para um colega não
  compartilhar script que roda na máquina dos outros. Aqui o script vem do
  repositório, aprovado pela Daniella, e já chega a todos pelo Claude da
  organização. Upload de skill pela Biblioteca continua só texto.
- O `.docx` de 610 KB não pesa: a cópia inteira do repositório tem ~1,1 MB.

Título na Biblioteca: o primeiro `# ` do corpo, ou o nome da pasta humanizado.
Visibilidade escritório, tipo skill, dono vazio.

### GitHub → Biblioteca (cron)

1. `git fetch`. `head` igual ao guardado → fim.
2. Para cada pasta de `SKILLS_GIT_PATH` com `SKILL.md`, compara os blobs com
   `arquivos_json`:
   - **pasta nova** → cria o item (versão 1) e a linha de sincronização. Se o
     comando já existe no escritório: item que ocupa o nome é **skill do
     escritório** → é **adotado** (o conteúdo do GitHub vira versão nova,
     mantendo histórico, favoritos e usos); é prompt, agente ou item pessoal →
     `estado='erro'` com "o comando `<slug>` já é usado por outro item";
   - **mudou** → versão nova pelo caminho normal (`_gravar_versao`). Autor: o
     usuário do escritório com o e-mail do autor do último commit que tocou a
     pasta; sem correspondência, vazio, e a versão leva "GitHub: <nome>";
   - **pasta sumiu** → arquiva o item (libera o comando).
   - **pasta renomeada** não é reconhecida: arquiva a antiga e cria a nova.
3. Skill que estoura os limites não entra pela metade: `estado='erro'`.
4. Guarda o novo `head`.

O que veio do GitHub não volta para o GitHub: o `arquivos_json` já fica igual ao
repositório.

### Biblioteca → GitHub (ao salvar, só com `SKILLS_GIT_ENVIAR=true`)

Vale para skill do escritório configurado que está **sincronizada**, quando o
envio é feito por admin — edição de admin ou aprovação de pedido (ver "Quem
pode").

1. `editar`/`restaurar` (por admin) ou a aprovação grava no banco como hoje;
   depois do commit do banco, tenta o envio. Falha de rede/GitHub ou trava ocupada → `pendente`, e o
   cron reenvia.
2. **CPF/CNPJ válido no texto ou nos anexos bloqueia o envio**
   (`dados_pessoais`) com a mensagem na tela; o item continua salvo na
   Biblioteca.
3. `git fetch` + cópia limpa no `head` remoto. Se os arquivos da pasta no `head`
   diferem de `arquivos_json` → **conflito** (abaixo). Senão, escreve só os
   arquivos que a Biblioteca controla (`SKILL.md` + anexos de texto); anexo
   removido na Biblioteca é removido do repositório; nada mais da pasta é
   tocado.
4. **Versões:**
   - Linha `Versão X.Y[.Z] · DD/MM/AAAA` do corpo: se a pessoa não mexeu nela,
     a Biblioteca sobe a última parte (`1.3.1` → `1.3.2`, `0.3` → `0.3.1`) e
     troca a data pela de hoje; o resto da linha fica. Se a pessoa já mudou a
     versão no texto, vale a dela. A versão nova também é gravada no item, para
     o próximo `fetch` não ver diferença.
   - `plugin.json`: sobe **sempre** (confirmado pela Daniella) — o PATCH num
     ajuste, o MINOR numa skill nova, como ela faz. É o único arquivo fora da
     pasta da skill que a sincronização toca, e só a chave `version`.
5. Commit no formato dela: `plugin <versão>: <pasta> v<versão> (Biblioteca do
   IntellexIA, <nome>)`, autor = nome e e-mail do usuário do IntellexIA. `push`
   sem force.
6. Push recusado porque a branch andou → repete do passo 3 (até 3 vezes): se a
   mudança alheia foi em outra skill, o envio passa; se foi nesta, é conflito.
   A versão do `plugin.json` é recalculada sobre o `head` novo, nunca mesclada
   como texto.
7. Deu certo → atualiza `arquivos_json`, `commit_sha`, `estado='ok'`.

**Conflito** (a mesma skill mudou nos dois lados entre uma rodada e outra): vale
a do GitHub, que é a que já está no Claude de todos. Ela entra como versão nova;
a edição da Biblioteca fica na versão anterior do histórico, e o item avisa:
"Sua edição não foi publicada: a skill mudou no GitHub ao mesmo tempo. Ela está
na versão N do histórico." Restaurar a versão N publica de novo.

### Publicar uma skill nova da Biblioteca

As skills do escritório que já existem na Biblioteca **não** vão ao repositório
sozinhas. Na skill visível ao escritório, o botão **"Pedir publicação no Claude
do escritório"** (ou "Publicar", direto, para admin) abre o pedido; aprovado, a
sincronização cria a pasta com o comando em hífens (`triagem_fap` →
`triagem-fap`), `SKILL.md` com `name`, `description`, a linha de versão
`Versão 0.1 · <data>` (se o texto não tiver uma) e o corpo.

Desmarcar, tornar pessoal ou arquivar uma skill sincronizada **remove a pasta**
(a skill some do Claude de todos), com confirmação dizendo isso e listando os
arquivos "só no GitHub" que vão junto.

### Quem pode: aprovação dos admins

Decisão do Thiago em 27/11/2026: toda skill que chega ao Claude de todos passa
pela aprovação de um **admin do IntellexIA** (a Daniella é admin). A aprovação
acontece **na Biblioteca, antes do envio** — no GitHub continua chegando um
commit direto na `main`, sem pull request.

- **Pedir publicação**: qualquer usuário, numa skill do escritório, clica em
  "Pedir publicação no Claude do escritório". A skill fica **"Aguardando
  aprovação"**.
- **Editar skill publicada**: admin → envia direto. Outro usuário → a edição
  vira versão nova na Biblioteca, mas **não** é enviada: fica "Alteração
  aguardando aprovação", e o Claude continua com a versão aprovada. A tela
  mostra as duas ("no Claude está a versão N").
- **Aprovar**: o admin vê a diferença entre a versão publicada e a pedida e
  aprova (envia a versão pedida) ou recusa com motivo (a pessoa vê o motivo; a
  versão recusada fica no histórico e a publicada continua). Publicar, enviar e
  remover a pasta só acontecem por ação de admin.
- **Fila**: chip no topo para admin com o número de pedidos, no padrão dos
  contadores do Revisor (`app_context_processor` + `can_view_module`), e filtro
  "Aguardando aprovação" na Biblioteca.
- **O que vem do GitHub não pede aprovação** — quem edita lá é a Daniella. Se
  chegar mudança do GitHub numa skill com pedido pendente, vale a do GitHub (é a
  que está no Claude), o pedido é encerrado como "superado" e quem pediu é
  avisado; a versão pedida fica no histórico.
- Ao ser publicada, a skill deixa de ter dono e passa a ser do escritório
  (`owner_id` vazio) — editar segue a regra acima, não a do dono.

Campos a mais em `prompt_library_github`: `versao_publicada` (número da versão
da Biblioteca que está no GitHub), `pedido_estado` (`nenhum`, `aguardando`,
`recusado`, `superado`), `pedido_por_id`, `pedido_em`, `decidido_por_id`,
`decidido_em`, `motivo_recusa`. Pedido de skill nova cria a linha sem `pasta`
nem `commit_sha` até ser aprovado.

### Conector MCP

Item sincronizado **sai do `prompts/list`** do `BibliotecaPromptsMiddleware` (o
Claude já recebe a skill da organização). Continua achável por
`biblioteca_prompts` e `usar_prompt`.

### Tela

- Card e editor: selo "No Claude do escritório · GitHub", estado (com a
  mensagem), última sincronização, link para a pasta no GitHub, lista dos
  arquivos "só no GitHub".
- "Comando no Claude" desabilitado para item sincronizado.
- Admin: botão "Sincronizar agora" (mesma rodada do cron).

### Testes

`tests/test_skills_github.py` com um repositório git local de verdade como
remoto (`git init --bare` numa pasta temporária, sem rede), semeado com a
estrutura acima: ida e volta sem edição = zero commits; frontmatter com aspas
volta igual; `.py` nunca tocado; anexo sem extensão e em subpasta mantém o
nome; versão da skill e do plugin sobem; branch que andou em outra pasta =
envio passa, na mesma pasta = conflito; CPF válido bloqueia; pasta apagada
arquiva; `SKILLS_GIT_ENVIAR=false` não faz push; item sincronizado fora do
`prompts/list`; script e `.docx` servidos do `commit_sha` da skill (mudar o
script no remoto sem sincronizar não muda o que a tela mostra); "Baixar skill"
traz a pasta inteira; mudança só em script vira versão nova; edição de não-admin não faz push e vira pedido; aprovação envia
a versão pedida; recusa mantém a publicada; mudança do GitHub com pedido
pendente marca o pedido como superado.

### Documentação

- `docs/MANUAL_BIBLIOTECA_IA.md`: seção sobre skills publicadas no Claude do
  escritório.
- `CLAUDE.md`: parágrafo na seção da Biblioteca de IA, linha na tabela de
  serviços, variáveis no bloco de ambiente, a chave SSH e o "só produção envia".
- README do repositório de skills: um commit nosso, feito uma vez na entrega
  (autorizado pela Daniella), dizendo que editar pela Biblioteca também publica
  e que código só muda pelo GitHub. A sincronização em si não mexe no README.

## Deixado para quem constrói

- Lista exata de extensões de script.
- Tempo-limite e número de tentativas do `git`.
- Onde fica a linha de controle do `head`.
