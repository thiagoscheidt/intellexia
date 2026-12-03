# Skills do escritório sincronizadas com o GitHub — Plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** As skills de `advrodriguez/skills-intellexia` aparecem na Biblioteca de IA e ficam em dia sozinhas; texto editado/aprovado na Biblioteca vai direto para a `main` (e daí para o Claude da organização).

**Architecture:** Cópia *bare* do repositório em `instance/skills_github/`, operada por `git` via `subprocess` (plumbing: `ls-tree`, `cat-file`, `hash-object`, `commit-tree`, `push` sem force) num cliente isolado. Um serviço converte pasta ↔ item da Biblioteca, guarda o estado por skill em `prompt_library_github` e decide trazer/enviar/conflito/aprovação. Cron a cada 5 min traz do GitHub e reenvia pendentes; salvar/aprovar na tela envia na hora. Scripts e `.docx` nunca vão ao banco: são lidos da cópia no `commit_sha` da skill.

**Tech Stack:** Python 3.11+, Flask, SQLAlchemy, `git` CLI (SSH com o apelido `github-skills`), PyYAML (já dependência), Jinja2/AdminLTE.

**Spec:** `docs/superpowers/specs/2026-11-27-skills-github-sincronizacao-design.md` — leia antes de qualquer tarefa.

## Global Constraints

- Variáveis (lidas em tempo de chamada, não no import): `SKILLS_GIT_REMOTE`, `SKILLS_GIT_BRANCH` (padrão `main`), `SKILLS_GIT_PATH` (padrão `plugins/intellexia/skills`), `SKILLS_GIT_LAW_FIRM_ID`, `SKILLS_GIT_ENVIAR` (padrão `false`), `SKILLS_GIT_DIR` (padrão `instance/skills_github`). Sem `REMOTE` ou sem `LAW_FIRM_ID` = recurso desligado, nada aparece na tela.
- Remoto de produção: `git@github-skills:advrodriguez/skills-intellexia.git`. Plugin: `plugins/intellexia/.claude-plugin/plugin.json`.
- **Nunca `push --force`.** Nunca tocar arquivo que a Biblioteca não controla (scripts, não-texto, README, manifestos) — exceto a chave `version` do `plugin.json` e a remoção da pasta inteira ao despublicar.
- Ida e volta sem edição = **zero commits**. `SKILL.md` reescrito com o frontmatter bruto original quando `name` e `description` não mudaram.
- `plugin.json` sobe **sempre** que há commit: PATCH em ajuste, MINOR (PATCH→0) em skill nova.
- Linha de versão da skill: primeira linha do corpo casando `^Versão (\d+(?:\.\d+){1,2}) · (\d{2}/\d{2}/\d{4})`; sobe a última parte (`1.3.1`→`1.3.2`, `0.3`→`0.3.1`) e troca a data por hoje (São Paulo), salvo se a pessoa já mudou a versão em relação à publicada.
- Mensagem de commit: `plugin <versão plugin>: <pasta> v<versão skill> (Biblioteca do IntellexIA, <nome>)`; sem linha de versão, `<pasta>` sem o `v…`. Autor e committer = nome e e-mail do usuário do IntellexIA (nenhum e-mail fixo no código); envio sem usuário (pendente órfão) usa `IntellexIA <noreply@intellexia.com.br>`.
- CPF/CNPJ válido (`prompt_library_service.dados_pessoais`) no texto ou anexos **bloqueia** o envio (sem "confirmar mesmo assim").
- Só tipo `skill`, visibilidade `escritorio`, escritório `SKILLS_GIT_LAW_FIRM_ID`. Toda query filtra `law_firm_id`.
- Datas no banco em UTC (`datetime.now(timezone.utc).replace(tzinfo=None)`, como `prompt_library_service._agora`).
- "Editável" = decodifica como UTF-8, sem byte NUL, e extensão fora de `EXTENSOES_SCRIPT = {'.py', '.sh', '.bash', '.zsh', '.js', '.mjs', '.cjs', '.ts', '.ps1', '.bat', '.cmd', '.rb', '.pl', '.php', '.exe', '.dll', '.so', '.bin'}`.
- `description` até 1024 caracteres (limite do Claude): `MAX_DESCRICAO` passa de 1000 para 1024.
- Testes são scripts (`uv run python tests/test_skills_github.py`), no estilo `check(nome, condicao)` de `tests/test_prompt_library.py`, com escritórios descartáveis removidos no fim. **Nunca** usar o remoto real nos testes: remoto é um `git init --bare` em pasta temporária.
- Toda chamada `git` com tempo-limite (padrão 60 s no cron, 15 s na requisição da tela).

## Review Focus

1. **Push feito, banco não atualizado** (processo morre ou estoura tempo depois do `push`): a próxima rodada de trazer vê o commit como "mudança do GitHub" — não pode criar versão duplicada nem conflito; só alinha `arquivos_json`/`commit_sha`. → teste em Task 5.
2. **Remoto inacessível ou chave revogada ao salvar**: o item fica salvo, a tela não trava (tempo-limite) e a skill vai para `pendente`/`erro` com mensagem legível; o cron tenta de novo. → teste em Task 5.
3. **Uma pasta quebrada** (sem frontmatter, YAML inválido, `SKILL.md` ausente): só ela fica em `erro`; as outras sincronizam. → teste em Task 4.
4. **Arquivo binário sem extensão** (ex.: um `.docx` salvo como `Modelo`): é só leitura, nunca vira anexo, nunca é reescrito. → teste em Task 1 e Task 5.
5. **Pasta apagada no GitHub com pedido aguardando ou envio pendente**: o item é arquivado, o pedido vira `superado`, e nenhum envio posterior ressuscita a pasta. → teste em Task 6.

---

### Task 1: Formato da skill (funções puras)

