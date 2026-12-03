"""Skills do escritório sincronizadas com o GitHub: regras (pasta ↔ item, trazer).

O acesso ao ``git`` fica todo em ``skills_git_client``; o formato do
``SKILL.md`` em ``skills_github_formato``. Aqui ficam as regras de negócio:
qual item da Biblioteca corresponde a qual pasta, o que vira versão nova e o
que fica em erro. Design em
``docs/superpowers/specs/2026-11-27-skills-github-sincronizacao-design.md``.

Configuração só pelo ambiente, lida na hora da chamada (sem ``SKILLS_GIT_REMOTE``
ou sem ``SKILLS_GIT_LAW_FIRM_ID`` o recurso fica desligado).
"""

import fcntl
import json
import logging
import os
import posixpath
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func

from app.models import (
    db, PromptLibraryGithub, PromptLibraryGithubControle, PromptLibraryItem, PromptLibraryVersion, User,
)
from app.services import prompt_library_service as svc
from app.services import skills_github_formato as fmt
from app.services.skills_git_client import ErroGit, PushRecusado, RepositorioSkills, SemAcesso
from app.utils.timezone import now_sp

logger = logging.getLogger(__name__)

_RAIZ_PROJETO = Path(__file__).resolve().parent.parent.parent

# Mensagem de erro gravada pelo trazer (pasta do GitHub que não deu para ler):
# só essa o próprio trazer limpa quando a pasta volta ao estado sincronizado.
ERRO_DO_GITHUB = 'Pasta do GitHub com problema: '

MENSAGEM_CONFLITO = ('Sua edição não foi publicada: a skill mudou no GitHub ao mesmo tempo. '
                     'Ela está na versão {versao} do histórico.')
MENSAGEM_DADOS_PESSOAIS = 'CPF/CNPJ no texto: não enviado ao GitHub'
MENSAGEM_SEM_ACESSO = 'Sem acesso ao repositório (chave SSH)'
MENSAGEM_DESLIGADO = 'Publicação desligada neste ambiente.'
MENSAGEM_PENDENTE = 'Envio pendente ({motivo}); o envio é tentado de novo automaticamente.'
MENSAGEM_PASTA_APAGADA = 'A pasta foi apagada no GitHub: a skill não é publicada de novo.'

AUTOR_SEM_USUARIO = ('IntellexIA', 'noreply@intellexia.com.br')
TENTATIVAS_PUSH = 3


@dataclass(frozen=True)
class Config:
    remote: str
    branch: str
    pasta: str
    law_firm_id: int
    enviar: bool
    local: Path


def configuracao() -> Config | None:
    remote = (os.environ.get('SKILLS_GIT_REMOTE') or '').strip()
    try:
        law_firm_id = int((os.environ.get('SKILLS_GIT_LAW_FIRM_ID') or '').strip())
    except ValueError:
        return None
    if not remote or law_firm_id <= 0:
        return None
    base = Path((os.environ.get('SKILLS_GIT_DIR') or '').strip() or 'instance/skills_github')
    if not base.is_absolute():
        base = _RAIZ_PROJETO / base
    return Config(
        remote=remote,
        branch=(os.environ.get('SKILLS_GIT_BRANCH') or '').strip() or 'main',
        pasta=((os.environ.get('SKILLS_GIT_PATH') or '').strip() or 'plugins/intellexia/skills').strip('/'),
        law_firm_id=law_firm_id,
        enviar=(os.environ.get('SKILLS_GIT_ENVIAR') or '').strip().lower() in ('1', 'true', 'sim', 'yes', 'on'),
        local=base / str(law_firm_id),
    )


def ativo_para(law_firm_id: int) -> bool:
    cfg = configuracao()
    return cfg is not None and cfg.law_firm_id == law_firm_id


def _agora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _repositorio(cfg: Config, timeout: int = 60) -> RepositorioSkills:
    return RepositorioSkills(cfg.remote, cfg.branch, cfg.local, timeout=timeout)


# ── consultas ────────────────────────────────────────────────────────────────

def link(item) -> PromptLibraryGithub | None:
    return PromptLibraryGithub.query.filter_by(law_firm_id=item.law_firm_id, item_id=item.id).first()


def ids_sincronizados(law_firm_id: int) -> set[int]:
    """Itens ligados a uma pasta do GitHub (fora os pedidos de skill nova e os arquivados)."""
    linhas = (db.session.query(PromptLibraryGithub.item_id)
              .join(PromptLibraryItem, PromptLibraryItem.id == PromptLibraryGithub.item_id)
              .filter(PromptLibraryGithub.law_firm_id == law_firm_id,
                      PromptLibraryItem.law_firm_id == law_firm_id,
                      PromptLibraryGithub.pasta.isnot(None),
                      PromptLibraryItem.arquivado_em.is_(None)))
    return {i for (i,) in linhas}


