"""Skills do escritório sincronizadas com o GitHub: regras (pasta ↔ item, trazer).

O acesso ao ``git`` fica todo em ``skills_git_client``; o formato do
``SKILL.md`` em ``skills_github_formato``. Aqui ficam as regras de negócio:
qual item da Biblioteca corresponde a qual pasta, o que vira versão nova e o
que fica em erro. Design em
``docs/superpowers/specs/2026-11-27-skills-github-sincronizacao-design.md``.

Configuração só pelo ambiente, lida na hora da chamada (sem ``SKILLS_GIT_REMOTE``
ou sem ``SKILLS_GIT_LAW_FIRM_ID`` o recurso fica desligado).
"""

import difflib
import fcntl
import json
import logging
import os
import posixpath
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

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
MENSAGEM_SO_ADMIN = 'Só administradores aprovam, recusam ou despublicam skills do Claude do escritório.'
MENSAGEM_RECURSO_DESLIGADO = 'O Claude do escritório (skills no GitHub) não está ligado para este escritório.'
MENSAGEM_SO_LEITURA = ('Publicação no Claude do escritório desligada neste ambiente: '
                       'aprovar, publicar e remover skills só no ambiente que envia ao GitHub.')

AUTOR_SEM_USUARIO = ('IntellexIA', 'noreply@intellexia.com.br')
TENTATIVAS_PUSH = 3
# Envio feito numa requisição da tela (salvar, aprovar, publicar, despublicar):
# tudo, tentativas somadas, em cerca de 20 s (o gunicorn corta em 30). Passou
# disso, não há nova tentativa: o envio fica pendente para o cron. O cron não
# tem prazo total (60 s por chamada, até TENTATIVAS_PUSH tentativas).
PRAZO_TELA = 20


class ProblemaNoGitHub(ValueError):
    """O que está no GitHub não dá para ler (pasta sem ``SKILL.md``, frontmatter
    inválido, limites da Biblioteca, ``plugin.json`` sem versão). Só esse erro
    é gravado com o prefixo ``ERRO_DO_GITHUB``, que o trazer limpa quando a
    pasta volta ao estado sincronizado; falha nossa no envio não leva o prefixo."""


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


def _repositorio(cfg: Config, timeout: int = 60, prazo: float | None = None) -> RepositorioSkills:
    return RepositorioSkills(cfg.remote, cfg.branch, cfg.local, timeout=timeout, prazo=prazo)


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


def ligacoes_do_escritorio(law_firm_id: int) -> dict[int, PromptLibraryGithub]:
    """Todas as linhas de sincronização do escritório (com e sem pasta), por item — uma consulta,
    para a listagem da Biblioteca não ir ao banco card a card."""
    return {lg.item_id: lg for lg in PromptLibraryGithub.query.filter_by(law_firm_id=law_firm_id)}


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
    sem ``SKILL.md``, frontmatter inválido, limites estourados (sempre como
    ``ProblemaNoGitHub``).
    """
    try:
        return _ler_pasta_ou_erro(repo, cfg, commit, pasta, arquivos)
    except ProblemaNoGitHub:
        raise
    except ValueError as e:  # UnicodeDecodeError e ErroBiblioteca inclusive
        raise ProblemaNoGitHub(str(e)) from e


def _ler_pasta_ou_erro(repo: RepositorioSkills, cfg: Config, commit: str, pasta: str, arquivos: dict) -> dict:
    if 'SKILL.md' not in arquivos:
        raise ProblemaNoGitHub('pasta sem SKILL.md')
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


def _retomar_envio(cfg: Config, ligacao) -> None:
    """Linha que o trazer deu como ``ok`` mas cujo item tem edição ainda não
    publicada (o envio parou num erro do GitHub, agora resolvido): volta para
    ``pendente``, senão nada a reenviaria. Pedido aguardando só sai pela aprovação."""
    if ligacao.pedido_estado == 'aguardando':
        return
    item = db.session.get(PromptLibraryItem, ligacao.item_id)
    if item is None or (item.versao or 0) <= (ligacao.versao_publicada or 0):
        return
    if cfg.enviar:
        ligacao.estado = 'pendente'
        ligacao.mensagem = MENSAGEM_PENDENTE.format(motivo='edição ainda não publicada')
    else:
        ligacao.estado, ligacao.mensagem = 'desligado', MENSAGEM_DESLIGADO


def _pasta_ligada(repo, cfg: Config, commit: str, pasta: str, arquivos: dict, ligacao) -> str | None:
    if arquivos == _mapa(ligacao.arquivos_json):
        # Voltou ao estado sincronizado depois de um erro de leitura: resolvido.
        if ERRO_DO_GITHUB in (ligacao.mensagem or ''):
            ligacao.mensagem = _sem_erro_do_github(ligacao.mensagem)
            if ligacao.estado == 'erro' and not ligacao.mensagem:
                ligacao.estado = 'ok'
                _retomar_envio(cfg, ligacao)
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

MAX_PASTA = 64  # prompt_library_github.pasta
MENSAGEM_SEM_PASTA_DAS_SKILLS = ('pasta das skills ({pasta}) não encontrada no GitHub — nada foi arquivado. '
                                 'Confira SKILLS_GIT_PATH e o repositório.')
MENSAGEM_SUMICO_EM_MASSA = ('{sumidas} de {total} skills sumiram do GitHub de uma vez — nada foi arquivado. '
                            'Confira o repositório e a configuração; se foi de propósito, arquive as skills '
                            'na Biblioteca.')


def _bloqueio_de_arquivamento(cfg: Config, arquivos: dict, por_pasta: dict, ligacoes: dict,
                              sumidas: list) -> str | None:
    """Motivo para não arquivar nada nesta rodada, ou ``None``.

    ``git ls-tree`` num caminho que não existe devolve vazio sem erro: um erro
    de digitação em ``SKILLS_GIT_PATH`` ou o repositório reorganizado fariam
    todas as skills "sumirem" e serem arquivadas de uma vez (favoritos e
    ligações apagados). Sumir mais da metade numa rodada também é tratado assim.
    """
    if not arquivos or (not por_pasta and ligacoes):
        return MENSAGEM_SEM_PASTA_DAS_SKILLS.format(pasta=cfg.pasta)
    if len(sumidas) > 1 and len(sumidas) * 2 > len(ligacoes):
        return MENSAGEM_SUMICO_EM_MASSA.format(sumidas=len(sumidas), total=len(ligacoes))
    return None


def trazer(cfg: Config | None = None, timeout: int = 60) -> dict:
    """Uma rodada GitHub → Biblioteca (cron e "Sincronizar agora").

    Termina cedo quando o ``head`` é o da rodada anterior, sem pasta recusada
    pendente (``controle.mensagem``) e sem linha em erro. Cada pasta é gravada
    à parte: a que falha (qualquer exceção, banco inclusive) fica em erro e as
    outras seguem. Pasta das skills ausente no GitHub, ou mais da metade das
    skills sumindo de uma vez, não arquiva nada (``_bloqueio_de_arquivamento``).
    Erro do ``git`` ao buscar o remoto sobe para quem chamou.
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

    arquivos = repo.arquivos(head, cfg.pasta)
    por_pasta = _pastas(arquivos)
    ligacoes = {lg.pasta: lg for lg in PromptLibraryGithub.query.filter(
        PromptLibraryGithub.law_firm_id == firm, PromptLibraryGithub.pasta.isnot(None))}

    # Primeiro as que sumiram: pasta renomeada libera o comando antes da nova.
    sumidas = [p for p in ligacoes if p not in por_pasta]
    bloqueio = _bloqueio_de_arquivamento(cfg, arquivos, por_pasta, ligacoes, sumidas)
    if bloqueio:
        logger.error('skills github: %s', bloqueio)
        resumo['erros'].append(bloqueio)
        sumidas = []
    for pasta in sumidas:
        try:
            _pasta_sumiu(ligacoes[pasta])
            db.session.commit()
        except Exception as e:  # noqa: BLE001 — uma pasta não para a rodada
            db.session.rollback()
            logger.exception('skills github: pasta %s sumiu, mas o item não foi arquivado', pasta)
            resumo['erros'].append(f'{pasta}: sumiu do GitHub, mas não deu para arquivar a skill '
                                   f'({type(e).__name__})')
            continue
        resumo['arquivadas'] += 1

    for pasta in sorted(por_pasta):
        try:
            if len(pasta) > MAX_PASTA:
                raise ValueError(f'nome da pasta com mais de {MAX_PASTA} caracteres')
            ligacao = ligacoes.get(pasta)
            if ligacao is not None:
                feito = _pasta_ligada(repo, cfg, head, pasta, por_pasta[pasta], ligacao)
            else:
                feito = _pasta_nova(repo, cfg, head, pasta, por_pasta[pasta])
            db.session.commit()
        except Exception as e:  # noqa: BLE001 — uma pasta não para a rodada
            db.session.rollback()
            if isinstance(e, (ValueError, ErroGit)):
                logger.warning('skills github: pasta %s não sincronizada: %s', pasta, e)
                motivo = str(e)
            else:  # banco (pasta longa, unique, deadlock) ou erro nosso: detalhe só no log
                logger.exception('skills github: pasta %s não sincronizada', pasta)
                motivo = f'erro inesperado ao gravar ({type(e).__name__}); o detalhe ficou no log'
            resumo['erros'].append(f'{pasta[:80]}: {motivo}')
            try:
                _marcar_erro(firm, pasta, motivo)
            except Exception:  # noqa: BLE001
                db.session.rollback()
                logger.exception('skills github: não deu para marcar o erro da pasta %s', pasta)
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


