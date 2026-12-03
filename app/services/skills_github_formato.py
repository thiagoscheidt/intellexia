"""Formato das skills do Claude (pasta com ``SKILL.md``) — funções puras.

Sem Flask, sem banco, sem relógio (a data entra por parâmetro). O sincronizador
com o GitHub constrói em cima destas regras: ler e remontar o ``SKILL.md`` sem
mexer num byte que a pessoa não editou, subir versões e decidir o que a
Biblioteca pode reescrever.
"""

import re
from datetime import date

import yaml

# Arquivo com uma destas extensões nunca é editável: script compartilhado
# rodaria na máquina dos colegas.
EXTENSOES_SCRIPT = {
    '.py', '.sh', '.bash', '.zsh', '.js', '.mjs', '.cjs', '.ts', '.ps1', '.bat',
    '.cmd', '.rb', '.pl', '.php', '.exe', '.dll', '.so', '.bin',
}

_FRONTMATTER = re.compile(r'\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)', re.S)
_VERSAO = re.compile(r'^Versão (\d+(?:\.\d+){1,2}) · (\d{2}/\d{2}/\d{4})', re.M)
_VERSAO_PLUGIN = re.compile(r'("version"\s*:\s*")(\d+)\.(\d+)\.(\d+)(")')


def separar_skill_md(texto: str) -> tuple[str, dict, str]:
    """``(frontmatter_bruto, meta, corpo)``; o corpo é o resto, byte a byte."""
    m = _FRONTMATTER.match(texto or '')
    if not m:
        raise ValueError('SKILL.md sem frontmatter')
    bruto = m.group(1)
    try:
        meta = yaml.safe_load(bruto)
    except yaml.YAMLError as e:
        raise ValueError(f'frontmatter inválido: {e}') from e
    if not isinstance(meta, dict):
        raise ValueError('frontmatter inválido: não é um mapa de chaves')
    return bruto, meta, texto[m.end():]


def montar_skill_md(frontmatter_bruto: str, meta_original: dict, nome: str,
                    descricao: str, corpo: str) -> str:
    """Remonta o ``SKILL.md``; só regrava o frontmatter se nome/descrição mudaram."""
    if nome == meta_original.get('name') and descricao == meta_original.get('description'):
        return '---\n' + frontmatter_bruto + '\n---\n' + corpo
    meta = dict(meta_original)
    meta['name'] = nome
    meta['description'] = descricao
    novo = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=10_000)
    return '---\n' + novo.rstrip('\n') + '\n---\n' + corpo


def eh_editavel(caminho: str, conteudo: bytes) -> bool:
    """Texto UTF-8, sem NUL e fora das extensões de script."""
    nome = caminho.rsplit('/', 1)[-1]
    ponto = nome.rfind('.')
    if ponto > 0 and nome[ponto:].lower() in EXTENSOES_SCRIPT:
        return False
    if b'\x00' in conteudo:
        return False
    try:
        conteudo.decode('utf-8')
    except UnicodeDecodeError:
        return False
    return True


def versao_da_skill(corpo: str) -> str | None:
    m = _VERSAO.search(corpo or '')
    return m.group(1) if m else None


def _proxima(versao: str) -> str:
    partes = versao.split('.')
    if len(partes) == 2:
        partes.append('1')
    else:
        partes[-1] = str(int(partes[-1]) + 1)
    return '.'.join(partes)


def subir_versao_skill(corpo: str, corpo_publicado: str, hoje: date) -> tuple[str, str | None]:
    """Sobe a versão da linha ``Versão X · data``, salvo se a pessoa já a mudou."""
    atual = versao_da_skill(corpo)
    if atual is None:
        return corpo, None
    if atual != versao_da_skill(corpo_publicado):
        return corpo, atual
    nova = _proxima(atual)
    m = _VERSAO.search(corpo)
    linha = f'Versão {nova} · {hoje.strftime("%d/%m/%Y")}'
    return corpo[:m.start()] + linha + corpo[m.end():], nova


def inserir_versao_inicial(corpo: str, hoje: date) -> str:
    """Skill sem linha de versão ganha ``Versão 0.1`` depois do 1º título (ou no topo)."""
    linha = f'Versão 0.1 · {hoje.strftime("%d/%m/%Y")}'
    m = re.search(r'^# .*$', corpo, re.M)
    if not m:
        return linha + '\n\n' + corpo
    resto = corpo[m.end():].lstrip('\n')
    return corpo[:m.end()] + '\n\n' + linha + ('\n\n' + resto if resto else '\n')


def subir_versao_plugin(plugin_json: str, skill_nova: bool) -> tuple[str, str]:
    """Troca só a string de ``version`` (PATCH; MINOR e PATCH 0 em skill nova)."""
    m = _VERSAO_PLUGIN.search(plugin_json)
    if not m:
        raise ValueError('plugin.json sem "version"')
    maior, menor, patch = int(m.group(2)), int(m.group(3)), int(m.group(4))
    if skill_nova:
        menor, patch = menor + 1, 0
    else:
        patch += 1
    nova = f'{maior}.{menor}.{patch}'
    return plugin_json[:m.start(2)] + nova + plugin_json[m.end(4):], nova


def titulo_da_skill(corpo: str, pasta: str) -> str:
    m = re.search(r'^# +(.+?)\s*$', corpo or '', re.M)
    if m:
        return m.group(1)
    return pasta.replace('-', ' ').replace('_', ' ').strip().capitalize()


def pasta_para_slug(pasta: str) -> str:
    # Import tardio: o módulo de serviço puxa os modelos do app.
    from app.services.prompt_library_service import slugify
    return slugify(pasta.replace('-', '_'))


def slug_para_pasta(slug: str) -> str:
    return slug.replace('_', '-')[:64]