def _usuario_por_email(law_firm_id: int, email: str | None) -> int | None:
    email = (email or '').strip().lower()
    if not email:
        return None
    u = (User.query.filter(User.law_firm_id == law_firm_id, func.lower(User.email) == email)
         .with_entities(User.id).first())
    return u[0] if u else None


def _mapa(texto: str | None) -> dict:
    try:
        valor = json.loads(texto or '{}')
    except (TypeError, ValueError):
        return {}
    return valor if isinstance(valor, dict) else {}


def _pastas(arquivos: dict) -> dict[str, dict]:
    """``{'fap-juris/SKILL.md': sha}`` → ``{'fap-juris': {'SKILL.md': sha}}`` (arquivo solto na raiz fica fora)."""
    por_pasta: dict[str, dict] = {}
    for caminho, sha in arquivos.items():
        pasta, barra, resto = caminho.partition('/')
        if barra and resto:
            por_pasta.setdefault(pasta, {})[resto] = sha
    return por_pasta


def _ordenados(lista: list[dict]) -> list[tuple]:
    return sorted((a['nome'], a['conteudo']) for a in lista)


# ── leitura de uma pasta ─────────────────────────────────────────────────────

def _ler_pasta(repo: RepositorioSkills, cfg: Config, commit: str, pasta: str, arquivos: dict) -> dict:
    """Conteúdo da pasta no formato da Biblioteca, já validado pelos limites dela.

    Levanta ``ValueError`` (inclusive ``ErroBiblioteca``) se a pasta não entra:
    sem ``SKILL.md``, frontmatter inválido, limites estourados.
    """
    if 'SKILL.md' not in arquivos:
        raise ValueError('pasta sem SKILL.md')
    base = f'{cfg.pasta}/{pasta}'
    texto = repo.ler(commit, f'{base}/SKILL.md').decode('utf-8')
    bruto, meta, corpo = fmt.separar_skill_md(texto)
    lista_anexos, somente_leitura = [], []
    for caminho in sorted(arquivos):
        if caminho == 'SKILL.md':
            continue
        conteudo = repo.ler(commit, f'{base}/{caminho}')
        if fmt.eh_editavel(caminho, conteudo):
            lista_anexos.append({'nome': caminho, 'conteudo': conteudo.decode('utf-8')})
        else:
            somente_leitura.append(caminho)
    descricao = meta.get('description')
    v = svc._validar({
        'titulo': fmt.titulo_da_skill(corpo, pasta)[:svc.MAX_TITULO], 'corpo': corpo,
        'descricao': '' if descricao is None else str(descricao),
        'tipo': 'skill', 'area': 'geral', 'visibilidade': 'escritorio', 'anexos': lista_anexos,
    }, manter_caminho=True)
    return {
        'titulo': v['titulo'], 'descricao': v['descricao'], 'corpo': v['corpo'], 'anexos': v['anexos'],
        'usa_intellexia': v['usa_intellexia'], 'frontmatter_bruto': bruto, 'meta': meta,
        'arquivos': dict(arquivos), 'somente_leitura': somente_leitura,
    }


# ── aplicar o GitHub no item ─────────────────────────────────────────────────

def _aplicar_do_github(item, dados: dict, link, commit: str, autor: tuple[str, str], nota: str) -> bool:
    """Põe no item o que está na pasta do GitHub e alinha a linha de sincronização.

    Versão nova só quando o texto (descrição, corpo, anexos) difere do item ou
    quando mudou um arquivo só leitura (script, modelo): o commit do nosso
    próprio envio, visto de volta, não vira versão. Devolve se gravou versão.
    """
    antigos = _mapa(link.arquivos_json)
    novos = dados['arquivos']
    anexos_item = svc.anexos(item)
    editaveis = ({'SKILL.md'} | {a['nome'] for a in dados['anexos']} | {a['nome'] for a in anexos_item})
    mudou_so_leitura = any(antigos.get(c) != novos.get(c) for c in (set(antigos) | set(novos)) - editaveis)
    mudou_texto = ((dados['descricao'] or None) != (item.descricao or None) or dados['corpo'] != item.corpo
                   or _ordenados(dados['anexos']) != _ordenados(anexos_item))
    gravar = mudou_texto or mudou_so_leitura
    agora = _agora()
    if gravar:
        item.titulo, item.descricao, item.corpo = dados['titulo'], dados['descricao'], dados['corpo']
        item.anexos_json = svc._anexos_json(dados['anexos'])
        item.usa_intellexia = bool(item.usa_intellexia) or bool(dados['usa_intellexia'])
        item.versao = (item.versao or 1) + 1
        item.updated_at = agora
        svc._gravar_versao(item, _usuario_por_email(item.law_firm_id, autor[1]),
                           github_commit_sha=commit, nota=nota)
    link.arquivos_json = json.dumps(novos, sort_keys=True)
    link.frontmatter_bruto = dados['frontmatter_bruto']
    link.commit_sha = commit
    link.versao_publicada = item.versao
    link.sincronizado_em = agora
    return gravar