class EnvioRecusado(svc.ErroBiblioteca):
    """O envio não pode ser feito como pedido (a pasta da skill nova já existe
    no GitHub): sobe para quem chamou, sem virar estado da linha."""


_trava_local = threading.local()


def _caminho_trava(cfg: Config) -> Path:
    # Dentro da pasta das cópias (``SKILLS_GIT_DIR``, padrão ``instance/skills_github``):
    # uma trava por instalação, e nunca na raiz do disco com ``SKILLS_GIT_DIR`` absoluto.
    return cfg.local.parent / '.skills_github.lock'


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


def _quebras_unix(conteudo: bytes | None) -> bytes | None:
    if conteudo is None:
        return None
    return conteudo.replace(b'\r\n', b'\n').replace(b'\r', b'\n')


def _mudancas_dos_anexos(anexos_item: list[dict], conteudos: dict, base: str) -> dict:
    r"""Anexos de texto que mudaram, entraram ou saíram; script e binário nunca entram.

    A Biblioteca guarda as quebras de linha como ``\n``: arquivo do GitHub com
    CRLF e o mesmo texto não é mudança (não é reescrito)."""
    mudancas = {}
    do_item = {a['nome']: str(a.get('conteudo') or '').encode('utf-8') for a in anexos_item}
    for nome, conteudo in do_item.items():
        if nome == 'SKILL.md' or not _nome_seguro(nome) or not fmt.eh_editavel(nome, conteudo):
            continue
        if nome in conteudos and not fmt.eh_editavel(nome, conteudos[nome]):
            continue  # o nome é de um script ou binário do GitHub: só leitura
        if _quebras_unix(conteudos.get(nome)) != conteudo:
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


def _gravar_corpo_enviado(item, law_firm_id: int, versao_enviada: int, corpo: str) -> bool:
    """Grava no item e na versão enviada do histórico (sem criar outra) o corpo
    com a linha de versão nova, ANTES do push: se o processo morrer depois do
    push, o GitHub e a Biblioteca já têm o mesmo texto. UPDATE condicionado à
    versão: se outra edição foi salva no meio, nada é sobrescrito (``False``) e
    o envio fica para ela."""
    alterados = (PromptLibraryItem.query
                 .filter(PromptLibraryItem.id == item.id, PromptLibraryItem.versao == versao_enviada)
                 .update({'corpo': corpo}, synchronize_session=False))
    if alterados != 1:
        db.session.rollback()
        return False
    (PromptLibraryVersion.query
     .filter_by(law_firm_id=law_firm_id, item_id=item.id, versao=versao_enviada)
     .update({'corpo': corpo}, synchronize_session=False))
    db.session.commit()
    db.session.expire(item)
    return True


def _commitar(repo, cfg: Config, head: str, mudancas: dict, rotulo: str, autor: tuple[str, str],
              skill_nova: bool) -> str:
    """Sobe a versão do ``plugin.json`` (PATCH, ou MINOR em skill nova) junto
    das ``mudancas`` e faz o commit + push. Devolve o sha do commit."""
    versao_plugin = None
    caminho_plugin = _caminho_plugin(cfg)
    try:
        plugin = repo.ler(head, caminho_plugin)
    except ErroGit:
        plugin = None  # repositório sem plugin.json: o commit sai sem subir a versão do plugin
    if plugin is not None:
        try:
            plugin_novo, versao_plugin = fmt.subir_versao_plugin(plugin.decode('utf-8'), skill_nova=skill_nova)
        except ValueError as e:
            raise ProblemaNoGitHub(f'{caminho_plugin}: {e}') from e
        mudancas[caminho_plugin] = plugin_novo.encode('utf-8')
    mensagem = (f'plugin {versao_plugin}: ' if versao_plugin else '') + rotulo \
        + f' (Biblioteca do IntellexIA, {autor[0]})'
    return repo.enviar(head, mudancas, mensagem, autor)


