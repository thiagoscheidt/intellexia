"""Cliente git das skills do escritório: cópia bare local + plumbing.

Puro (sem Flask, sem banco). Todo acesso ao GitHub passa por aqui. Nunca usa
force push, nunca pergunta senha e nunca depende da configuração global do git.
"""

import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

MODO_PADRAO = '100644'
_SEM_ACESSO = (
    'does not appear to be a git repository',
    'could not read from remote repository',
    'repository not found',
    'permission denied (publickey)',
    'permission to',
    'authentication failed',
    'returned error: 403',
    'returned error: 401',
)
_RECUSADO = ('non-fast-forward', '(fetch first)')
# Com prazo total vencido, cada chamada ainda tem este mínimo: um comando local
# (update-ref depois do push) nunca é cortado antes de começar.
TEMPO_MINIMO = 3


class ErroGit(Exception):
    """Falha ao falar com o git ou com o GitHub."""


class PushRecusado(ErroGit):
    """O branch andou no remoto desde a base usada."""


class SemAcesso(ErroGit):
    """Remoto inexistente ou chave sem permissão."""


def _resumo(stderr: bytes) -> str:
    texto = (stderr or b'').decode('utf-8', errors='replace').strip()
    return texto[:500]


def classificar_erro(stderr: str):
    """Classe de exceção para a saída de erro do git (mensagens em inglês, LC_ALL=C)."""
    baixa = (stderr or '').lower()
    if any(t in baixa for t in _SEM_ACESSO):
        return SemAcesso
    if 'remote rejected' not in baixa and any(t in baixa for t in _RECUSADO):
        return PushRecusado
    return ErroGit


class RepositorioSkills:
    def __init__(self, remote: str, branch: str, local: Path, timeout: int = 60,
                 prazo: float | None = None):
        """``timeout``: segundos de cada chamada ao ``git``. ``prazo``: instante
        (``time.monotonic()``) em que tudo tem de ter acabado — numa requisição
        da tela, várias chamadas somadas não podem passar do tempo do gunicorn."""
        self.remote = remote
        self.branch = branch
        self.local = Path(local)
        self.timeout = timeout
        self.prazo = prazo

    def _tempo_limite(self) -> float:
        if self.prazo is None:
            return self.timeout
        return max(TEMPO_MINIMO, min(self.timeout, self.prazo - time.monotonic()))

    # -- execução ---------------------------------------------------------
    def _executar(self, cmd, env, entrada=None):
        """Roda o comando num grupo de processos próprio: no tempo-limite mata o grupo
        inteiro (ssh incluso), senão o pipe aberto por um neto travaria a leitura."""
        limite = self._tempo_limite()
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env, start_new_session=True)
        try:
            saida, erro = p.communicate(entrada, timeout=limite)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                p.communicate(timeout=5)
            except Exception:
                pass
            raise ErroGit(f'o GitHub não respondeu em {round(limite)} s') from None
        return p.returncode, saida, erro

    def _ambiente(self, extra=None) -> dict:
        e = dict(os.environ, GIT_TERMINAL_PROMPT='0', LC_ALL='C')
        if 'GIT_SSH_COMMAND' not in e:
            e['GIT_SSH_COMMAND'] = f'ssh -o BatchMode=yes -o ConnectTimeout={min(self.timeout, 15)}'
        e.update(extra or {})
        return e

    def _git(self, *args, env=None, entrada=None) -> bytes:
        rc, saida, erro = self._executar(['git', '--git-dir', str(self.local), *args],
                                         self._ambiente(env), entrada)
        if rc != 0:
            msg = _resumo(erro)
            raise classificar_erro(msg)(msg or f'git {args[0]} falhou')
        return saida

    def _ref(self) -> str:
        return f'refs/remotes/origin/{self.branch}'

    # -- leitura ----------------------------------------------------------
    def atualizar(self) -> str:
        if not self.local.exists():
            self.local.parent.mkdir(parents=True, exist_ok=True)
            rc, _, erro = self._executar(['git', 'init', '-q', '--bare', str(self.local)], self._ambiente())
            if rc != 0:
                raise ErroGit(_resumo(erro))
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

    def arquivos_com_tamanho(self, commit: str, prefixo: str) -> dict:
        """``{caminho_relativo: (blob_sha, tamanho)}`` por ``ls-tree -l``, sem ler o conteúdo."""
        prefixo = prefixo.strip('/')
        saida = self._git('ls-tree', '-r', '-l', '-z', commit, '--', prefixo + '/')
        achados = {}
        for linha in saida.split(b'\0'):
            if not linha:
                continue
            meta, caminho = linha.split(b'\t', 1)
            partes = meta.split()
            tamanho = int(partes[3]) if partes[3].isdigit() else 0  # '-' em submódulo
            achados[caminho.decode('utf-8')[len(prefixo) + 1:]] = (partes[2].decode(), tamanho)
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
