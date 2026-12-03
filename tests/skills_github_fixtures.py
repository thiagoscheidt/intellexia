"""Remoto git de mentira (pasta local) para os testes das skills no GitHub."""

import os
import subprocess
import tempfile
from pathlib import Path

SKILL_FAP_JURIS = (
    "---\nname: fap-juris\ndescription: 'Busca jurisprudência: FAP'\n---\n\n"
    "# FAP Juris\n\nVersão 1.3.1 · 26/11/2026 (x) · créditos\n\nTexto.\n"
)
PLUGIN_JSON = '{\n  "name": "intellexia",\n  "description": "x",\n  "version": "1.5.7"\n}\n'
RAIZ = 'plugins/intellexia/skills'
GRIFO = b'print("grifo")\n'
DOCX = b'PK\x03\x04\x14\x00\x00\x00docx'
PLANILHA = b'PK\x03\x04\x14\x00\x00\x00xlsx'
MODELO = 'Modelo de texto sem extensão\n'.encode()
AUTOR_PADRAO = ('Daniella', 'daniella__test_skills_github@example.com')


def _git(*args, cwd=None, env=None, entrada=None):
    e = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    e.update(env or {})
    r = subprocess.run(['git', *args], cwd=cwd, env=e, input=entrada, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f'git {args}: {r.stderr.decode(errors="replace")}')
    return r.stdout


def _escrever(base, caminho, conteudo):
    p = Path(base) / caminho
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(conteudo)
    return p


def _commitar(clone, mensagem, autor):
    _git('add', '-A', cwd=clone)
    _git('-c', f'user.name={autor[0]}', '-c', f'user.email={autor[1]}',
         'commit', '-q', '-m', mensagem, cwd=clone)


def criar_remoto(tmp: Path) -> Path:
    tmp = Path(tmp)
    remoto = tmp / 'remoto.git'
    semente = tmp / 'semente'
    _git('init', '-q', '--bare', '--initial-branch=main', str(remoto))
    _git('init', '-q', '--initial-branch=main', str(semente))
    _escrever(semente, 'README.md', b'# skills\n')
    _escrever(semente, 'plugins/intellexia/.claude-plugin/plugin.json', PLUGIN_JSON.encode())
    _escrever(semente, f'{RAIZ}/fap-juris/SKILL.md', SKILL_FAP_JURIS.encode())
    oi = f'{RAIZ}/organizacao-da-inicial'
    _escrever(semente, f'{oi}/SKILL.md',
              b"---\nname: organizacao-da-inicial\ndescription: Organiza a inicial\n---\n\n# Organizacao\n")
    grifo = _escrever(semente, f'{oi}/scripts/grifo.py', GRIFO)
    grifo.chmod(0o755)
    _escrever(semente, f'{oi}/teses/trajeto.md', 'Tese de trajeto\n'.encode())
    cr = f'{RAIZ}/criacao'
    _escrever(semente, f'{cr}/SKILL.md', b"---\nname: criacao\ndescription: Cria pecas\n---\n\n# Criacao\n")
    _escrever(semente, f'{cr}/assets/modelo.docx', DOCX)
    _escrever(semente, f'{cr}/Modelo', MODELO)
    _escrever(semente, f'{cr}/Planilha', PLANILHA)
    _commitar(semente, 'semente', AUTOR_PADRAO)
    _git('push', '-q', str(remoto), 'main', cwd=semente)
    return remoto


def commit_externo(remoto: Path, mudancas, mensagem, autor=AUTOR_PADRAO) -> str:
    """Simula a Daniella: clona, aplica, commita e dá push."""
    clone = Path(tempfile.mkdtemp(prefix='externo_', dir=Path(remoto).parent))
    _git('clone', '-q', '--branch', 'main', str(remoto), str(clone / 'c'))
    c = clone / 'c'
    for caminho, conteudo in mudancas.items():
        if conteudo is None:
            (c / caminho).unlink()
        else:
            _escrever(c, caminho, conteudo)
    _commitar(c, mensagem, autor)
    _git('push', '-q', 'origin', 'main', cwd=c)
    return _git('rev-parse', 'HEAD', cwd=c).decode().strip()


def ler_remoto(remoto: Path, caminho: str):
    try:
        return _git('--git-dir', str(remoto), 'cat-file', 'blob', f'main:{caminho}')
    except RuntimeError:
        return None


def contar_commits(remoto: Path) -> int:
    return int(_git('--git-dir', str(remoto), 'rev-list', '--count', 'main').decode().strip())