def _tentar_envio(repo, cfg: Config, item, link, autor: tuple[str, str],
                  versao_aprovada: int | None = None) -> str:
    """Uma tentativa: ``fetch``, conflito, mudanças, versões e ``push``.

    O texto enviado é um retrato do item (``versao_enviada``): outra edição
    salva no meio do envio nunca é sobrescrita nem dada como publicada. Com
    pedido aguardando aprovação, o retrato só sai se for a ``versao_aprovada``
    (a que o admin aprovou ou salvou); senão nada é enviado (``'aguardando'``).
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
    # relido do banco e pode já trazer uma edição posterior. O commit grava o
    # alinhamento de _conflito_no_envio/_realinhar_envio_proprio e abre uma
    # transação nova: item e linha são lidos juntos e atuais (o salvar de
    # não-admin grava a versão e o pedido no mesmo commit).
    db.session.commit()
    db.session.refresh(item)
    db.session.refresh(link)
    item_id, law_firm_id = item.id, item.law_firm_id
    versao_enviada, corpo_item, descricao_item = item.versao, item.corpo, item.descricao
    if link.pedido_estado == 'aguardando' and versao_enviada != versao_aprovada:
        return 'aguardando'
    anexos_item = svc.anexos(item)
    if svc.dados_pessoais(descricao_item or '', corpo_item or '',
                          *[str(a.get('conteudo') or '') for a in anexos_item]):
        return _gravar_estado(link, 'erro', MENSAGEM_DADOS_PESSOAIS)

    conteudos = {c: repo.ler(head, f'{base}/{c}') for c in arquivos}
    try:
        bruto, meta, corpo_head = fmt.separar_skill_md(conteudos['SKILL.md'].decode('utf-8'))
    except ValueError as e:
        raise ProblemaNoGitHub(str(e)) from e
    # A Biblioteca guarda ``\n``: CRLF no GitHub com o mesmo texto não é mudança.
    corpo_head = svc._quebras_unix(corpo_head)
    descricao_head = '' if meta.get('description') is None else str(meta.get('description')).strip()
    descricao_mudou = (descricao_head or None) != (descricao_item or None)
    mudancas = _mudancas_dos_anexos(anexos_item, conteudos, base)
    if not mudancas and not descricao_mudou and corpo_head == corpo_item:
        # Nada a publicar: zero commits.
        return _concluir(link, item_id, versao_enviada)

    publicado = _corpo_publicado(item, link, corpo_head)
    corpo, versao_skill = fmt.subir_versao_skill(_corpo_para_subir(corpo_item, publicado), publicado,
                                                 now_sp().date())
    if corpo != corpo_item and not _gravar_corpo_enviado(item, law_firm_id, versao_enviada, corpo):
        return _pendente(link, 'nova edição salva durante o envio')
    skill_md = None
    if descricao_mudou or corpo != corpo_head:
        if descricao_mudou:
            nome, descricao = meta.get('name') or link.pasta, descricao_item or ''
        else:
            nome, descricao = meta.get('name'), meta.get('description')
        skill_md = fmt.montar_skill_md(bruto, meta, nome, descricao, corpo)
        mudancas[f'{base}/SKILL.md'] = skill_md.encode('utf-8')

    sha = _commitar(repo, cfg, head, mudancas, link.pasta + (f' v{versao_skill}' if versao_skill else ''),
                    autor, skill_nova=False)

    link.arquivos_json = json.dumps(repo.arquivos(sha, base), sort_keys=True)
    link.commit_sha = sha
    if skill_md is not None:
        link.frontmatter_bruto = fmt.separar_skill_md(skill_md)[0]
    return _concluir(link, item_id, versao_enviada)


def _enviar_travado(item, link, user, cfg: Config, timeout: int, tentar=None, prazo: float | None = None) -> str:
    """Roda ``tentar`` (ajuste, skill nova ou remoção) até ``TENTATIVAS_PUSH``
    vezes enquanto o push for recusado; falha do GitHub vira estado da linha.

    ``prazo`` (segundos, requisição da tela): tempo total das tentativas; cada
    chamada ao ``git`` é cortada no que sobra, e vencido o prazo não há nova
    tentativa (o envio fica ``pendente``). ``None`` (cron): sem prazo total."""
    tentar = tentar or _tentar_envio
    fim = time.monotonic() + prazo if prazo else None
    repo = _repositorio(cfg, timeout, fim)
    autor = _autor(user)
    try:
        for tentativa in range(TENTATIVAS_PUSH):
            if tentativa and fim is not None and time.monotonic() >= fim:
                return _pendente(link, 'o GitHub recusou o envio e o tempo da tela acabou')
            try:
                return tentar(repo, cfg, item, link, autor)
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
    except EnvioRecusado:
        db.session.rollback()
        raise
    except ProblemaNoGitHub as e:
        db.session.rollback()
        if link.pasta is None:  # skill nova: ainda não há pasta para marcar
            return _gravar_estado(link, 'erro', str(e))
        # Pasta do GitHub que não dá para ler (frontmatter quebrado, limites,
        # plugin.json sem versão): o trazer limpa quando ela volta ao normal.
        logger.warning('skills github: pasta %s ilegível no envio: %s', link.pasta, e)
        _marcar_erro(item.law_firm_id, link.pasta, str(e))
        return link.estado
    except ValueError as e:
        # Falha nossa (não do GitHub): sem o prefixo do GitHub, que o trazer
        # limparia deixando a edição sem envio; o cron tenta de novo.
        db.session.rollback()
        logger.exception('skills github: envio de %s falhou', link.pasta or 'skill nova')
        if link.pasta is None:
            return _gravar_estado(link, 'erro', str(e))
        return _pendente(link, f'erro inesperado: {e}')


def _executar(item, ligacao, user, cfg: Config, esperar: bool, timeout: int, tentar=None,
              prazo: float | None = None) -> str:
    try:
        with trava(cfg, esperar):
            return _enviar_travado(item, ligacao, user, cfg, timeout, tentar, prazo)
    except TravaOcupada:
        db.session.rollback()
        return _pendente(ligacao, 'outra sincronização em andamento')


def _ligacao_para_envio(item, cfg: Config | None):
    if cfg is None or item is None or item.law_firm_id != cfg.law_firm_id:
        return None
    if item.tipo != 'skill' or item.visibilidade != 'escritorio' or item.arquivado_em is not None:
        return None
    ligacao = link(item)
    return ligacao if ligacao is not None and ligacao.pasta else None


def enviar(item, user, cfg: Config | None = None, esperar: bool = False, timeout: int = 15,
           versao_aprovada: int | None = None, prazo: float | None = PRAZO_TELA) -> str:
    """Publica no GitHub o texto da skill sincronizada (``SKILL.md`` e anexos de texto).

    Chamado depois do commit do banco: o item já está salvo e nada aqui o
    desfaz. Devolve o estado final (``ok``, ``pendente``, ``conflito``,
    ``erro``, ``desligado``), também gravado na linha de sincronização. Requisição
    da tela usa ``timeout=15`` por chamada e ``prazo=PRAZO_TELA`` no total; o
    cron, 60 por chamada e sem prazo total (``prazo=None``). Com pedido aguardando aprovação,
    só envia se o item estiver na ``versao_aprovada``; senão devolve
    ``'aguardando'`` sem enviar nada.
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
    return _executar(item, ligacao, user, cfg, esperar, timeout,
                     tentar=lambda r, c, i, lg, a: _tentar_envio(r, c, i, lg, a, versao_aprovada),
                     prazo=prazo)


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


def _filtro_pendentes(law_firm_id: int) -> tuple:
    """Linhas que o cron reenvia (só onde a publicação está ligada): envio
    pendente, parado por falta de acesso, ou ``desligado`` — salvo enquanto o
    ambiente rodava com ``SKILLS_GIT_ENVIAR=false``; ligado o envio, sai também."""
    return (PromptLibraryGithub.law_firm_id == law_firm_id,
            PromptLibraryGithub.pasta.isnot(None),
            # Edição de não-admin aguardando aprovação só sai pela aprovação.
            PromptLibraryGithub.pedido_estado != 'aguardando',
            db.or_(PromptLibraryGithub.estado.in_(('pendente', 'desligado')),
                   db.and_(PromptLibraryGithub.estado == 'erro',
                           PromptLibraryGithub.mensagem == MENSAGEM_SEM_ACESSO)))


def envios_pendentes(law_firm_id: int) -> int:
    """Quantos envios a próxima rodada automática vai tentar (um ``COUNT``)."""
    return (db.session.query(func.count(PromptLibraryGithub.id))
            .filter(*_filtro_pendentes(law_firm_id)).scalar()) or 0


def enviar_pendentes(cfg: Config | None = None, esperar: bool = True, timeout: int = 60) -> dict:
    """Reenvia as skills com envio pendente (e as que pararam por falta de acesso).

    Só o cron (``rodada_completa``): a tela não envia em lote, porque vários
    ``push`` seguidos não cabem no tempo de uma requisição. Reentrante na trava;
    com ``esperar=False`` e trava ocupada por outro, levanta ``TravaOcupada``.
    """
    cfg = cfg or configuracao()
    resumo = {'enviadas': 0, 'falhas': 0}
    if cfg is None or not cfg.enviar:
        return resumo
    with trava(cfg, esperar):
        ids = [i for (i,) in db.session.query(PromptLibraryGithub.id).filter(
            *_filtro_pendentes(cfg.law_firm_id)).order_by(PromptLibraryGithub.id)]
        for ligacao_id in ids:
            ligacao = db.session.get(PromptLibraryGithub, ligacao_id)
            item = db.session.get(PromptLibraryItem, ligacao.item_id) if ligacao is not None else None
            if _ligacao_para_envio(item, cfg) is None or ligacao.pedido_estado == 'aguardando':
                continue
            estado = enviar(item, _usuario_do_envio(ligacao), cfg, esperar=True, timeout=timeout, prazo=None)
            resumo['enviadas' if estado == 'ok' else 'falhas'] += 1
    return resumo


# ── aprovação pelos admins ───────────────────────────────────────────────────
#
# Toda skill que chega ao Claude de todos passa por um admin do IntellexIA: a
# edição de outro usuário numa skill sincronizada vira pedido ("Alteração
# aguardando aprovação") e o pedido de publicação de uma skill nova cria a linha
# sem ``pasta`` até ser aprovado. Publicar, enviar e remover a pasta só por admin.