def _versao_do_envio_proprio(item, link, dados: dict) -> int | None:
    """Versão local ainda não publicada cujo texto é exatamente o da pasta no GitHub.

    É o nosso próprio ``push`` cujo registro no banco se perdeu (processo morto
    ou tempo estourado depois do ``push``): não é mudança do GitHub, não vira
    versão nem conflito. Arquivo só leitura que mudou desqualifica — aí alguém
    mexeu no GitHub.
    """
    antigos = _mapa(link.arquivos_json)
    novos = dados['arquivos']
    candidatas = (PromptLibraryVersion.query
                  .filter(PromptLibraryVersion.law_firm_id == item.law_firm_id,
                          PromptLibraryVersion.item_id == item.id,
                          PromptLibraryVersion.versao > (link.versao_publicada or 0))
                  .order_by(PromptLibraryVersion.versao.desc()))
    texto_github = ((dados['descricao'] or None), dados['corpo'], _ordenados(dados['anexos']))
    for v in candidatas:
        anexos_v = svc.anexos(v)
        if ((v.descricao or None), v.corpo, _ordenados(anexos_v)) != texto_github:
            continue
        editaveis = {'SKILL.md'} | {a['nome'] for a in dados['anexos']} | {a['nome'] for a in anexos_v}
        if any(antigos.get(c) != novos.get(c) for c in (set(antigos) | set(novos)) - editaveis):
            return None
        return v.versao
    return None


def _realinhar_envio_proprio(item, link, dados: dict, commit: str) -> bool:
    """Se a pasta no GitHub é um envio nosso não registrado, só alinha a linha."""
    publicada = _versao_do_envio_proprio(item, link, dados)
    if publicada is None:
        return False
    link.arquivos_json = json.dumps(dados['arquivos'], sort_keys=True)
    link.frontmatter_bruto = dados['frontmatter_bruto']
    link.commit_sha = commit
    link.versao_publicada = publicada
    link.sincronizado_em = _agora()
    if (item.versao or 0) <= publicada:
        link.estado, link.mensagem = 'ok', None
    # Com edição posterior ainda não enviada, o estado fica como estava.
    return True


def _criar_item(cfg: Config, dados: dict, pasta: str, slug: str, commit: str, autor: tuple[str, str]):
    agora = _agora()
    item = PromptLibraryItem(
        law_firm_id=cfg.law_firm_id, owner_id=None, tipo='skill', titulo=dados['titulo'], slug=slug,
        descricao=dados['descricao'], corpo=dados['corpo'], anexos_json=svc._anexos_json(dados['anexos']),
        area='geral', usa_intellexia=dados['usa_intellexia'], ferramentas_ignoradas=None,
        visibilidade='escritorio', versao=1, usos=0, created_at=agora, updated_at=agora)
    db.session.add(item)
    db.session.flush()
    svc._gravar_versao(item, _usuario_por_email(cfg.law_firm_id, autor[1]),
                       github_commit_sha=commit, nota=f'GitHub: {autor[0]}')
    db.session.add(PromptLibraryGithub(
        law_firm_id=cfg.law_firm_id, item_id=item.id, pasta=pasta,
        arquivos_json=json.dumps(dados['arquivos'], sort_keys=True), frontmatter_bruto=dados['frontmatter_bruto'],
        commit_sha=commit, versao_publicada=item.versao, estado='ok', mensagem=None, sincronizado_em=agora,
        pedido_estado='nenhum'))
    return item


def _pasta_nova(repo, cfg: Config, commit: str, pasta: str, arquivos: dict) -> str | None:
    if 'SKILL.md' not in arquivos:
        return None  # pasta sem skill (ainda): nada a trazer
    slug = fmt.pasta_para_slug(pasta)
    dados = _ler_pasta(repo, cfg, commit, pasta, arquivos)
    autor = repo.ultimo_autor(commit, f'{cfg.pasta}/{pasta}')
    nota = f'GitHub: {autor[0]}'
    existente = PromptLibraryItem.query.filter_by(law_firm_id=cfg.law_firm_id, slug=slug).first()
    if existente is None:
        _criar_item(cfg, dados, pasta, slug, commit, autor)
        return 'novas'
    ligacao = PromptLibraryGithub.query.filter_by(law_firm_id=cfg.law_firm_id, item_id=existente.id).first()
    if existente.tipo != 'skill' or existente.visibilidade != 'escritorio' or (ligacao and ligacao.pasta):
        raise svc.ErroBiblioteca(f'o comando `{slug}` já é usado por outro item da Biblioteca')
    # Skill do escritório com o mesmo comando: é adotada (histórico, favoritos e usos ficam).
    if ligacao is None:
        ligacao = PromptLibraryGithub(law_firm_id=cfg.law_firm_id, item_id=existente.id, pedido_estado='nenhum')
        db.session.add(ligacao)
    ligacao.pasta = pasta
    existente.owner_id = None
    _aplicar_do_github(existente, dados, ligacao, commit, autor, nota)
    if ligacao.pedido_estado == 'aguardando':
        ligacao.pedido_estado = 'superado'
    ligacao.estado, ligacao.mensagem = 'ok', None
    return 'novas'