**Files:**
- Create: `app/services/skills_github_formato.py`
- Create: `tests/test_skills_github.py` (esqueleto com `check`, `main()` chamando as seções; seção 1 aqui)

**Interfaces:**
- Produces:
  - `EXTENSOES_SCRIPT: set[str]`
  - `separar_skill_md(texto: str) -> tuple[str, dict, str]` — `(frontmatter_bruto, meta, corpo)`; `frontmatter_bruto` é o texto entre as linhas `---` sem elas; `corpo` é tudo depois da linha `---` de fechamento **e do `\n` dela**, byte a byte. Levanta `ValueError('SKILL.md sem frontmatter')` / `ValueError('frontmatter inválido: …')`.
  - `montar_skill_md(frontmatter_bruto: str, meta_original: dict, nome: str, descricao: str, corpo: str) -> str` — se `nome == meta_original['name']` e `descricao == meta_original['description']`, devolve `'---\n' + frontmatter_bruto + '\n---\n' + corpo`; senão regrava o frontmatter com `yaml.safe_dump` mantendo as demais chaves na ordem original (`allow_unicode=True, sort_keys=False, width=10_000`).
  - `eh_editavel(caminho: str, conteudo: bytes) -> bool`
  - `versao_da_skill(corpo: str) -> str | None`
  - `subir_versao_skill(corpo: str, corpo_publicado: str, hoje: date) -> tuple[str, str | None]` — `(corpo_novo, versao)`.
  - `inserir_versao_inicial(corpo: str, hoje: date) -> str` — sem linha de versão: insere `Versão 0.1 · DD/MM/AAAA` depois do primeiro título `# ` (com linha em branco antes e depois) ou no topo.
  - `subir_versao_plugin(plugin_json: str, skill_nova: bool) -> tuple[str, str]` — troca só a string de `"version"` por regex, preservando o resto do arquivo byte a byte.
  - `titulo_da_skill(corpo: str, pasta: str) -> str` — primeiro `# ` ou a pasta humanizada (`fap-juris` → `Fap juris`).
  - `pasta_para_slug(pasta: str) -> str` (`-`→`_`, via `prompt_library_service.slugify`) e `slug_para_pasta(slug: str) -> str` (`_`→`-`, até 64).

- [ ] **Step 1: Escrever os testes da seção 1** (`test_formato()`):

```python
SKILL = "---\nname: fap-juris\ndescription: 'Busca jurisprudência: FAP'\n---\n\n# FAP Juris\n\nVersão 1.3.1 · 26/11/2026 (x) · créditos\n\nTexto.\n"
bruto, meta, corpo = fmt.separar_skill_md(SKILL)
check('corpo byte a byte', corpo == "\n# FAP Juris\n\nVersão 1.3.1 · 26/11/2026 (x) · créditos\n\nTexto.\n")
check('ida e volta idêntica', fmt.montar_skill_md(bruto, meta, 'fap-juris', meta['description'], corpo) == SKILL)
check('aspas do frontmatter preservadas', "description: 'Busca" in fmt.montar_skill_md(bruto, meta, 'fap-juris', meta['description'], corpo))
novo = fmt.montar_skill_md(bruto, meta, 'fap-juris', 'Outra', corpo)
check('description nova regrava o frontmatter', fmt.separar_skill_md(novo)[1] == {'name': 'fap-juris', 'description': 'Outra'})
check('sem frontmatter é erro', _levanta(ValueError, fmt.separar_skill_md, '# só texto'))
check('yaml inválido é erro', _levanta(ValueError, fmt.separar_skill_md, '---\nname: [\n---\nx'))
check('md é editável', fmt.eh_editavel('teses/trajeto.md', 'á'.encode()))
check('sem extensão em texto é editável', fmt.eh_editavel('Regras do verificador', b'abc'))
check('py não é editável', not fmt.eh_editavel('scripts/grifo.py', b'print(1)'))
check('binário sem extensão não é editável', not fmt.eh_editavel('Modelo', b'PK\x03\x04\x00\x00'))
hoje = date(2026, 12, 3)
c2, v = fmt.subir_versao_skill(corpo, corpo, hoje)
check('sobe a última parte e a data', v == '1.3.2' and 'Versão 1.3.2 · 03/12/2026 (x) · créditos' in c2)
check('0.3 vira 0.3.1', fmt.subir_versao_skill('Versão 0.3 · 24/11/2026', 'Versão 0.3 · 24/11/2026', hoje)[1] == '0.3.1')
mexida = corpo.replace('1.3.1', '2.0')
check('versão mudada à mão fica', fmt.subir_versao_skill(mexida, corpo, hoje) == (mexida, '2.0'))
check('sem linha de versão não mexe', fmt.subir_versao_skill('Texto', 'Texto', hoje) == ('Texto', None))
check('versão inicial depois do título', fmt.inserir_versao_inicial('# T\n\nCorpo', hoje) == '# T\n\nVersão 0.1 · 03/12/2026\n\nCorpo')
pj = '{\n  "name": "intellexia",\n  "description": "x",\n  "version": "1.5.7"\n}\n'
check('plugin patch', fmt.subir_versao_plugin(pj, False) == (pj.replace('1.5.7', '1.5.8'), '1.5.8'))
check('plugin minor em skill nova', fmt.subir_versao_plugin(pj, True)[1] == '1.6.0')
check('pasta ↔ slug', fmt.pasta_para_slug('fap-juris') == 'fap_juris' and fmt.slug_para_pasta('triagem_fap') == 'triagem-fap')
```