def sincronizado(item) -> bool:
    """Skill ligada a uma pasta do GitHub, com o recurso ligado para o escritório.

    Linha de pedido de skill nova (``pasta`` vazia) não conta: o item segue as
    regras do dono até ser publicado.
    """
    if item is None or getattr(item, 'id', None) is None:
        return False
    if item.tipo != 'skill' or item.visibilidade != 'escritorio' or item.arquivado_em is not None:
        return False
    if not ativo_para(item.law_firm_id):
        return False
    ligacao = link(item)
    return ligacao is not None and ligacao.pasta is not None


def pedidos_pendentes(law_firm_id: int) -> int:
    """Pedidos aguardando aprovação (skill nova e alteração), para o chip dos admins."""
    return (db.session.query(func.count(PromptLibraryGithub.id))
            .join(PromptLibraryItem, PromptLibraryItem.id == PromptLibraryGithub.item_id)
            .filter(PromptLibraryGithub.law_firm_id == law_firm_id,
                    PromptLibraryItem.law_firm_id == law_firm_id,
                    PromptLibraryGithub.pedido_estado == 'aguardando',
                    PromptLibraryItem.arquivado_em.is_(None),
                    PromptLibraryItem.tipo == 'skill',
                    PromptLibraryItem.visibilidade == 'escritorio')
            .scalar()) or 0


def _exigir_admin(item, user) -> None:
    if not svc._eh_admin(user) or user.law_firm_id != item.law_firm_id:
        raise PermissionError(MENSAGEM_SO_ADMIN)


def _config_do_item(item) -> Config:
    cfg = configuracao()
    if cfg is None or item.law_firm_id != cfg.law_firm_id:
        raise svc.ErroBiblioteca(MENSAGEM_RECURSO_DESLIGADO)
    return cfg


def _exigir_skill_do_escritorio(item) -> None:
    if item.tipo != 'skill' or item.visibilidade != 'escritorio' or item.arquivado_em is not None:
        raise svc.ErroBiblioteca('Só skills compartilhadas com o escritório vão para o Claude do escritório.')


def _abrir_pedido(ligacao, user_id: int | None) -> None:
    ligacao.pedido_estado = 'aguardando'
    ligacao.pedido_por_id = user_id
    ligacao.pedido_em = _agora()
    ligacao.decidido_por_id = None
    ligacao.decidido_em = None
    ligacao.motivo_recusa = None


def _decidir(ligacao, admin, pedido_estado: str, motivo: str | None = None) -> None:
    ligacao.pedido_estado = pedido_estado
    ligacao.decidido_por_id = admin.id
    ligacao.decidido_em = _agora()
    ligacao.motivo_recusa = motivo


_ANTES_PENDENTE, _DEPOIS_PENDENTE = MENSAGEM_PENDENTE.split('{motivo}')


def _motivo_da_falha(ligacao) -> str:
    """O porquê de um envio que não terminou, sem o "tentado de novo automaticamente"
    (publicar skill nova e remover pasta não são retomados pelo cron)."""
    mensagem = ligacao.mensagem or ''
    if mensagem.startswith(_ANTES_PENDENTE) and mensagem.endswith(_DEPOIS_PENDENTE):
        mensagem = mensagem[len(_ANTES_PENDENTE):len(mensagem) - len(_DEPOIS_PENDENTE)]
    return mensagem or 'falha ao falar com o GitHub'


MENSAGEM_APROVACAO_NAO_ENVIADA = ('Não enviado ({motivo}). A skill tem alteração aguardando aprovação: '
                                  'ela só vai ao GitHub quando um admin aprovar.')
MENSAGEM_MUDOU_DEPOIS = ('A skill mudou depois que você abriu o pedido (agora está na versão {versao}). '
                         'Revise a diferença de novo antes de aprovar.')
MENSAGEM_MUDOU_DEPOIS_PUBLICAR = ('A skill mudou depois que você a abriu (agora está na versão {versao}). '
                                  'Confira o texto de novo antes de publicar.')


def marcar_pedido(item, user) -> bool:
    """No salvar de não-admin, antes do ``commit`` do item: "Alteração aguardando
    aprovação" na mesma transação da versão nova, para o cron nunca ver a versão
    do não-admin como a mais nova numa linha que pode ser enviada.

    ``UPDATE`` direto (avaliado na hora, com a trava da linha): pega também a
    linha que uma publicação em andamento acabou de ligar à pasta. Não mexe em
    pedido de skill nova já recusado ou superado. Não faz ``commit``.
    """
    if svc._eh_admin(user) or item.tipo != 'skill' or item.visibilidade != 'escritorio':
        return False
    if not ativo_para(item.law_firm_id):
        return False
    db.session.flush()  # a versão nova primeiro: a linha do item é travada antes da ligação
    alteradas = (PromptLibraryGithub.query
                 .filter(PromptLibraryGithub.law_firm_id == item.law_firm_id,
                         PromptLibraryGithub.item_id == item.id,
                         db.or_(PromptLibraryGithub.pasta.isnot(None),
                                PromptLibraryGithub.pedido_estado.in_(('aguardando', 'nenhum'))))
                 .update({'pedido_estado': 'aguardando', 'pedido_por_id': user.id, 'pedido_em': _agora(),
                          'decidido_por_id': None, 'decidido_em': None, 'motivo_recusa': None},
                         synchronize_session=False))
    return alteradas > 0


def _ultimo_editor(law_firm_id: int, item_id: int) -> int | None:
    ultima = (PromptLibraryVersion.query.filter_by(law_firm_id=law_firm_id, item_id=item_id)
              .order_by(PromptLibraryVersion.versao.desc()).first())
    return ultima.editado_por_id if ultima is not None else None


def _resolver_pedido(item_id: int, ligacao_id: int, admin, versao_aprovada: int) -> None:
    """Depois de um envio aprovado por admin: encerra o pedido aguardando só se o
    que foi ao GitHub alcança a versão atual do item (nenhuma edição mais nova
    sem revisão). Item e linha travados, nessa ordem (a mesma do salvar)."""
    db.session.commit()
    atual = (db.session.query(PromptLibraryItem.versao).filter(PromptLibraryItem.id == item_id)
             .with_for_update().scalar())
    ligacao = (PromptLibraryGithub.query.filter_by(id=ligacao_id)
               .populate_existing().with_for_update().first())
    if ligacao is None or ligacao.pedido_estado != 'aguardando':
        db.session.commit()
        return
    publicada = ligacao.versao_publicada or 0
    if publicada >= (atual or 0):
        _decidir(ligacao, admin, 'nenhum')
    elif publicada >= versao_aprovada:
        # O aprovado foi; a edição mais nova espera a própria aprovação (o cron não a envia).
        if ligacao.estado == 'pendente':
            ligacao.estado, ligacao.mensagem = 'ok', None
    elif ligacao.estado == 'pendente' or ligacao.mensagem == MENSAGEM_SEM_ACESSO:
        # O aprovado não foi, e o cron não envia linha com pedido aguardando.
        ligacao.mensagem = MENSAGEM_APROVACAO_NAO_ENVIADA.format(motivo=_motivo_da_falha(ligacao))[:500]
    db.session.commit()


# ── publicar uma skill nova ──────────────────────────────────────────────────