def _sem_erro_do_github(mensagem: str | None) -> str | None:
    """A mensagem da linha sem o erro de leitura do GitHub acrescentado pelo trazer."""
    base = (mensagem or '').split(ERRO_DO_GITHUB, 1)[0].rstrip(' —')
    return base or None


def _pasta_ligada(repo, cfg: Config, commit: str, pasta: str, arquivos: dict, ligacao) -> str | None:
    if arquivos == _mapa(ligacao.arquivos_json):
        # Voltou ao estado sincronizado depois de um erro de leitura: resolvido.
        if ERRO_DO_GITHUB in (ligacao.mensagem or ''):
            ligacao.mensagem = _sem_erro_do_github(ligacao.mensagem)
            if ligacao.estado == 'erro' and not ligacao.mensagem:
                ligacao.estado = 'ok'
        return None
    dados = _ler_pasta(repo, cfg, commit, pasta, arquivos)
    autor = repo.ultimo_autor(commit, f'{cfg.pasta}/{pasta}')
    item = db.session.get(PromptLibraryItem, ligacao.item_id)
    if _realinhar_envio_proprio(item, ligacao, dados, commit):
        return None
    versao_antes = item.versao
    estado_antes = ligacao.estado
    # Edição salva na Biblioteca e ainda não publicada (envio pendente, bloqueado,
    # desligado neste ambiente ou pedido aguardando aprovação).
    tinha_local = (item.versao or 0) > (ligacao.versao_publicada or 0)
    gravou = _aplicar_do_github(item, dados, ligacao, commit, autor, f'GitHub: {autor[0]}')
    if gravou and ligacao.pedido_estado == 'aguardando':
        ligacao.pedido_estado = 'superado'
    if gravou and (estado_antes == 'pendente' or tinha_local):
        # Vale a do GitHub (já está no Claude de todos); a edição fica no histórico.
        ligacao.estado = 'conflito'
        ligacao.mensagem = MENSAGEM_CONFLITO.format(versao=versao_antes)
    elif estado_antes == 'conflito':
        ligacao.mensagem = _sem_erro_do_github(ligacao.mensagem)
    else:
        ligacao.estado, ligacao.mensagem = 'ok', None
    return 'atualizadas' if gravou else None


def _pasta_sumiu(ligacao) -> None:
    item = db.session.get(PromptLibraryItem, ligacao.item_id)
    if item is not None and item.arquivado_em is None:
        svc._arquivar_sem_permissao(item)
    # Apagar a linha encerra também um pedido aguardando (fica "superado" de fato):
    # não há mais pasta onde publicar.
    db.session.delete(ligacao)


def _marcar_erro(law_firm_id: int, pasta: str, motivo: str) -> None:
    ligacao = PromptLibraryGithub.query.filter_by(law_firm_id=law_firm_id, pasta=pasta).first()
    if ligacao is None:
        return
    # Só a linha em dia vira 'erro'. Envio pendente, conflito, desligado ou erro
    # de envio mantêm o estado (o cron ainda precisa vê-lo) e a mensagem anterior,
    # com o erro do GitHub acrescentado.
    if ligacao.estado == 'ok':
        ligacao.estado = 'erro'
    erro = ERRO_DO_GITHUB + motivo
    base = _sem_erro_do_github(ligacao.mensagem)
    if base:
        base = base[:max(0, 500 - len(erro) - 3)]
    ligacao.mensagem = (f'{base} — {erro}' if base else erro)[:500]
    db.session.commit()


# ── rodada ───────────────────────────────────────────────────────────────────