- [ ] **Step 2: Rodar e ver falhar** — `uv run python tests/test_skills_github.py` → falha de import (`skills_github_formato` não existe).
- [ ] **Step 3: Implementar `app/services/skills_github_formato.py`** com as assinaturas acima. Módulo puro (sem Flask, sem banco).
- [ ] **Step 4: Rodar** — `uv run python tests/test_skills_github.py` → todos ✅ na seção 1.
- [ ] **Step 5: Commit** — `git add app/services/skills_github_formato.py tests/test_skills_github.py && git commit -m "Skills GitHub: formato do SKILL.md, versões e o que é editável"`

---

### Task 2: Cliente git (cópia bare + plumbing)

**Files:**
- Create: `app/services/skills_git_client.py`
- Create: `tests/skills_github_fixtures.py`
- Modify: `tests/test_skills_github.py` (seção 2)

**Interfaces:**
- Produces:
  - `class ErroGit(Exception)`; `class PushRecusado(ErroGit)` (branch andou); `class SemAcesso(ErroGit)` (auth/remoto inexistente). A mensagem nunca inclui saída crua acima de 500 caracteres.
  - `class RepositorioSkills(remote: str, branch: str, local: Path, timeout: int = 60)`:
    - `atualizar() -> str` — cria `git init --bare` + `remote add origin` se `local` não existe; `git fetch origin +refs/heads/<branch>:refs/remotes/origin/<branch>`; devolve o sha.
    - `head() -> str` — sha de `refs/remotes/origin/<branch>` sem rede.
    - `arquivos(commit: str, prefixo: str) -> dict[str, str]` — `{caminho_relativo_ao_prefixo: blob_sha}` (`ls-tree -r`).
    - `ler(commit: str, caminho: str) -> bytes` (`cat-file blob <commit>:<caminho>`).
    - `ultimo_autor(commit: str, caminho: str) -> tuple[str, str]` (`log -1 --format=%an%x00%ae <commit> -- <caminho>`).
    - `zip_da_pasta(commit: str, prefixo: str, raiz_no_zip: str) -> bytes` (`git archive --format=zip --prefix=<raiz>/ <commit>:<prefixo>`).
    - `enviar(base: str, mudancas: dict[str, bytes | None], mensagem: str, autor: tuple[str, str]) -> str` — caminhos completos no repositório; `None` remove. Usa `GIT_INDEX_FILE` temporário (`read-tree base` → `hash-object -w --stdin` + `update-index --add --cacheinfo <modo>,<sha>,<caminho>` mantendo o modo do arquivo existente ou `100644` / `update-index --force-remove`) → `write-tree` → `commit-tree -p base` com `GIT_AUTHOR_*`/`GIT_COMMITTER_*` = `autor` → `push origin <sha>:refs/heads/<branch>`. Push rejeitado (non-fast-forward / "fetch first") → `PushRecusado`. Sucesso → atualiza `refs/remotes/origin/<branch>` e devolve o sha.
- Produces (fixtures, para as Tasks 4–9): `criar_remoto(tmp: Path) -> Path` (bare semeado com `README.md`, `plugins/intellexia/.claude-plugin/plugin.json` versão `1.5.7`, e em `plugins/intellexia/skills/`: `fap-juris/SKILL.md` com description entre aspas simples e linha `Versão 1.3.1 · …`; `organizacao-da-inicial/{SKILL.md, scripts/grifo.py (modo 100755), teses/trajeto.md}`; `criacao/{SKILL.md, assets/modelo.docx (bytes PK…), Modelo (texto sem extensão), Planilha (binário sem extensão, bytes PK\x03\x04…)}`); `commit_externo(remoto: Path, mudancas: dict[str, bytes | None], mensagem: str, autor=('Daniella', 'daniella@advrodriguez.com.br')) -> str` (clona em tmp, aplica, commita, push — simula a Daniella); `ler_remoto(remoto: Path, caminho: str) -> bytes | None`; `contar_commits(remoto: Path) -> int`.

- [ ] **Step 1: Escrever a seção 2** (`test_git_client(tmp)`): `atualizar()` devolve o mesmo sha de `git -C remoto rev-parse main`; `arquivos(head, 'plugins/intellexia/skills/organizacao-da-inicial')` tem `SKILL.md`, `scripts/grifo.py`, `teses/trajeto.md`; `ler` devolve os bytes semeados; `enviar(head, {'…/fap-juris/SKILL.md': b'novo'}, 'msg', ('Ana', 'ana@x'))` → `contar_commits` +1, `ler_remoto` == `b'novo'`, autor do último commit = Ana; `enviar` sobre o `head` antigo depois de um `commit_externo` → levanta `PushRecusado` e o remoto não muda; `zip_da_pasta` contém `organizacao-da-inicial/scripts/grifo.py`; remoto inexistente → `SemAcesso` em `atualizar()`; um `enviar` que remove (`None`) apaga o arquivo; o modo `100755` de um script existente é mantido quando outro arquivo da pasta muda.
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar** `skills_git_client.py` e `tests/skills_github_fixtures.py`. `subprocess.run([...], capture_output=True, timeout=self.timeout, env=...)`; `TimeoutExpired` → `ErroGit('o GitHub não respondeu em N s')`.
- [ ] **Step 4: Rodar** → seções 1–2 ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: cliente git isolado (cópia bare, envio sem force)"`

---

### Task 3: Modelo e migration

**Files:**
- Modify: `app/models.py` (perto de `PromptLibraryItem`, ~linha 3915)
- Modify: `app/services/prompt_library_service.py:56` (`MAX_DESCRICAO = 1024`)
- Create: `database/add_prompt_library_github_table.py`