def _tentar_publicar_nova(repo, cfg: Config, item, link, autor: tuple[str, str], pasta: str,
                          admin, versao_aprovada: int | None) -> str:
    """Uma tentativa de criar a pasta: ``SKILL.md`` (com ``Versão 0.1`` se o texto
    não tiver linha de versão), anexos de texto e o MINOR do ``plugin.json``.

    A ``pasta`` só é gravada na linha depois do push: com ela gravada e a pasta
    ausente no GitHub, o trazer arquivaria o item. Edição salva durante a
    publicação vira pedido aguardando, no mesmo ``commit`` que liga a pasta.
    """
    base = f'{cfg.pasta}/{pasta}'
    db.session.refresh(item)
    head = repo.atualizar()
    if repo.arquivos(head, base):
        raise EnvioRecusado(f'Já existe uma pasta "{pasta}" no GitHub: troque o comando da skill antes de publicar.')
    item_id, law_firm_id = item.id, item.law_firm_id
    versao_enviada, corpo_item, descricao_item = item.versao, item.corpo, item.descricao
    if versao_aprovada is not None and versao_enviada != versao_aprovada:
        raise EnvioRecusado(MENSAGEM_MUDOU_DEPOIS.format(versao=versao_enviada))
    anexos_item = svc.anexos(item)
    if svc.dados_pessoais(descricao_item or '', corpo_item or '',
                          *[str(a.get('conteudo') or '') for a in anexos_item]):
        return _gravar_estado(link, 'erro', MENSAGEM_DADOS_PESSOAIS)
    corpo = corpo_item
    if not fmt.versao_da_skill(corpo):
        corpo = fmt.inserir_versao_inicial(corpo, now_sp().date())
        if not _gravar_corpo_enviado(item, law_firm_id, versao_enviada, corpo):
            return _pendente(link, 'nova edição salva durante o envio')
    versao_skill = fmt.versao_da_skill(corpo)
    # Corpo sem linha em branco a mais: lido de volta, é exatamente o do item.
    skill_md = fmt.montar_skill_md('', {}, pasta, descricao_item or '', corpo)
    mudancas = _mudancas_dos_anexos(anexos_item, {}, base)
    mudancas[f'{base}/SKILL.md'] = skill_md.encode('utf-8')
    sha = _commitar(repo, cfg, head, mudancas, pasta + (f' v{versao_skill}' if versao_skill else ''),
                    autor, skill_nova=True)

    arquivos_publicados = json.dumps(repo.arquivos(sha, base), sort_keys=True)
    # Publicada, a skill passa a ser do escritório (editar segue a regra da aprovação).
    # Trava primeiro a linha do item (UPDATE + FOR UPDATE, até o commit) e só
    # depois mexe na ligação: nada da ligação está sujo aqui, então o autoflush
    # do UPDATE não a grava antes, e a ordem fica item → ligação, a mesma do
    # salvar (``marcar_pedido``). Na ordem inversa os dois podiam se travar.
    with db.session.no_autoflush:
        PromptLibraryItem.query.filter_by(id=item_id).update({'owner_id': None}, synchronize_session=False)
        atual = (db.session.query(PromptLibraryItem.versao).filter(PromptLibraryItem.id == item_id)
                 .with_for_update().scalar())
    link.pasta = pasta
    link.arquivos_json = arquivos_publicados
    link.commit_sha = sha
    link.frontmatter_bruto = fmt.separar_skill_md(skill_md)[0]
    link.versao_publicada = versao_enviada
    link.estado, link.mensagem, link.sincronizado_em = 'ok', None, _agora()
    if atual == versao_enviada:
        _decidir(link, admin, 'nenhum')
    else:
        # Edição salva durante a publicação: não foi revista, o cron não a envia.
        _abrir_pedido(link, _ultimo_editor(law_firm_id, item_id))
    db.session.commit()
    return 'ok'


def _publicar_nova(item, admin, cfg: Config, versao_aprovada: int | None = None) -> str:
    """Cria a pasta da skill no GitHub (pedido aprovado ou publicação direta do admin).

    Não deu (GitHub fora, trava ocupada, CPF no texto): a linha fica sem pasta,
    em ``erro`` com o motivo, e o pedido continua aguardando para aprovar de novo.
    Pasta já existente no GitHub: ``ErroBiblioteca``, nada é enviado.
    """
    _exigir_skill_do_escritorio(item)
    pasta = fmt.slug_para_pasta(item.slug)
    ligacao = link(item)
    outra = (PromptLibraryGithub.query
             .filter(PromptLibraryGithub.law_firm_id == item.law_firm_id, PromptLibraryGithub.pasta == pasta)
             .first())
    if outra is not None and (ligacao is None or outra.id != ligacao.id):
        raise svc.ErroBiblioteca(f'A pasta "{pasta}" já é de outra skill do Claude do escritório.')
    linha_nova = ligacao is None
    if linha_nova:
        ligacao = PromptLibraryGithub(law_firm_id=item.law_firm_id, item_id=item.id, estado='ok',
                                      pedido_estado='nenhum')
        db.session.add(ligacao)
    db.session.commit()  # a linha sobrevive ao rollback de uma tentativa recusada

    achados = svc.dados_pessoais(item.descricao or '', item.corpo or '',
                                 *[str(a.get('conteudo') or '') for a in svc.anexos(item)])
    if achados:
        estado = _gravar_estado(ligacao, 'erro', f'{MENSAGEM_DADOS_PESSOAIS} ({", ".join(achados[:3])})')
    else:
        try:
            estado = _executar(item, ligacao, admin, cfg, esperar=False, timeout=15,
                               tentar=lambda r, c, i, lg, a: _tentar_publicar_nova(
                                   r, c, i, lg, a, pasta, admin, versao_aprovada),
                               prazo=PRAZO_TELA)
        except EnvioRecusado:
            if linha_nova:
                db.session.delete(ligacao)
                db.session.commit()
            raise
    if ligacao.pasta is not None:
        return estado  # o pedido foi decidido no mesmo commit que ligou a pasta
    # Não publicou: fica (ou volta) na fila dos admins, com o motivo.
    motivo = _motivo_da_falha(ligacao)
    if ligacao.pedido_estado != 'aguardando':
        _abrir_pedido(ligacao, admin.id)
    return _gravar_estado(ligacao, 'erro', f'Publicação não concluída: {motivo}. Aprove de novo para tentar.')


def pedir_publicacao(item, user, versao: int | None = None) -> str:
    """"Pedir publicação no Claude do escritório" (ou "Publicar", para admin).

    Admin publica na hora e recebe o estado do envio; outro usuário abre o
    pedido (``'aguardando'``), que só grava no banco. ``versao`` é a que o
    admin tinha na tela (o formulário manda): se o item mudou depois, nada é
    publicado (``ErroBiblioteca``), como no ``aprovar``.
    """
    cfg = _config_do_item(item)
    if user.law_firm_id != item.law_firm_id:
        raise PermissionError('Item de outro escritório.')
    _exigir_skill_do_escritorio(item)
    ligacao = link(item)
    if ligacao is not None and ligacao.pasta is not None:
        raise svc.ErroBiblioteca('Esta skill já está no Claude do escritório.')
    if svc._eh_admin(user):
        if not cfg.enviar:
            raise svc.ErroBiblioteca(MENSAGEM_SO_LEITURA)
        if versao is not None:
            db.session.refresh(item)
            if versao != item.versao:
                raise svc.ErroBiblioteca(MENSAGEM_MUDOU_DEPOIS_PUBLICAR.format(versao=item.versao))
        return _publicar_nova(item, user, cfg, versao)
    if ligacao is not None and ligacao.pedido_estado == 'aguardando':
        return 'aguardando'
    if ligacao is None:
        ligacao = PromptLibraryGithub(law_firm_id=item.law_firm_id, item_id=item.id, estado='ok')
        db.session.add(ligacao)
    _abrir_pedido(ligacao, user.id)
    db.session.commit()
    return 'aguardando'


# ── decidir pedidos ──────────────────────────────────────────────────────────

def _pedido_aguardando(item):
    ligacao = link(item)
    if ligacao is None or ligacao.pedido_estado != 'aguardando':
        raise svc.ErroBiblioteca('Não há pedido aguardando aprovação para esta skill.')
    return ligacao