def trazer(cfg: Config | None = None, timeout: int = 60) -> dict:
    """Uma rodada GitHub → Biblioteca (cron e "Sincronizar agora").

    Termina cedo quando o ``head`` é o da rodada anterior, sem pasta recusada
    pendente (``controle.mensagem``) e sem linha em erro. Cada pasta é gravada
    à parte: a que falha fica em erro e as outras seguem. Erro do ``git`` ao
    buscar o remoto sobe para quem chamou.
    """
    cfg = cfg or configuracao()
    resumo = {'novas': 0, 'atualizadas': 0, 'arquivadas': 0, 'erros': [], 'head': ''}
    if cfg is None:
        resumo['erros'].append('Sincronização com o GitHub desligada neste ambiente.')
        return resumo
    repo = _repositorio(cfg, timeout)
    head = repo.atualizar()
    resumo['head'] = head
    firm = cfg.law_firm_id

    controle = db.session.get(PromptLibraryGithubControle, firm)
    if controle is None:
        controle = PromptLibraryGithubControle(law_firm_id=firm)
        db.session.add(controle)
    # Só o erro de leitura do GitHub se resolve numa rodada do trazer; erro de
    # envio (CPF no texto, chave SSH) não justifica varrer todas as pastas.
    em_erro = (PromptLibraryGithub.query
               .filter(PromptLibraryGithub.law_firm_id == firm,
                       PromptLibraryGithub.mensagem.contains(ERRO_DO_GITHUB))
               .count())
    if controle.head == head and not controle.mensagem and not em_erro:
        controle.rodada_em = _agora()
        db.session.commit()
        return resumo

    por_pasta = _pastas(repo.arquivos(head, cfg.pasta))
    ligacoes = {lg.pasta: lg for lg in PromptLibraryGithub.query.filter(
        PromptLibraryGithub.law_firm_id == firm, PromptLibraryGithub.pasta.isnot(None))}

    # Primeiro as que sumiram: pasta renomeada libera o comando antes da nova.
    for pasta, ligacao in ligacoes.items():
        if pasta in por_pasta:
            continue
        _pasta_sumiu(ligacao)
        db.session.commit()
        resumo['arquivadas'] += 1

    for pasta in sorted(por_pasta):
        try:
            ligacao = ligacoes.get(pasta)
            if ligacao is not None:
                feito = _pasta_ligada(repo, cfg, head, pasta, por_pasta[pasta], ligacao)
            else:
                feito = _pasta_nova(repo, cfg, head, pasta, por_pasta[pasta])
            db.session.commit()
        except (ValueError, ErroGit) as e:
            db.session.rollback()
            logger.warning('skills github: pasta %s não sincronizada: %s', pasta, e)
            resumo['erros'].append(f'{pasta}: {e}')
            _marcar_erro(firm, pasta, str(e))
            continue
        if feito:
            resumo[feito] += 1

    controle = db.session.get(PromptLibraryGithubControle, firm)
    if controle is None:  # a linha nova se perdeu num rollback de pasta
        controle = PromptLibraryGithubControle(law_firm_id=firm)
        db.session.add(controle)
    controle.head = head
    controle.rodada_em = _agora()
    controle.mensagem = '; '.join(resumo['erros'])[:500] or None
    db.session.commit()
    return resumo


# ── trava ────────────────────────────────────────────────────────────────────

class TravaOcupada(Exception):
    """Outra sincronização (cron, tela) está usando a cópia do repositório."""


_trava_local = threading.local()


def _caminho_trava(cfg: Config) -> Path:
    # Ao lado da pasta das cópias (``SKILLS_GIT_DIR``): ``instance/.skills_github.lock``.
    return cfg.local.parent.parent / '.skills_github.lock'