**Interfaces:**
- Produces:
  - `PromptLibraryGithub` (`prompt_library_github`): `id`; `law_firm_id` (FK, index); `item_id` (FK `prompt_library_items.id` `ondelete='CASCADE'`, unique); `pasta` (String(64), nullable — vazio enquanto pedido de skill nova); `arquivos_json` (Text); `frontmatter_bruto` (Text); `commit_sha` (String(40)); `versao_publicada` (Integer, nullable); `estado` (String(12), default `'ok'`: `ok|pendente|conflito|erro|desligado`); `mensagem` (String(500)); `sincronizado_em` (DateTime); `pedido_estado` (String(12), default `'nenhum'`: `nenhum|aguardando|recusado|superado`); `pedido_por_id`, `decidido_por_id` (FK users `SET NULL`); `pedido_em`, `decidido_em` (DateTime); `motivo_recusa` (String(1000)). `UniqueConstraint('law_firm_id', 'pasta')`. Relação `item`.
  - `PromptLibraryGithubControle` (`prompt_library_github_controle`): `law_firm_id` (PK, FK), `head` (String(40)), `rodada_em` (DateTime), `mensagem` (String(500)).
  - `PromptLibraryVersion` ganha `github_commit_sha` (String(40), nullable) e `nota` (String(200), nullable).
  - `descricao` de `prompt_library_items` e `prompt_library_versions`: `String(1024)`.
- Migration idempotente no padrão de `database/add_prompt_library_tables.py` (cria tabela só se não existe) + `add_prompt_library_ferramentas_ignoradas_column.py` (coluna só se não existe); `ALTER TABLE … MODIFY descricao VARCHAR(1024)` só no MySQL e só se o tamanho atual for menor (ler `information_schema.COLUMNS`).

- [ ] **Step 1: Adicionar os modelos e `MAX_DESCRICAO = 1024`.**
- [ ] **Step 2: Escrever a migration.**
- [ ] **Step 3: Rodar duas vezes** — `uv run python database/add_prompt_library_github_table.py` → 1ª: "+ criando…"/"+ adicionando…"; 2ª: só "- já existe…" e "Migração concluída".
- [ ] **Step 4: Rodar** `uv run python tests/test_prompt_library.py` → sem regressão.
- [ ] **Step 5: Commit** — `"Skills GitHub: tabelas de sincronização e versão com commit"`

---

### Task 4: Trazer do GitHub para a Biblioteca

**Files:**
- Create: `app/services/skills_github_service.py`
- Modify: `app/services/prompt_library_service.py` (`_limpar_anexos(brutos, manter_caminho: bool = False)` ~190; nova `_arquivar_sem_permissao(item)` extraída de `arquivar` ~424, que passa a chamá-la depois de checar a permissão)
- Modify: `tests/test_skills_github.py` (seção 4; `_setup`/`_cleanup` com escritório descartável CNPJ `00000000002233`, usuários admin/lawyer/lawyer2, e um usuário com e-mail `daniella@advrodriguez.com.br`)

**Interfaces:**
- Consumes: Task 1 (formato), Task 2 (`RepositorioSkills`), Task 3 (modelos).
- Produces:
  - `@dataclass(frozen=True) Config: remote: str, branch: str, pasta: str, law_firm_id: int, enviar: bool, local: Path` e `configuracao() -> Config | None` (lê o ambiente na hora; `local = SKILLS_GIT_DIR/<law_firm_id>`).
  - `ativo_para(law_firm_id: int) -> bool`.
  - `trazer(cfg: Config | None = None) -> dict` — `{'novas': int, 'atualizadas': int, 'arquivadas': int, 'erros': list[str], 'head': str}`. Fim cedo se `head == controle.head` e nenhuma linha em erro.
  - `link(item) -> PromptLibraryGithub | None`; `ids_sincronizados(law_firm_id: int) -> set[int]` (linhas com `pasta` e item não arquivado).
  - Interno `_aplicar_do_github(item, dados: dict, link, commit: str, autor: tuple[str, str], nota: str) -> bool` — grava os campos, sobe `item.versao`, grava `PromptLibraryVersion` com `github_commit_sha=commit`, `nota`, `editado_por_id` = usuário do escritório com aquele e-mail (comparação sem caixa) ou `None`. Devolve se gravou versão.
- Regras (do spec, seção "GitHub → Biblioteca"): pasta nova cria item (tipo skill, visibilidade escritório, `owner_id=None`, área `geral`, `slug=pasta_para_slug(pasta)`, título por `titulo_da_skill`, anexos = arquivos editáveis exceto `SKILL.md`, com caminho relativo); `versao_publicada = item.versao`. Comando ocupado por skill do escritório → adota (liga e aplica como versão nova); ocupado por outro tipo ou item pessoal → não cria item nem linha; acrescenta a `erros` (e a `controle.mensagem`) "o comando `<slug>` já é usado por outro item da Biblioteca", e a pasta é tentada de novo a cada rodada. Mudou (algum blob ≠ `arquivos_json`) → versão nova **só se** o conteúdo editável difere do item **ou** algum blob não editável mudou (evita eco do próprio envio — Review Focus 1); nota `GitHub: <autor>`. Linha com `estado='pendente'` e pasta mudada → aplica o GitHub, `estado='conflito'`, `mensagem` "Sua edição não foi publicada: a skill mudou no GitHub ao mesmo tempo. Ela está na versão N do histórico." Linha com `pedido_estado='aguardando'` e pasta mudada → `pedido_estado='superado'`. Pasta sumiu → `prompt_library_service.arquivar` sem checar permissão (função interna `_arquivar_sem_permissao`) e `pedido_estado='superado'` se aguardando; apaga a linha. Limites da Biblioteca estourados ou `ValueError` do formato → `estado='erro'` só daquela pasta, as outras seguem. Anexos de skill sincronizada aceitam caminho relativo: `_limpar_anexos` ganha parâmetro `manter_caminho: bool = False` (rejeita `..` e `/` inicial).