def aprovar(item, admin, versao: int | None = None) -> str:
    """Aprova o pedido: skill nova → cria a pasta; alteração → envia a versão pedida.

    ``versao`` é a que o admin viu na diferença (a tela sempre manda): se o item
    mudou depois, nada é enviado (``ErroBiblioteca``). Sem ``versao``, vale a
    atual. O pedido só é encerrado se o que foi ao GitHub alcança a versão atual
    do item; edição mais nova continua aguardando.
    """
    _exigir_admin(item, admin)
    cfg = _config_do_item(item)
    if not cfg.enviar:
        raise svc.ErroBiblioteca(MENSAGEM_SO_LEITURA)
    ligacao = _pedido_aguardando(item)
    db.session.refresh(item)
    if versao is not None and versao != item.versao:
        raise svc.ErroBiblioteca(MENSAGEM_MUDOU_DEPOIS.format(versao=item.versao))
    versao_aprovada, item_id, ligacao_id = item.versao, item.id, ligacao.id
    if ligacao.pasta is None:
        return _publicar_nova(item, admin, cfg, versao_aprovada)
    estado = enviar(item, admin, cfg, versao_aprovada=versao_aprovada)
    if estado == 'aguardando':  # mudou entre a conferência e o retrato do envio
        raise svc.ErroBiblioteca(MENSAGEM_MUDOU_DEPOIS.format(versao=db.session.get(
            PromptLibraryItem, item_id).versao))
    if estado != 'conflito':  # no conflito o pedido já foi encerrado como "superado"
        _resolver_pedido(item_id, ligacao_id, admin, versao_aprovada)
    return estado


def recusar(item, admin, motivo: str) -> None:
    """Recusa o pedido com motivo. Alteração de skill publicada: o item volta ao
    texto publicado numa versão nova (a recusada fica no histórico)."""
    _exigir_admin(item, admin)
    motivo = (motivo or '').strip()
    if not motivo:
        raise svc.ErroBiblioteca('Diga o motivo da recusa: quem pediu vai vê-lo.')
    ligacao = _pedido_aguardando(item)
    if ligacao.pasta is not None and ligacao.versao_publicada:
        publicada = (PromptLibraryVersion.query
                     .filter_by(law_firm_id=item.law_firm_id, item_id=item.id, versao=ligacao.versao_publicada)
                     .first())
        if publicada is not None and (
                publicada.titulo != item.titulo or (publicada.descricao or None) != (item.descricao or None)
                or publicada.corpo != item.corpo or svc.anexos(publicada) != svc.anexos(item)):
            item.titulo, item.descricao, item.corpo = publicada.titulo, publicada.descricao, publicada.corpo
            item.anexos_json = publicada.anexos_json
            item.versao = (item.versao or 1) + 1
            item.updated_at = _agora()
            svc._gravar_versao(item, admin.id, nota=f'Pedido recusado: {motivo}')
            # O texto é o que está no GitHub: nada a enviar, nada a dar como conflito.
            ligacao.versao_publicada = item.versao
    _decidir(ligacao, admin, 'recusado', motivo[:1000])
    db.session.commit()


# ── tirar do Claude do escritório ────────────────────────────────────────────

def _tentar_remover(repo, cfg: Config, item, link, autor: tuple[str, str]) -> str:
    """Remove a pasta inteira (scripts e binários inclusive) e sobe o PATCH do plugin."""
    base = f'{cfg.pasta}/{link.pasta}'
    head = repo.atualizar()
    arquivos = repo.arquivos(head, base)
    if not arquivos:
        return 'ok'  # já não está no GitHub
    _commitar(repo, cfg, head, {f'{base}/{c}': None for c in arquivos}, f'remove {link.pasta}', autor,
              skill_nova=False)
    return 'ok'


def _despublicar(item, admin) -> tuple[str, str | None]:
    _exigir_admin(item, admin)
    ligacao = link(item)
    if ligacao is None:
        return 'ok', None
    if ligacao.pasta is None:
        # Pedido de skill nova: nada no GitHub, só encerra o pedido.
        db.session.delete(ligacao)
        db.session.commit()
        return 'ok', None
    cfg = _config_do_item(item)
    if not cfg.enviar:
        raise svc.ErroBiblioteca(MENSAGEM_SO_LEITURA)
    antes = (ligacao.estado, ligacao.mensagem)
    estado = _executar(item, ligacao, admin, cfg, esperar=False, timeout=15, tentar=_tentar_remover,
                       prazo=PRAZO_TELA)
    if estado == 'ok':
        db.session.delete(ligacao)
        db.session.commit()
        return 'ok', None
    # Não removeu: a skill continua no Claude e a linha volta ao estado de antes
    # (a remoção não é retomada pelo cron).
    motivo = _motivo_da_falha(ligacao)
    ligacao.estado, ligacao.mensagem = antes
    db.session.commit()
    return estado, motivo


def despublicar(item, admin) -> str:
    """Remove a pasta da skill do GitHub e apaga a linha de sincronização.

    Devolve ``'ok'`` ou o estado da falha (a linha fica como estava).
    """
    return _despublicar(item, admin)[0]


def despublicar_ou_erro(item, user) -> None:
    """Para arquivar e tornar pessoal: sem a pasta removida, nada acontece com o item."""
    estado, motivo = _despublicar(item, user)
    if estado != 'ok':
        raise svc.ErroBiblioteca(f'A skill continua no Claude do escritório: {motivo}.')


# ── gancho do salvar ─────────────────────────────────────────────────────────

def depois_de_salvar(item, user, versao: int | None = None) -> str | None:
    """Chamado por ``prompt_library_service.editar`` depois do ``commit``.

    Item sincronizado: admin → envia a ``versao`` que salvou (e encerra o
    pedido aguardando se nada mais novo ficou sem revisão); outro usuário → o
    pedido já foi marcado no próprio salvar (``marcar_pedido``) e aqui só se
    devolve ``'aguardando'``. Item não sincronizado ou recurso desligado →
    ``None``. Nunca levanta: o item já está salvo.
    """
    cfg = configuracao()
    ligacao = _ligacao_para_envio(item, cfg)
    if ligacao is None:
        return None
    if not svc._eh_admin(user):
        return 'aguardando' if ligacao.pedido_estado == 'aguardando' else None
    versao_aprovada = versao if versao is not None else item.versao
    if (versao_aprovada or 0) <= (ligacao.versao_publicada or 0) and ligacao.estado == 'ok':
        return 'ok'  # nada novo a publicar
    item_id, ligacao_id = item.id, ligacao.id
    try:
        estado = enviar(item, user, cfg, versao_aprovada=versao_aprovada)
    except Exception as e:  # o salvar já foi gravado: nunca vira erro da tela
        logger.exception('skills github: envio de %s falhou depois de salvar', ligacao.pasta)
        db.session.rollback()
        ligacao = link(item)
        if ligacao is None or ligacao.pasta is None:
            return None
        return _pendente(ligacao, f'erro inesperado: {type(e).__name__}')
    if estado not in ('aguardando', 'conflito', 'desligado'):
        _resolver_pedido(item_id, ligacao_id, user, versao_aprovada)
    return estado


# ── arquivos só leitura (scripts e modelos) ──────────────────────────────────
# Não vão para o banco: saem da cópia do repositório, no commit sincronizado.

MENSAGEM_SEM_COPIA = 'A cópia do repositório não está disponível neste momento.'


def _contexto_da_skill(item):
    """``(cfg, ligacao)`` de uma skill sincronizada; senão ``ErroBiblioteca``."""
    ligacao = link(item)
    if ligacao is None or ligacao.pasta is None or not ligacao.commit_sha:
        raise svc.ErroBiblioteca('Esta skill não está sincronizada com o GitHub.')
    return _config_do_item(item), ligacao


def _ler_do_commit(cfg: Config, commit: str, caminho: str) -> bytes:
    try:
        return _repositorio(cfg).ler(commit, caminho)
    except (ErroGit, OSError) as e:
        logger.warning('skills github: leitura de %s em %s falhou: %s', caminho, commit, e)
        raise svc.ErroBiblioteca(MENSAGEM_SEM_COPIA) from e


