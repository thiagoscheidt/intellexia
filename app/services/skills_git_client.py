"""Cliente git das skills do escritório: cópia bare local + plumbing.

Puro (sem Flask, sem banco). Todo acesso ao GitHub passa por aqui. Nunca usa
force push, nunca pergunta senha e nunca depende da configuração global do git.
"""

import os
import subprocess
import tempfile
from pathlib import Path

MODO_PADRAO = '100644'
_SEM_ACESSO = (
    'does not appear to be a git repository',
    'could not read from remote repository',
    'repository not found',
    'permission denied (publickey)',
    'authentication failed',
)
_RECUSADO = ('rejected', 'non-fast-forward', 'fetch first')


class ErroGit(Exception):
    """Falha ao falar com o git ou com o GitHub."""


class PushRecusado(ErroGit):
    """O branch andou no remoto desde a base usada."""


class SemAcesso(ErroGit):
    """Remoto inexistente ou chave sem permissão."""


def _resumo(stderr: bytes) -> str:
    texto = (stderr or b'').decode('utf-8', errors='replace').strip()
    return texto[:500]


class RepositorioSkills:
    def __init__(self, remote: str, branch: str, local: Path, timeout: int = 60):
        self.remote = remote
        self.branch = branch
        self.local = Path(local)
        self.timeout = timeout

    # -- execução ---------------------------------------------------------
    def _git(self, *args, env=None, entrada=None) -> bytes:
        e = dict(os.environ, GIT_TERMINAL_PROMPT='0')
        e.update(env or {})
        try:
            r = subprocess.run(['git', '--git-dir', str(self.local), *args],
                               capture_output=True, timeout=self.timeout, env=e, input=entrada)
        except subprocess.TimeoutExpired:
            raise ErroGit(f'o GitHub não respondeu em {self.timeout} s') from None
        if r.returncode != 0:
            msg = _resumo(r.stderr)
            baixa = msg.lower()
            if any(t in baixa for t in _SEM_ACESSO):
                raise SemAcesso(msg)
            if any(t in baixa for t in _RECUSADO):
                raise PushRecusado(msg)
            raise ErroGit(msg or f'git {args[0]} falhou')
        return r.stdout

    def _ref(self) -> str:
        return f'refs/remotes/origin/{self.branch}'

    # -- leitura ----------------------------------------------------------
    def atualizar(self) -> str:
        if not self.local.exists():
            self.local.parent.mkdir(parents=True, exist_ok=True)
            try:
                subprocess.run(['git', 'init', '-q', '--bare', str(self.local)],
                               capture_output=True, timeout=self.timeout, check=True)
            except subprocess.TimeoutExpired:
                raise ErroGit(f'o GitHub não respondeu em {self.timeout} s') from None
            except subprocess.CalledProcessError as e:
                raise ErroGit(_resumo(e.stderr)) from None
            self._git('remote', 'add', 'origin', self.remote)
        self._git('fetch', '-q', 'origin', f'+refs/heads/{self.branch}:{self._ref()}')
        return self.head()

    def head(self) -> str:
        return self._git('rev-parse', self._ref()).decode().strip()

    def arquivos(self, commit: str, prefixo: str) -> dict:
        prefixo = prefixo.strip('/')
        saida = self._git('ls-tree', '-r', '-z', commit, '--', prefixo + '/')
        achados = {}
        for linha in saida.split(b'\0'):
            if not linha:
                continue
            meta, caminho = linha.split(b'\t', 1)
            sha = meta.split()[2].decode()
            rel = caminho.decode('utf-8')[len(prefixo) + 1:]
            achados[rel] = sha
        return achados

    def ler(self, commit: str, caminho: str) -> bytes:
        return self._git('cat-file', 'blob', f'{commit}:{caminho}')

    def ultimo_autor(self, commit: str, caminho: str):
        saida = self._git('log', '-1', '--format=%an%x00%ae', commit, '--', caminho)
        nome, _, email = saida.decode('utf-8').strip().partition('\0')
        return nome, email

    def zip_da_pasta(self, commit: str, prefixo: str, raiz_no_zip: str) -> bytes:
        return self._git('archive', '--format=zip', f'--prefix={raiz_no_zip}/',
                         f'{commit}:{prefixo.strip("/")}')

    # -- escrita ----------------------------------------------------------
    def _modos(self, base: str) -> dict:
        modos = {}
        for linha in self._git('ls-tree', '-r', '-z', base).split(b'\0'):
            if linha:
                meta, caminho = linha.split(b'\t', 1)
                modos[caminho.decode('utf-8')] = meta.split()[0].decode()
        return modos

    def enviar(self, base: str, mudancas: dict, mensagem: str, autor) -> str:
        nome, email = autor
        with tempfile.TemporaryDirectory(prefix='skills_idx_') as tmp:
            idx = {'GIT_INDEX_FILE': os.path.join(tmp, 'index')}
            self._git('read-tree', base, env=idx)
            modos = self._modos(base)
            for caminho, conteudo in mudancas.items():
                if conteudo is None:
                    # --force-remove exige árvore de trabalho; modo 0 no index-info remove da cópia bare
                    self._git('update-index', '--index-info', env=idx,
                              entrada=f'0 {"0" * 40}\t{caminho}\n'.encode('utf-8'))
                    continue
                sha = self._git('hash-object', '-w', '--stdin', entrada=conteudo).decode().strip()
                modo = modos.get(caminho, MODO_PADRAO)
                self._git('update-index', '--add', '--cacheinfo', f'{modo},{sha},{caminho}', env=idx)
            arvore = self._git('write-tree', env=idx).decode().strip()
        ident = {'GIT_AUTHOR_NAME': nome, 'GIT_AUTHOR_EMAIL': email,
                 'GIT_COMMITTER_NAME': nome, 'GIT_COMMITTER_EMAIL': email}
        sha = self._git('commit-tree', arvore, '-p', base, '-m', mensagem, env=ident).decode().strip()
        self._git('push', '-q', 'origin', f'{sha}:refs/heads/{self.branch}')
        self._git('update-ref', self._ref(), sha)
        return sha