- [ ] **Step 1: Escrever a seção 4** com `os.environ` apontando para o remoto de teste e `SKILLS_GIT_DIR` em tmp:
  - 1ª `trazer()` → `novas == 3`; item `fap_juris` com `corpo` idêntico ao corpo do `SKILL.md`, `descricao` sem as aspas, `owner_id is None`, `visibilidade == 'escritorio'`; item `organizacao_da_inicial` com anexo `teses/trajeto.md` e **sem** `scripts/grifo.py`; item `criacao` com anexo `Modelo` e sem `assets/modelo.docx` nem `Planilha`.
  - 2ª `trazer()` sem mudança → nenhuma versão nova (contagem de `PromptLibraryVersion` igual).
  - `commit_externo` mudando só `scripts/grifo.py` → `trazer()` → `organizacao_da_inicial.versao == 2`, versão com `nota == 'GitHub: Daniella'`, `editado_por_id` == id do usuário daniella, `github_commit_sha` == sha do commit.
  - `commit_externo` removendo a pasta `criacao` → item arquivado, linha apagada.
  - Prompt pessoal com slug `nova_skill` + `commit_externo` criando `nova-skill/SKILL.md` → nenhum item novo, `'nova_skill' in str(resumo['erros'])`.
  - Skill do escritório já existente com slug `adotada` + pasta `adotada/` no remoto → mesmo `id`, `versao` +1, linha ligada.
  - `commit_externo` com `quebrada/SKILL.md` = `'# sem frontmatter'` → só `quebrada` em erro; uma mudança simultânea em `fap-juris` é aplicada na mesma rodada (Review Focus 3).
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar** `configuracao`, `trazer` e auxiliares.
- [ ] **Step 4: Rodar** → seções 1–4 ✅; `uv run python tests/test_prompt_library.py` ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: trazer as skills do repositório para a Biblioteca"`

---

### Task 5: Enviar da Biblioteca para o GitHub

**Files:**
- Modify: `app/services/skills_github_service.py`
- Modify: `tests/test_skills_github.py` (seção 5)

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces:
  - `trava(cfg: Config, esperar: bool)` — context manager com `fcntl.flock` em `instance/.skills_github.lock` (padrão de `scripts/importar_peticoes_drive.py:44-60`); sem esperar e ocupada → levanta `TravaOcupada`.
  - `enviar(item, user, cfg: Config | None = None, esperar: bool = False) -> str` — devolve o `estado` final (`ok|pendente|conflito|erro|desligado`) e grava `link.estado/mensagem/sincronizado_em`.
  - `enviar_pendentes(cfg: Config | None = None) -> dict` — `{'enviadas': int, 'falhas': int}` para linhas `estado='pendente'` (usuário do envio = `decidido_por_id` ou o último `editado_por_id`; sem usuário, autor `IntellexIA`).
- Passos (spec, "Biblioteca → GitHub"): `cfg.enviar` falso → `'desligado'` sem push; `dados_pessoais(...)` → `'erro'` com "CPF/CNPJ no texto: não enviado ao GitHub"; `TravaOcupada`/`ErroGit` de rede → `'pendente'`; `SemAcesso` → `'erro'` "Sem acesso ao repositório (chave SSH)"; `atualizar()`; pasta no `head` ≠ `arquivos_json` → aplica o GitHub (`_aplicar_do_github`) e `'conflito'`; senão monta `mudancas` só com `SKILL.md` (via `montar_skill_md` com o `frontmatter_bruto`) e anexos editáveis (anexo que sumiu → `None`; arquivo não editável nunca entra); `mudancas` igual ao conteúdo do `head` → `'ok'` sem commit; senão sobe a versão da skill (`subir_versao_skill` contra o corpo da `versao_publicada`), grava o corpo novo no item **e** na última `PromptLibraryVersion` (sem criar versão), sobe o `plugin.json` (PATCH), `enviar(...)`; `PushRecusado` → repete do `atualizar()` até 3 vezes; sucesso → `arquivos_json` = `arquivos(novo_sha, pasta)`, `commit_sha`, `versao_publicada = item.versao`, `'ok'`. Requisição da tela usa `timeout=15`.

- [ ] **Step 1: Escrever a seção 5** (todas com `SKILLS_GIT_ENVIAR=true` exceto onde dito):
  - `trazer()`; `enviar(fap_juris, admin)` sem editar → `'ok'` e `contar_commits` igual (zero commits).
  - `editar` o corpo de `fap_juris` (direto no modelo) + `enviar` → +1 commit; `ler_remoto(SKILL.md)` começa com o frontmatter original (aspas simples) e tem `Versão 1.3.2 · <hoje>`; `item.corpo` também tem `1.3.2`; `plugin.json` com `1.5.8`; mensagem do último commit == `'plugin 1.5.8: fap-juris v1.3.2 (Biblioteca do IntellexIA, admin 0)'`.
  - Editar `organizacao_da_inicial` e enviar → `scripts/grifo.py` byte a byte igual no remoto e com modo `100755`; editar `criacao` e enviar → `assets/modelo.docx` e `Planilha` byte a byte iguais (Review Focus 4).
  - Remover o anexo `teses/trajeto.md` e enviar → `ler_remoto` devolve `None`.
  - `commit_externo` em `fap-juris` + editar `organizacao_da_inicial` + `enviar` → `'ok'` (branch andou em outra pasta).
  - `commit_externo` em `fap-juris` + editar `fap_juris` + `enviar` → `'conflito'`; corpo do item == o do GitHub; versão anterior guarda a edição.
  - Corpo com CPF válido → `'erro'`, nenhum commit.
  - `SKILLS_GIT_ENVIAR=false` → `'desligado'`, nenhum commit.
  - Segurar a trava em outro `with trava(cfg, True)` e `enviar(..., esperar=False)` → `'pendente'`; soltar e `enviar_pendentes()` → `{'enviadas': 1, …}` e commit no remoto.
  - Review Focus 1: depois de um envio ok, voltar `arquivos_json`/`commit_sha` ao estado anterior (simula banco não atualizado) e `trazer()` → nenhuma versão nova, `estado == 'ok'`.
  - Review Focus 2: `SKILLS_GIT_REMOTE` apontando para pasta inexistente → `enviar` devolve `'erro'` em menos de 15 s e o item continua salvo.
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** → seções 1–5 ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: enviar texto da Biblioteca para a main, com conflito e trava"`