def _editavel_pelo_nome(caminho: str, anexos_do_item: set[str]) -> bool:
    """Sem ler o arquivo: o trazer já pôs como anexo todo arquivo editável da
    pasta (texto e fora das extensões de script). Script com o nome de um anexo
    continua só leitura."""
    if caminho == 'SKILL.md':
        return True
    nome = caminho.rsplit('/', 1)[-1]
    ponto = nome.rfind('.')
    if ponto > 0 and nome[ponto:].lower() in fmt.EXTENSOES_SCRIPT:
        return False
    return caminho in anexos_do_item


def arquivos_da_skill(item) -> list[dict]:
    """Todos os arquivos da skill no commit sincronizado, por caminho (cópia local, sem rede).

    Tamanho pelo ``ls-tree -l`` e editável pelo nome: listar não lê nenhum
    arquivo (o ``.docx`` de 610 KB inclusive).
    """
    cfg, ligacao = _contexto_da_skill(item)
    base = f'{cfg.pasta}/{ligacao.pasta}'
    try:
        tamanhos = _repositorio(cfg).arquivos_com_tamanho(ligacao.commit_sha, base)
    except (ErroGit, OSError) as e:
        logger.warning('skills github: listagem de %s em %s falhou: %s', base, ligacao.commit_sha, e)
        raise svc.ErroBiblioteca(MENSAGEM_SEM_COPIA) from e
    anexos_do_item = {a['nome'] for a in svc.anexos(item)}
    return [{'caminho': caminho, 'editavel': _editavel_pelo_nome(caminho, anexos_do_item),
             'tamanho': tamanhos.get(caminho, (None, 0))[1]}
            for caminho in sorted(_mapa(ligacao.arquivos_json))]


def ler_arquivo(item, caminho: str) -> bytes:
    """Conteúdo de um arquivo da skill no commit sincronizado.

    Só vale caminho que é chave de ``arquivos_json``: nada é montado a partir do
    que a pessoa digitou.
    """
    cfg, ligacao = _contexto_da_skill(item)
    if caminho not in _mapa(ligacao.arquivos_json):
        raise svc.ErroBiblioteca('Arquivo não encontrado nesta skill.')
    return _ler_do_commit(cfg, ligacao.commit_sha, f'{cfg.pasta}/{ligacao.pasta}/{caminho}')


def zip_da_skill(item) -> tuple[str, bytes]:
    """A pasta inteira da skill no commit sincronizado (scripts e modelos inclusos)."""
    cfg, ligacao = _contexto_da_skill(item)
    try:
        conteudo = _repositorio(cfg).zip_da_pasta(ligacao.commit_sha, f'{cfg.pasta}/{ligacao.pasta}', ligacao.pasta)
    except (ErroGit, OSError) as e:
        logger.warning('skills github: zip de %s falhou: %s', ligacao.pasta, e)
        raise svc.ErroBiblioteca(MENSAGEM_SEM_COPIA) from e
    return f'{ligacao.pasta}.zip', conteudo


def _commit_da_versao(item, versao: int) -> str | None:
    """Commit da versão; sem ele, o da mais recente anterior que tenha."""
    v = (PromptLibraryVersion.query
         .filter(PromptLibraryVersion.item_id == item.id, PromptLibraryVersion.versao <= versao,
                 PromptLibraryVersion.github_commit_sha.isnot(None))
         .order_by(PromptLibraryVersion.versao.desc()).first())
    return v.github_commit_sha if v else None


def script_diferente(item, versao: int) -> bool:
    """O texto da versão é de um commit cujos arquivos não editáveis diferem dos atuais."""
    try:
        cfg, ligacao = _contexto_da_skill(item)
    except svc.ErroBiblioteca:
        return False
    commit = _commit_da_versao(item, versao)
    if not commit or commit == ligacao.commit_sha:
        return False
    base = f'{cfg.pasta}/{ligacao.pasta}'
    try:
        repo = _repositorio(cfg)
        antes = repo.arquivos(commit, base)
        atuais = repo.arquivos(ligacao.commit_sha, base)
        for caminho in set(antes) | set(atuais):
            if antes.get(caminho) == atuais.get(caminho):
                continue
            conteudo = repo.ler(ligacao.commit_sha if caminho in atuais else commit, f'{base}/{caminho}')
            if not fmt.eh_editavel(caminho, conteudo):
                return True
    except (ErroGit, OSError):
        return False
    return False


# ── tela ─────────────────────────────────────────────────────────────────────
# O que a Biblioteca mostra de uma skill: selo, estado, pedido e ações. Com o
# recurso desligado (ou ligado para outro escritório) tudo devolve ``None`` sem
# ir ao banco nem ao ``git``: a tela não mostra nada do GitHub.

TELA_OK = 'No Claude do escritório'
TELA_PENDENTE = 'Enviando ao GitHub…'
TELA_DESLIGADO = 'Publicação desligada neste ambiente'
TELA_AGUARDANDO = 'Aguardando aprovação de um administrador'
TELA_RECUSADO = 'Pedido recusado: {motivo}'
TELA_SUPERADO = 'Pedido encerrado: a skill mudou no GitHub (a versão pedida ficou no histórico)'
TELA_FALHA = 'Não enviado ao GitHub.'
TELA_SEM_DIFERENCA = 'Sem diferença de texto em relação à versão publicada.'

# git@github-skills:advrodriguez/skills-intellexia.git, ssh://…/dono/repo.git, https://github.com/dono/repo
_REMOTO_GITHUB = re.compile(
    r'^(?:[\w.-]+@[\w.-]+:|(?:ssh|https?|git)://(?:[^@/]+@)?[^/]+/)([\w.-]+)/([\w.-]+?)(?:\.git)?/?$')

_SEM = object()


def url_github(cfg: Config, pasta: str | None) -> str | None:
    """Página da pasta no GitHub, derivada do remoto (o ``host`` do ssh pode ser um apelido)."""
    m = _REMOTO_GITHUB.match(cfg.remote or '')
    if not m or not pasta:
        return None
    caminho = quote(f'{cfg.branch}/{cfg.pasta}/{pasta}', safe='/')
    return f'https://github.com/{m.group(1)}/{m.group(2)}/tree/{caminho}'


def mensagem_do_estado(ligacao) -> str | None:
    """A frase do estado do envio, como a tela mostra."""
    if ligacao is None:
        return None
    if ligacao.pasta is None:
        # Pedido de skill nova: só a falha da última tentativa de publicar.
        return ligacao.mensagem if ligacao.estado == 'erro' else None
    if ligacao.estado == 'pendente':
        return TELA_PENDENTE
    if ligacao.estado == 'desligado':
        return TELA_DESLIGADO
    if ligacao.estado in ('conflito', 'erro'):
        return ligacao.mensagem or TELA_FALHA
    return TELA_OK


def mensagem_do_pedido(ligacao) -> str | None:
    pedido = ligacao.pedido_estado if ligacao is not None else None
    if pedido == 'aguardando':
        return TELA_AGUARDANDO
    if pedido == 'recusado':
        return TELA_RECUSADO.format(motivo=ligacao.motivo_recusa or '—')
    if pedido == 'superado':
        return TELA_SUPERADO
    return None


def contexto_da_lista(law_firm_id: int) -> dict:
    """Configuração e linhas de sincronização lidas uma vez para a listagem inteira."""
    cfg = configuracao()
    if cfg is None or cfg.law_firm_id != law_firm_id:
        return {'cfg': None, 'ligacoes': {}, 'sincronizados': set()}
    ligacoes = ligacoes_do_escritorio(law_firm_id)
    return {'cfg': cfg, 'ligacoes': ligacoes,
            'sincronizados': {i for i, lg in ligacoes.items() if lg.pasta is not None}}


def _so_no_github(item, ligacao) -> list[str]:
    anexos_do_item = {a['nome'] for a in svc.anexos(item)}
    return [c for c in sorted(_mapa(ligacao.arquivos_json)) if not _editavel_pelo_nome(c, anexos_do_item)]