@contextmanager
def trava(cfg: Config, esperar: bool):
    """Uma sincronização por vez na cópia do repositório (``fcntl.flock``).

    Reentrante na mesma thread: o cron segura a trava e chama ``trazer`` e
    ``enviar_pendentes`` dentro dela. Outra thread ou processo espera
    (``esperar``) ou recebe ``TravaOcupada``.
    """
    caminho = _caminho_trava(cfg)
    seguradas = getattr(_trava_local, 'seguradas', None)
    if seguradas is None:
        seguradas = _trava_local.seguradas = {}
    if seguradas.get(caminho):
        seguradas[caminho] += 1
        try:
            yield
        finally:
            seguradas[caminho] -= 1
        return
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, 'w') as arquivo:
        try:
            fcntl.flock(arquivo, fcntl.LOCK_EX if esperar else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise TravaOcupada('outra sincronização com o GitHub está em andamento') from None
        seguradas[caminho] = 1
        try:
            yield
        finally:
            seguradas.pop(caminho, None)
            fcntl.flock(arquivo, fcntl.LOCK_UN)


# ── Biblioteca → GitHub ──────────────────────────────────────────────────────

def _autor(user) -> tuple[str, str]:
    nome = (getattr(user, 'name', None) or '').strip()
    email = (getattr(user, 'email', None) or '').strip()
    if not nome or not email:
        return AUTOR_SEM_USUARIO
    return nome, email


def _gravar_estado(link, estado: str, mensagem: str | None) -> str:
    link.estado = estado
    link.mensagem = (mensagem or None) and mensagem[:500]
    link.sincronizado_em = _agora()
    db.session.commit()
    return estado


def _pendente(link, motivo: str) -> str:
    return _gravar_estado(link, 'pendente', MENSAGEM_PENDENTE.format(motivo=motivo[:300]))


def _nome_seguro(nome: str) -> bool:
    partes = (nome or '').split('/')
    return bool(nome) and not nome.startswith('/') and partes[0] != '.git' \
        and not any(p in ('', '.', '..') for p in partes)


def _caminho_plugin(cfg: Config) -> str:
    # plugins/intellexia/skills → plugins/intellexia/.claude-plugin/plugin.json
    return posixpath.join(posixpath.dirname(cfg.pasta), '.claude-plugin', 'plugin.json')


def _corpo_publicado(item, link, corpo_head: str) -> str:
    v = (PromptLibraryVersion.query
         .filter_by(law_firm_id=item.law_firm_id, item_id=item.id, versao=link.versao_publicada)
         .first()) if link.versao_publicada else None
    return v.corpo if v is not None else corpo_head


def _mudancas_dos_anexos(anexos_item: list[dict], conteudos: dict, base: str) -> dict:
    """Anexos de texto que mudaram, entraram ou saíram; script e binário nunca entram."""
    mudancas = {}
    do_item = {a['nome']: str(a.get('conteudo') or '').encode('utf-8') for a in anexos_item}
    for nome, conteudo in do_item.items():
        if nome == 'SKILL.md' or not _nome_seguro(nome) or not fmt.eh_editavel(nome, conteudo):
            continue
        if nome in conteudos and not fmt.eh_editavel(nome, conteudos[nome]):
            continue  # o nome é de um script ou binário do GitHub: só leitura
        if conteudos.get(nome) != conteudo:
            mudancas[f'{base}/{nome}'] = conteudo
    for nome, conteudo in conteudos.items():
        if nome != 'SKILL.md' and nome not in do_item and fmt.eh_editavel(nome, conteudo):
            mudancas[f'{base}/{nome}'] = None
    return mudancas


def _conflito_no_envio(repo, cfg: Config, item, link, head: str, arquivos: dict) -> str | None:
    """A pasta mudou no GitHub desde a última sincronização: aplica a do GitHub.

    Devolve ``'conflito'`` quando havia edição local não publicada; ``None``
    quando a linha só foi alinhada (envio nosso não registrado, ou nada local a
    perder) e o envio pode seguir.
    """
    dados = _ler_pasta(repo, cfg, head, link.pasta, arquivos)
    if _realinhar_envio_proprio(item, link, dados, head):
        return None
    autor = repo.ultimo_autor(head, f'{cfg.pasta}/{link.pasta}')
    versao_antes = item.versao
    tinha_local = (item.versao or 0) > (link.versao_publicada or 0) or link.estado == 'pendente'
    gravou = _aplicar_do_github(item, dados, link, head, autor, f'GitHub: {autor[0]}')
    if gravou and link.pedido_estado == 'aguardando':
        link.pedido_estado = 'superado'
    if gravou and tinha_local:
        link.estado = 'conflito'
        link.mensagem = MENSAGEM_CONFLITO.format(versao=versao_antes)
        db.session.commit()
        return 'conflito'
    db.session.flush()
    return None


def _numero(versao: str) -> tuple[int, ...]:
    return tuple(int(p) for p in versao.split('.'))


def _corpo_para_subir(corpo: str, corpo_publicado: str) -> str:
    """Edição feita sobre o texto de antes do último envio (versão menor que a
    publicada) segue a numeração publicada, em vez de voltar a versão."""
    atual, publicada = fmt.versao_da_skill(corpo), fmt.versao_da_skill(corpo_publicado)
    if atual and publicada and _numero(atual) < _numero(publicada):
        return corpo.replace(f'Versão {atual} · ', f'Versão {publicada} · ', 1)
    return corpo


def _concluir(link, item_id: int, versao_enviada: int) -> str:
    """Fecha o envio da versão ``versao_enviada``: ``ok`` só se ela ainda é a do item.

    Outra edição salva durante o envio (que achou a trava ocupada) fica
    ``pendente``, para o cron publicá-la; nunca é dada como publicada.
    """
    link.versao_publicada = versao_enviada
    db.session.commit()  # nova transação: a leitura abaixo vê o que foi salvo depois
    atual = (db.session.query(PromptLibraryItem.versao).filter(PromptLibraryItem.id == item_id)
             .with_for_update().scalar())
    if atual == versao_enviada:
        return _gravar_estado(link, 'ok', None)
    return _pendente(link, 'nova edição salva durante o envio')


def _tentar_envio(repo, cfg: Config, item, link, autor: tuple[str, str]) -> str:
    """Uma tentativa: ``fetch``, conflito, mudanças, versões e ``push``.

    O texto enviado é um retrato do item (``versao_enviada``): outra edição
    salva no meio do envio nunca é sobrescrita nem dada como publicada.
    """
    base = f'{cfg.pasta}/{link.pasta}'
    db.session.refresh(item)
    head = repo.atualizar()
    arquivos = repo.arquivos(head, base)
    if 'SKILL.md' not in arquivos:
        # Pasta apagada (ou esvaziada) no GitHub: a próxima rodada do trazer
        # arquiva o item. Enviar a ressuscitaria.
        return _gravar_estado(link, 'erro', MENSAGEM_PASTA_APAGADA)
    if arquivos != _mapa(link.arquivos_json):
        if _conflito_no_envio(repo, cfg, item, link, head, arquivos) == 'conflito':
            return 'conflito'

    # Retrato do item: depois de qualquer commit desta função o objeto é
    # relido do banco e pode já trazer uma edição posterior.
    item_id, law_firm_id = item.id, item.law_firm_id
    versao_enviada, corpo_item, descricao_item = item.versao, item.corpo, item.descricao
    anexos_item = svc.anexos(item)
    if svc.dados_pessoais(descricao_item or '', corpo_item or '',
                          *[str(a.get('conteudo') or '') for a in anexos_item]):
        return _gravar_estado(link, 'erro', MENSAGEM_DADOS_PESSOAIS)

    conteudos = {c: repo.ler(head, f'{base}/{c}') for c in arquivos}
    bruto, meta, corpo_head = fmt.separar_skill_md(conteudos['SKILL.md'].decode('utf-8'))
    descricao_head = '' if meta.get('description') is None else str(meta.get('description')).strip()
    descricao_mudou = (descricao_head or None) != (descricao_item or None)
    mudancas = _mudancas_dos_anexos(anexos_item, conteudos, base)
    if not mudancas and not descricao_mudou and corpo_head == corpo_item:
        # Nada a publicar: zero commits.
        return _concluir(link, item_id, versao_enviada)

    publicado = _corpo_publicado(item, link, corpo_head)
    corpo, versao_skill = fmt.subir_versao_skill(_corpo_para_subir(corpo_item, publicado), publicado,
                                                 now_sp().date())
    if corpo != corpo_item:
        # A versão nova vai também para o item e para a versão enviada do
        # histórico (sem criar outra), gravada ANTES do push: se o processo
        # morrer depois do push, o GitHub e a Biblioteca já têm o mesmo texto.
        # UPDATE condicionado à versão: se outra edição foi salva no meio, nada
        # é sobrescrito e o envio fica para ela.
        alterados = (PromptLibraryItem.query
                     .filter(PromptLibraryItem.id == item_id, PromptLibraryItem.versao == versao_enviada)
                     .update({'corpo': corpo}, synchronize_session=False))
        if alterados != 1:
            db.session.rollback()
            return _pendente(link, 'nova edição salva durante o envio')
        (PromptLibraryVersion.query
         .filter_by(law_firm_id=law_firm_id, item_id=item_id, versao=versao_enviada)
         .update({'corpo': corpo}, synchronize_session=False))
        db.session.commit()
        db.session.expire(item)
    skill_md = None
    if descricao_mudou or corpo != corpo_head:
        if descricao_mudou:
            nome, descricao = meta.get('name') or link.pasta, descricao_item or ''
        else:
            nome, descricao = meta.get('name'), meta.get('description')
        skill_md = fmt.montar_skill_md(bruto, meta, nome, descricao, corpo)
        mudancas[f'{base}/SKILL.md'] = skill_md.encode('utf-8')

    versao_plugin = None
    caminho_plugin = _caminho_plugin(cfg)
    try:
        plugin = repo.ler(head, caminho_plugin).decode('utf-8')
    except ErroGit:
        plugin = None  # repositório sem plugin.json: o commit sai sem subir a versão do plugin
    if plugin is not None:
        plugin_novo, versao_plugin = fmt.subir_versao_plugin(plugin, skill_nova=False)
        mudancas[caminho_plugin] = plugin_novo.encode('utf-8')

    mensagem = (f'plugin {versao_plugin}: ' if versao_plugin else '') + link.pasta \
        + (f' v{versao_skill}' if versao_skill else '') + f' (Biblioteca do IntellexIA, {autor[0]})'
    sha = repo.enviar(head, mudancas, mensagem, autor)

    link.arquivos_json = json.dumps(repo.arquivos(sha, base), sort_keys=True)
    link.commit_sha = sha
    if skill_md is not None:
        link.frontmatter_bruto = fmt.separar_skill_md(skill_md)[0]
    return _concluir(link, item_id, versao_enviada)


def _enviar_travado(item, link, user, cfg: Config, timeout: int) -> str:
    repo = _repositorio(cfg, timeout)
    autor = _autor(user)
    try:
        for _ in range(TENTATIVAS_PUSH):
            try:
                return _tentar_envio(repo, cfg, item, link, autor)
            except PushRecusado:
                db.session.rollback()
                logger.info('skills github: push de %s recusado (branch andou); tentando de novo', link.pasta)
        return _pendente(link, f'o GitHub recusou o envio {TENTATIVAS_PUSH} vezes')
    except SemAcesso as e:
        db.session.rollback()
        logger.warning('skills github: sem acesso ao enviar %s: %s', link.pasta, e)
        return _gravar_estado(link, 'erro', MENSAGEM_SEM_ACESSO)
    except ErroGit as e:
        db.session.rollback()
        logger.warning('skills github: envio de %s pendente: %s', link.pasta, e)
        return _pendente(link, str(e) or 'falha ao falar com o GitHub')
    except ValueError as e:
        # Pasta do GitHub que não dá para ler (frontmatter quebrado, limites).
        db.session.rollback()
        logger.warning('skills github: pasta %s ilegível no envio: %s', link.pasta, e)
        _marcar_erro(item.law_firm_id, link.pasta, str(e))
        return link.estado


def _ligacao_para_envio(item, cfg: Config | None):
    if cfg is None or item is None or item.law_firm_id != cfg.law_firm_id:
        return None
    if item.tipo != 'skill' or item.visibilidade != 'escritorio' or item.arquivado_em is not None:
        return None
    ligacao = link(item)
    return ligacao if ligacao is not None and ligacao.pasta else None


def enviar(item, user, cfg: Config | None = None, esperar: bool = False, timeout: int = 15) -> str:
    """Publica no GitHub o texto da skill sincronizada (``SKILL.md`` e anexos de texto).

    Chamado depois do commit do banco: o item já está salvo e nada aqui o
    desfaz. Devolve o estado final (``ok``, ``pendente``, ``conflito``,
    ``erro``, ``desligado``), também gravado na linha de sincronização. Requisição
    da tela usa ``timeout=15``; o cron, 60.
    """
    cfg = cfg or configuracao()
    ligacao = _ligacao_para_envio(item, cfg)
    if ligacao is None:
        return 'desligado'
    if not cfg.enviar:
        return _gravar_estado(ligacao, 'desligado', MENSAGEM_DESLIGADO)
    achados = svc.dados_pessoais(item.descricao or '', item.corpo or '',
                                 *[str(a.get('conteudo') or '') for a in svc.anexos(item)])
    if achados:
        return _gravar_estado(ligacao, 'erro', f'{MENSAGEM_DADOS_PESSOAIS} ({", ".join(achados[:3])})')
    try:
        with trava(cfg, esperar):
            return _enviar_travado(item, ligacao, user, cfg, timeout)
    except TravaOcupada:
        db.session.rollback()
        return _pendente(ligacao, 'outra sincronização em andamento')


def _usuario_do_envio(ligacao) -> User | None:
    user_id = ligacao.decidido_por_id
    if not user_id:
        ultima = (PromptLibraryVersion.query
                  .filter_by(law_firm_id=ligacao.law_firm_id, item_id=ligacao.item_id)
                  .order_by(PromptLibraryVersion.versao.desc()).first())
        user_id = ultima.editado_por_id if ultima is not None else None
    if not user_id:
        return None
    user = db.session.get(User, user_id)
    return user if user is not None and user.law_firm_id == ligacao.law_firm_id else None


def enviar_pendentes(cfg: Config | None = None, esperar: bool = True, timeout: int = 60) -> dict:
    """Reenvia as skills com envio pendente (e as que pararam por falta de acesso).

    Usado pelo cron e pelo "Sincronizar agora", que já seguram a trava (ela é
    reentrante). Com ``esperar=False`` e trava ocupada por outro, levanta
    ``TravaOcupada``.
    """
    cfg = cfg or configuracao()
    resumo = {'enviadas': 0, 'falhas': 0}
    if cfg is None or not cfg.enviar:
        return resumo
    with trava(cfg, esperar):
        ids = [i for (i,) in db.session.query(PromptLibraryGithub.id).filter(
            PromptLibraryGithub.law_firm_id == cfg.law_firm_id,
            PromptLibraryGithub.pasta.isnot(None),
            db.or_(PromptLibraryGithub.estado == 'pendente',
                   db.and_(PromptLibraryGithub.estado == 'erro',
                           PromptLibraryGithub.mensagem == MENSAGEM_SEM_ACESSO)),
        ).order_by(PromptLibraryGithub.id)]
        for ligacao_id in ids:
            ligacao = db.session.get(PromptLibraryGithub, ligacao_id)
            item = db.session.get(PromptLibraryItem, ligacao.item_id) if ligacao is not None else None
            if _ligacao_para_envio(item, cfg) is None:
                continue
            estado = enviar(item, _usuario_do_envio(ligacao), cfg, esperar=True, timeout=timeout)
            resumo['enviadas' if estado == 'ok' else 'falhas'] += 1
    return resumo