---

### Task 6: Aprovação, permissões e ganchos na Biblioteca

**Files:**
- Modify: `app/services/skills_github_service.py`
- Modify: `app/services/prompt_library_service.py` (`pode_editar` ~233, `editar` ~364, `arquivar` ~424, `alterar_visibilidade` ~397, `restaurar` ~473, `_comando` ~118)
- Modify: `tests/test_skills_github.py` (seção 6)

**Interfaces:**
- Consumes: Tasks 4–5.
- Produces:
  - `pedir_publicacao(item, user) -> str` — skill do escritório não sincronizada: admin → publica (`_publicar_nova(item, admin)`: `pasta = slug_para_pasta(item.slug)`, pasta já existe no remoto = `ErroBiblioteca`, `inserir_versao_inicial` se faltar, `owner_id=None`, plugin MINOR) e devolve o estado do envio; outro usuário → cria linha com `pedido_estado='aguardando'`, `pedido_por_id`, `pedido_em` e devolve `'aguardando'`. Item pessoal, prompt/agente ou recurso desligado → `ErroBiblioteca`.
  - `aprovar(item, admin) -> str` — exige admin; pedido de skill nova → `_publicar_nova`; alteração → `enviar(item, admin)`; grava `decidido_por_id/decidido_em`, `pedido_estado='nenhum'`.
  - `recusar(item, admin, motivo: str) -> None` — exige admin e motivo; alteração de skill publicada → restaura o conteúdo da `versao_publicada` como versão nova com `nota='Pedido recusado: <motivo>'[:200]`; `pedido_estado='recusado'`, `motivo_recusa`.
  - `despublicar(item, admin) -> str` — exige admin; `enviar` com todos os caminhos da pasta = `None` (inclusive scripts) + plugin PATCH; apaga a linha.
  - `depois_de_salvar(item, user) -> str | None` — chamado no fim de `editar`: item sincronizado e `user` admin → `enviar`; não-admin → `pedido_estado='aguardando'` (alteração); item não sincronizado → `None`.
  - `pedidos_pendentes(law_firm_id: int) -> int` (um `COUNT`).
  - Em `prompt_library_service`: `pode_editar` devolve `True` para qualquer usuário do escritório quando o item está sincronizado; `editar` chama `depois_de_salvar` depois do `commit` (import tardio para evitar ciclo) e guarda o retorno em `item._estado_github` para a tela; `_comando` ignora troca de comando em item sincronizado (fica o slug atual); `arquivar` e `alterar_visibilidade(…, 'pessoal')` de item sincronizado → só admin, e chamam `despublicar` antes; `restaurar` passa por `editar` (já cobre).
  - Erros de permissão: `PermissionError('Só administradores aprovam, recusam ou despublicam skills do Claude do escritório.')`.

- [ ] **Step 1: Escrever a seção 6:**
  - lawyer edita `fap_juris` sincronizada → nenhum commit; `link.pedido_estado == 'aguardando'`; `pedidos_pendentes == 1`.
  - lawyer chama `aprovar` → `PermissionError`.
  - admin `aprovar` → commit com o texto do lawyer; `pedido_estado == 'nenhum'`; `versao_publicada == item.versao`.
  - lawyer edita de novo; admin `recusar(..., 'não é o padrão')` → item volta ao corpo publicado numa versão nova com nota que começa com `Pedido recusado`; nenhum commit.
  - lawyer cria skill do escritório `triagem` e `pedir_publicacao` → `'aguardando'`, nenhum commit; admin `aprovar` → pasta `triagem/SKILL.md` no remoto com `Versão 0.1 · <hoje>`, `plugin.json` sobe o MINOR, `owner_id is None`.
  - admin cria e `pedir_publicacao` → publica direto.
  - Tentar trocar o comando de item sincronizado no `editar` → slug inalterado.
  - lawyer `arquivar` item sincronizado → `PermissionError`; admin `arquivar` → pasta removida do remoto (inclusive `scripts/grifo.py` quando for `organizacao_da_inicial`).
  - Review Focus 5: lawyer edita `fap_juris` (aguardando) + `commit_externo` apagando `fap-juris/` + `trazer()` → item arquivado, nenhuma linha restante; `enviar_pendentes()` não recria a pasta (`ler_remoto` = `None`).
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** → seções 1–6 ✅; `uv run python tests/test_prompt_library.py` ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: pedido e aprovação de publicação pelos admins"`

---

### Task 7: Arquivos só leitura e "Baixar skill" completo

**Files:**
- Modify: `app/services/skills_github_service.py`
- Modify: `app/blueprints/prompt_library.py` (`baixar_skill` ~229, rota nova, `restaurar` ~304)
- Modify: `tests/test_skills_github.py` (seção 7)

