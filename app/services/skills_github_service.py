"""Skills do escritório sincronizadas com o GitHub: regras (pasta ↔ item, trazer).

O acesso ao ``git`` fica todo em ``skills_git_client``; o formato do
``SKILL.md`` em ``skills_github_formato``. Aqui ficam as regras de negócio:
qual item da Biblioteca corresponde a qual pasta, o que vira versão nova e o
que fica em erro. Design em
``docs/superpowers/specs/2026-11-27-skills-github-sincronizacao-design.md``.

Configuração só pelo ambiente, lida na hora da chamada (sem ``SKILLS_GIT_REMOTE``
ou sem ``SKILLS_GIT_LAW_FIRM_ID`` o recurso fica desligado).
"""

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func

from app.models import (
    db, PromptLibraryGithub, PromptLibraryGithubControle, PromptLibraryItem, User,
)
from app.services import prompt_library_service as svc
from app.services import skills_github_formato as fmt
from app.services.skills_git_client import ErroGit, RepositorioSkills

logger = logging.getLogger(__name__)

_RAIZ_PROJETO = Path(__file__).resolve().parent.parent.parent

# Mensagem de erro gravada pelo trazer (pasta do GitHub que não deu para ler):
# só essa o próprio trazer limpa quando a pasta volta ao estado sincronizado.
ERRO_DO_GITHUB = 'Pasta do GitHub com problema: '

MENSAGEM_CONFLITO = ('Sua edição não foi publicada: a skill mudou no GitHub ao mesmo tempo. '
                     'Ela está na versão {versao} do histórico.')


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
    em_erro = PromptLibraryGithub.query.filter_by(law_firm_id=firm, estado='erro').count()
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