def resumo_para_tela(item, user, ligacao=_SEM, cfg=_SEM, com_arquivos: bool = False) -> dict | None:
    """O bloco "Claude do escritório" do card e do editor; ``None`` quando não há o que mostrar.

    Na listagem, ``ligacao`` e ``cfg`` vêm de ``contexto_da_lista`` (sem
    consulta por card). ``com_arquivos`` lista os arquivos da pasta pelo ``git``
    — só o editor pede.
    """
    if cfg is _SEM:
        cfg = configuracao()
    if cfg is None or item is None or item.law_firm_id != cfg.law_firm_id:
        return None
    if ligacao is _SEM:
        ligacao = link(item)
    skill_do_escritorio = (item.tipo == 'skill' and item.visibilidade == 'escritorio'
                           and item.arquivado_em is None)
    if ligacao is None and not skill_do_escritorio:
        return None
    sincronizada = skill_do_escritorio and ligacao is not None and ligacao.pasta is not None
    eh_admin = svc._eh_admin(user) and user.law_firm_id == item.law_firm_id
    pedido = (ligacao.pedido_estado if ligacao is not None else None) or 'nenhum'
    arquivos, erro_arquivos = None, None
    if com_arquivos and sincronizada:
        try:
            arquivos = arquivos_da_skill(item)
        except svc.ErroBiblioteca as e:
            arquivos, erro_arquivos = [], str(e)
    return {
        'sincronizada': sincronizada,
        'estado': ligacao.estado if ligacao is not None else None,
        'mensagem': mensagem_do_estado(ligacao),
        'detalhe': ligacao.mensagem if ligacao is not None else None,
        'sincronizado_em': ligacao.sincronizado_em if ligacao is not None else None,
        'pedido_estado': pedido,
        'mensagem_pedido': mensagem_do_pedido(ligacao),
        'motivo_recusa': ligacao.motivo_recusa if ligacao is not None else None,
        'versao_publicada': ligacao.versao_publicada if ligacao is not None else None,
        'versao_atual': item.versao or 1,
        'pasta': ligacao.pasta if ligacao is not None else None,
        'url_github': url_github(cfg, ligacao.pasta) if sincronizada else None,
        # Scripts e modelos que só existem no GitHub (pelo ``arquivos_json``, sem git):
        # a confirmação de arquivar ou tornar pessoal diz que vão embora junto.
        'so_no_github': _so_no_github(item, ligacao) if sincronizada else [],
        'arquivos': arquivos,
        'erro_arquivos': erro_arquivos,
        'eh_admin': eh_admin,
        'pode_aprovar': eh_admin and pedido == 'aguardando' and cfg.enviar,
        # Admin publica direto (só no ambiente que envia); os outros pedem.
        'pode_publicar': (skill_do_escritorio and not sincronizada and pedido != 'aguardando'
                          and (cfg.enviar or not eh_admin)),
        'pode_despublicar': eh_admin and sincronizada and cfg.enviar,
        'publicacao_ligada': cfg.enviar,
    }


def _textos_da_skill(descricao, corpo, anexos: list[dict]) -> dict[str, str]:
    textos = {'SKILL.md': f'description: {descricao or ""}\n\n{corpo or ""}'}
    for a in anexos:
        textos[a['nome']] = str(a.get('conteudo') or '')
    return textos


DIFERENCA_MAX_LINHAS = 2000
DIFERENCA_MAX_BYTES = 200_000
TELA_DIFERENCA_CORTADA = ('… diferença cortada: mostradas as primeiras {linhas} linhas. '
                          'Baixe a skill ou veja as versões para conferir o resto.')


def diferenca_do_pedido(item) -> str:
    """``diff`` unificado entre o que está publicado (``SKILL.md`` + anexos da
    ``versao_publicada``) e o texto atual do item; skill nova compara com nada.

    Limitado a ``DIFERENCA_MAX_LINHAS`` linhas e ``DIFERENCA_MAX_BYTES`` bytes
    (corpo de 200 mil caracteres e anexos somando 1 milhão): passou disso, o
    resto é cortado com um aviso no fim.
    """
    ligacao = link(item)
    antes: dict[str, str] = {}
    if ligacao is not None and ligacao.pasta is not None and ligacao.versao_publicada:
        publicada = (PromptLibraryVersion.query
                     .filter_by(law_firm_id=item.law_firm_id, item_id=item.id, versao=ligacao.versao_publicada)
                     .first())
        if publicada is not None:
            antes = _textos_da_skill(publicada.descricao, publicada.corpo, svc.anexos(publicada))
    depois = _textos_da_skill(item.descricao, item.corpo, svc.anexos(item))
    saida, n_linhas, n_bytes = [], 0, 0
    for nome in sorted(set(antes) | set(depois), key=lambda n: (n != 'SKILL.md', n)):
        a, d = antes.get(nome), depois.get(nome)
        if a == d:
            continue
        linhas = difflib.unified_diff((a or '').splitlines(keepends=True), (d or '').splitlines(keepends=True),
                                      fromfile=f'a/{nome}' if a is not None else '/dev/null',
                                      tofile=f'b/{nome}' if d is not None else '/dev/null')
        for linha in linhas:
            linha = linha if linha.endswith('\n') else linha + '\n'
            tamanho = len(linha.encode('utf-8'))
            if n_linhas >= DIFERENCA_MAX_LINHAS or n_bytes + tamanho > DIFERENCA_MAX_BYTES:
                saida.append(TELA_DIFERENCA_CORTADA.format(linhas=n_linhas) + '\n')
                return ''.join(saida)
            saida.append(linha)
            n_linhas += 1
            n_bytes += tamanho
    return ''.join(saida) or TELA_SEM_DIFERENCA


def aviso_do_salvar(item) -> tuple[str, str] | None:
    """``(mensagem, categoria do flash)`` do envio feito pelo salvar (``item._estado_github``).

    Nunca alarma: o item já está salvo na Biblioteca; só conflito e erro saem
    como aviso, com a mensagem gravada na linha.
    """
    estado = getattr(item, '_estado_github', None)
    if estado == 'aguardando':
        return TELA_AGUARDANDO, 'info'
    if estado == 'ok':
        return TELA_OK, 'info'
    if estado == 'pendente':
        return TELA_PENDENTE, 'info'
    if estado == 'desligado':
        return TELA_DESLIGADO, 'info'
    if estado in ('conflito', 'erro'):
        ligacao = link(item)
        return ((ligacao.mensagem if ligacao is not None else None) or TELA_FALHA), 'warning'
    return None


TIMEOUT_TELA = 15


def sincronizar_agora(cfg: Config | None = None, timeout: int = TIMEOUT_TELA) -> dict:
    """"Sincronizar agora" da tela: só traz do GitHub (``git`` com 15 s), com a
    trava e sem esperar por outra sincronização (``TravaOcupada``).

    Não reenvia os pendentes: vários ``push`` seguidos passariam do tempo da
    requisição, e o worker morto entre o ``push`` e o banco deixaria a linha
    errada. Eles ficam para o cron; ``resumo['pendentes']`` diz quantos.
    """
    cfg = cfg or configuracao()
    if cfg is None:
        raise svc.ErroBiblioteca(MENSAGEM_RECURSO_DESLIGADO)
    with trava(cfg, esperar=False):
        resumo = trazer(cfg, timeout=timeout)
    resumo['pendentes'] = envios_pendentes(cfg.law_firm_id) if cfg.enviar else 0
    return resumo


def rodada_completa(cfg: Config | None = None, esperar: bool = True, timeout: int = 60,
                    so_trazer: bool = False) -> dict:
    """A rodada do cron: trazer + reenviar pendentes, tudo dentro da trava
    (``so_trazer``: só o trazer). Trava ocupada sem ``esperar``: ``TravaOcupada``."""
    cfg = cfg or configuracao()
    if cfg is None:
        raise svc.ErroBiblioteca(MENSAGEM_RECURSO_DESLIGADO)
    with trava(cfg, esperar=esperar):
        resumo = trazer(cfg, timeout=timeout)
        if not so_trazer:
            resumo.update(enviar_pendentes(cfg, esperar=esperar, timeout=timeout))
    return resumo