**Interfaces:**
- Produces:
  - `arquivos_da_skill(item) -> list[dict]` — `[{'caminho', 'editavel': bool, 'tamanho': int}]`, ordenado por caminho, do `arquivos_json` + `commit_sha` (sem rede).
  - `ler_arquivo(item, caminho: str) -> bytes` — só caminhos de `arquivos_json`; senão `ErroBiblioteca`. Lê `commit_sha:<pasta>/<caminho>`.
  - `zip_da_skill(item) -> tuple[str, bytes]` — `(f'{pasta}.zip', repositorio.zip_da_pasta(commit_sha, …, pasta))`.
  - `script_diferente(item, versao: int) -> bool` — a versão restaurada tem `github_commit_sha` cujos blobs não editáveis diferem dos atuais.
  - Rota `GET /prompts/<int:item_id>/arquivo?caminho=<rel>` (login; item visível ao usuário): texto → `text/plain; charset=utf-8` inline; resto → download com `Content-Disposition: attachment`. 404 para caminho fora da lista.
  - `baixar_skill`: item sincronizado → `zip_da_skill`; senão o `exportar_skill` de hoje.
  - `restaurar`: se `script_diferente`, `flash` em `warning`: "O texto restaurado é de quando o script era outro; o script continua o atual (código só muda pelo GitHub)."

- [ ] **Step 1: Escrever a seção 7:** `arquivos_da_skill(organizacao)` tem `scripts/grifo.py` com `editavel False`; `commit_externo` mudando `grifo.py` **sem** `trazer()` → `ler_arquivo(..., 'scripts/grifo.py')` ainda devolve o conteúdo antigo; depois de `trazer()`, o novo; `ler_arquivo(..., '../README.md')` → `ErroBiblioteca`; `zip_da_skill` tem `organizacao-da-inicial/scripts/grifo.py` e `organizacao-da-inicial/SKILL.md`; via `app.test_client()` logado como lawyer: `GET /prompts/<id>/arquivo?caminho=scripts/grifo.py` → 200 e corpo igual; `caminho=nao_existe` → 404; `GET /prompts/<id>/skill.zip` → zip com o script.
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** → seções 1–7 ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: scripts e modelos só leitura e baixar a pasta inteira"`

---

### Task 8: Tela da Biblioteca, fila de aprovação e chip na header

**Files:**
- Modify: `app/blueprints/prompt_library.py` (rotas novas + `app_context_processor` + dados do editor/index)
- Modify: `app/services/prompt_library_service.py` (`serializar` ~505 ganha a chave `github`)
- Modify: `templates/prompt_library/index.html`, `templates/prompt_library/editor.html`
- Create: `templates/prompt_library/_github.html` (macros: selo do card, bloco do editor, modal de aprovação)
- Modify: `templates/partials/header.html` (chip, depois do chip do Revisor ~linha 57)
- Modify: `tests/test_skills_github.py` (seção 8)

**Interfaces:**
- Consumes: Tasks 5–7.
- Produces:
  - `resumo_para_tela(item, user) -> dict | None` (em `skills_github_service`): `{'sincronizada', 'estado', 'mensagem', 'sincronizado_em', 'pedido_estado', 'motivo_recusa', 'versao_publicada', 'url_github', 'arquivos', 'pode_aprovar', 'publicacao_ligada'}`; `url_github = 'https://github.com/advrodriguez/skills-intellexia/tree/<branch>/<pasta>'` derivado do remoto (`git@<host>:<dono>/<repo>.git`).
  - `diferenca_do_pedido(item) -> str` — `difflib.unified_diff` entre `SKILL.md`+anexos da `versao_publicada` e o atual, para o modal.
  - Rotas (POST, CSRF como as demais da tela): `/prompts/<id>/publicar` → `pedir_publicacao`; `/prompts/<id>/aprovar`; `/prompts/<id>/recusar` (form `motivo`); `/prompts/<id>/despublicar`; `/prompts/github/sincronizar` (admin; `trazer` + `enviar_pendentes` com `esperar=False`; trava ocupada → flash "sincronização em andamento"). `PermissionError` → flash danger; `ErroBiblioteca` → flash danger.
  - `@prompt_library_bp.app_context_processor inject_skills_github_pedidos()` → `{'skills_github_pedidos': int | None}` — só admin e só com recurso ativo para o escritório da sessão; erro → `None` (padrão de `fap_review.inject_fap_review_pending_counts`).
  - Filtro `?aba=escritorio&filtro=aguardando` no `index`.
  - Mensagens de estado na tela (exatas): `ok` "No Claude do escritório"; `pendente` "Enviando ao GitHub…"; `conflito`/`erro` → `link.mensagem`; `desligado` "Publicação desligada neste ambiente"; pedido `aguardando` "Aguardando aprovação de um administrador"; `recusado` "Pedido recusado: <motivo>".
- UI: selo "No Claude do escritório · GitHub" no card; no editor de item sincronizado, campo "Comando no Claude" `disabled` com dica "É o nome da skill no Claude; não muda enquanto estiver publicada", lista de arquivos (editáveis como anexos; os outros com ícone de cadeado, link para a rota de arquivo, selo "alterado só pelo GitHub"), link para o GitHub, estado; botão "Pedir publicação no Claude do escritório" (não-admin) / "Publicar no Claude do escritório" (admin) em skill do escritório não sincronizada; para admin com pedido: botões Aprovar/Recusar e modal com a diferença em `<pre>`; "Despublicar" com confirmação que lista os arquivos que somem. Chip `bi-box-seam` "Skills" com badge `text-bg-warning` = pedidos, link para o filtro, só se `skills_github_pedidos`. Botão "Sincronizar agora" no topo da aba Escritório, só admin e recurso ativo. Estáticos novos via `static_versionado`.

- [ ] **Step 1: Escrever a seção 8** com `app.test_client()`: lawyer `POST /prompts/<id>/aprovar` → redireciona com flash de permissão e nada muda; admin aprova → `pedido_estado == 'nenhum'`; `GET /prompts/` como admin com 1 pedido → HTML contém o chip com `>1<` no badge; como lawyer → sem o chip; `GET /prompts/<id>/editar` de item sincronizado → input do comando com `disabled` e `scripts/grifo.py` listado; com recurso desligado (`SKILLS_GIT_REMOTE` vazio) → nenhum selo/botão do GitHub no HTML.
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar.**
- [ ] **Step 4: Rodar** → seções 1–8 ✅; `uv run python tests/test_prompt_library.py` ✅. Subir o app (`uv run python main.py`) e olhar `/prompts` e o editor no tema claro e escuro.
- [ ] **Step 5: Commit** — `"Skills GitHub: selo, fila de aprovação e chip na Biblioteca"`

---

### Task 9: Conector MCP sem duplicar a skill

**Files:**
- Modify: `mcp_server/prompt_library.py:49-68` (`_prompts_do_usuario`) e o `on_get_prompt` correspondente
- Modify: `tests/test_skills_github.py` (seção 9)

**Interfaces:**
- Consumes: `skills_github_service.ids_sincronizados(law_firm_id)`.
- Comportamento: itens sincronizados fora do `prompts/list` e `prompts/get` desses nomes devolve "não encontrado" como qualquer nome inexistente; `biblioteca_prompts` e `usar_prompt` continuam achando.

- [ ] **Step 1: Escrever a seção 9:** `_prompts_do_usuario(app, {'user_id': lawyer.id, 'law_firm_id': firm.id})` não contém `escritorio_skill_fap_juris`, contém um prompt do escritório não sincronizado; `svc.item_por_comando(lawyer, 'escritorio_skill_fap_juris')` ainda acha.
- [ ] **Step 2: Rodar e ver falhar.**
- [ ] **Step 3: Implementar** (um `set` por chamada, não por item).
- [ ] **Step 4: Rodar** → seções 1–9 ✅; `uv run python tests/test_prompt_library.py` ✅; `uv run python tests/test_mcp_catalogo.py` ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: skill sincronizada não vira comando duplicado no conector"`

---

### Task 10: Cron, documentação e conferência com o repositório real (só leitura)

**Files:**
- Create: `scripts/sincronizar_skills_github.py`
- Modify: `.env.example` (bloco das 6 variáveis, `SKILLS_GIT_ENVIAR=false` comentado "só produção")
- Modify: `CLAUDE.md` (parágrafo na seção "Biblioteca de IA"; linha `skills_github_service`/`skills_git_client` na tabela de serviços; variáveis no bloco de ambiente; chave SSH `github-skills` e "só produção envia")
- Modify: `docs/MANUAL_BIBLIOTECA_IA.md` (seção "Skills no Claude do escritório": selo, pedir publicação, aprovação, scripts só leitura, conflito)

**Interfaces:**
- Script: `uv run python scripts/sincronizar_skills_github.py [--so-trazer]` — trava com `esperar=False` (ocupada → sai 0 com aviso), `trazer()` e, salvo `--so-trazer`, `enviar_pendentes()`; imprime o resumo; códigos de saída 0 ok, 1 configuração ausente, 3 rodada com erros. Saída para `/var/log/intellexia` fica a cargo do crontab.

- [ ] **Step 1: Escrever o script e a documentação.**
- [ ] **Step 2: Conferir sem configuração** — `SKILLS_GIT_REMOTE= uv run python scripts/sincronizar_skills_github.py; echo $?` → mensagem de configuração ausente e `1`.
- [ ] **Step 3: Conferir com o repositório real, só lendo, no desenvolvimento** — `SKILLS_GIT_REMOTE=git@github-skills:advrodriguez/skills-intellexia.git SKILLS_GIT_LAW_FIRM_ID=<escritório do dev> SKILLS_GIT_ENVIAR=false uv run python scripts/sincronizar_skills_github.py --so-trazer` → `novas == 7` (criacao-inicial-fap, fap-juris, maestro-intellexia, organizacao-da-inicial, relato-de-correcao, revisor-de-peticoes-iniciais, verificador-de-inconsistencias), sem erros; rodar de novo → `novas == 0` e nenhuma versão nova. Abrir `/prompts` e conferir a Organização da Inicial com `grifo_foxit.py` só leitura e a Criação com o `.docx` para baixar.
- [ ] **Step 4: Rodar a bateria** — `uv run python tests/test_skills_github.py` e `uv run python tests/test_prompt_library.py` → ✅.
- [ ] **Step 5: Commit** — `"Skills GitHub: cron de sincronização e documentação"`

---

### Task 11: Entrada em homologação e produção (cada passo com o ok do Thiago)

Não é código; é o roteiro de ligar, na ordem. Deploy pela skill `atualizar-intellexia`.

- [ ] Homologação (`/sites/intellexia_hml`): migration; `.env` com as variáveis e `SKILLS_GIT_ENVIAR=false`; `SKILLS_GIT_DIR` próprio (`/sites/intellexia_hml/instance/skills_github`); rodar o script uma vez à mão e conferir as 7 skills na Biblioteca.
- [ ] Produção (`/sites/intellexia`): migration; `.env` com `SKILLS_GIT_ENVIAR=true`; rodar o script uma vez à mão com `--so-trazer`.
- [ ] Crontab de produção: `*/5 * * * * cd /sites/intellexia && flock -n /tmp/skills_github.lock .venv/bin/python scripts/sincronizar_skills_github.py >> /var/log/intellexia/skills_github.log 2>&1` (homologação com `--so-trazer`, se for mantida sincronizando).
- [ ] Teste de ponta a ponta em produção com uma edição pequena aprovada pela Daniella (ex.: corrigir uma vírgula numa skill), conferindo o commit no GitHub e a skill atualizada no Claude da organização.
- [ ] Commit no README do repositório de skills (à mão, pela chave `github-skills`): "Editar pela Biblioteca de IA do IntellexIA também publica; código (scripts, modelos) só muda pelo GitHub."
- [ ] Comentário curto no card do Trello avisando a Daniella que a fila de aprovação está no ar.
