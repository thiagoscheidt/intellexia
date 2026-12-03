#!/usr/bin/env python3
"""
Skills do escritório sincronizadas com o GitHub: formato, git, sincronização.

    uv run python tests/test_skills_github.py
"""

import io
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

sys.path.insert(0, str(Path(__file__).resolve().parent))

import skills_github_fixtures as fx
from app.services import skills_github_formato as fmt
from app.services import skills_git_client as gc

_falhas = []


def check(nome, condicao, detalhe=''):
    print(f"{'✅' if condicao else '❌'} {nome}" + (f' — {detalhe}' if detalhe and not condicao else ''))
    if not condicao:
        _falhas.append(nome)


def _levanta(exc, fn, *args):
    try:
        fn(*args)
    except exc:
        return True
    except Exception:
        return False
    return False


def test_formato():
    print('\n== Formato da skill ==')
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


def test_git_client(tmp):
    print('\n== Cliente git ==')
    remoto = fx.criar_remoto(tmp)
    repo = gc.RepositorioSkills(str(remoto), 'main', tmp / 'copia.git', timeout=30)
    head = repo.atualizar()
    esperado = subprocess.run(['git', '-C', str(remoto), 'rev-parse', 'main'], capture_output=True, text=True).stdout.strip()
    check('atualizar devolve o sha do remoto', head == esperado)
    check('head sem rede', repo.head() == head)
    pasta = fx.RAIZ + '/organizacao-da-inicial'
    arqs = repo.arquivos(head, pasta)
    check('arquivos relativos ao prefixo', {'SKILL.md', 'scripts/grifo.py', 'teses/trajeto.md'} <= set(arqs), str(arqs))
    check('ler devolve os bytes', repo.ler(head, pasta + '/scripts/grifo.py') == fx.GRIFO)
    check('ultimo autor', repo.ultimo_autor(head, pasta) == fx.AUTOR_PADRAO)
    zb = zipfile.ZipFile(io.BytesIO(repo.zip_da_pasta(head, pasta, 'organizacao-da-inicial'))).namelist()
    check('zip da pasta', 'organizacao-da-inicial/scripts/grifo.py' in zb, str(zb))

    n0 = fx.contar_commits(remoto)
    fap = fx.RAIZ + '/fap-juris/SKILL.md'
    novo = repo.enviar(head, {fap: b'novo'}, 'msg', ('Ana', 'ana@x'))
    check('enviar soma 1 commit', fx.contar_commits(remoto) == n0 + 1)
    check('conteudo enviado', fx.ler_remoto(remoto, fap) == b'novo')
    autor = subprocess.run(['git', '-C', str(remoto), 'log', '-1', '--format=%an|%ae|%cn'], capture_output=True, text=True).stdout.strip()
    check('autor do commit', autor == 'Ana|ana@x|Ana', autor)
    check('ref remota atualizada', repo.head() == novo)

    novo2 = repo.enviar(novo, {pasta + '/teses/trajeto.md': b'outra'}, 'm2', ('Ana', 'ana@x'))
    modo = subprocess.run(['git', '--git-dir', str(remoto), 'ls-tree', 'main', pasta + '/scripts/grifo.py'], capture_output=True, text=True).stdout
    check('modo 100755 mantido', modo.startswith('100755'), modo)
    novo3 = repo.enviar(novo2, {pasta + '/teses/trajeto.md': None}, 'm3', ('Ana', 'ana@x'))
    check('remoção apaga o arquivo', fx.ler_remoto(remoto, pasta + '/teses/trajeto.md') is None)

    fx.commit_externo(remoto, {'README.md': b'mudou\n'}, 'externo')
    antes = fx.contar_commits(remoto)
    check('push sobre base velha é recusado', _levanta(gc.PushRecusado, repo.enviar, novo3, {fap: b'x'}, 'm', ('Ana', 'ana@x')))
    check('remoto não mudou', fx.contar_commits(remoto) == antes and fx.ler_remoto(remoto, fap) == b'novo')

    ruim = gc.RepositorioSkills(str(tmp / 'nao-existe.git'), 'main', tmp / 'copia2.git', timeout=30)
    check('remoto inexistente é SemAcesso', _levanta(gc.SemAcesso, ruim.atualizar))


def test_git_robustez(tmp):
    print('\n== Cliente git: tempo-limite e classificação ==')
    import os
    import time
    falso = tmp / 'ssh_falso.sh'
    falso.write_text('#!/bin/sh\nsleep 30\n')
    falso.chmod(0o755)
    anterior = os.environ.get('GIT_SSH_COMMAND')
    os.environ['GIT_SSH_COMMAND'] = str(falso)
    try:
        repo = gc.RepositorioSkills('ssh://git@exemplo.invalido/x.git', 'main', tmp / 'copia3.git', timeout=2)
        t0 = time.time()
        levantou = _levanta(gc.ErroGit, repo.atualizar)
        dt = time.time() - t0
        check('tempo-limite vira ErroGit sem travar', levantou and dt < 6, f'{dt:.1f}s')
    finally:
        if anterior is None:
            os.environ.pop('GIT_SSH_COMMAND', None)
        else:
            os.environ['GIT_SSH_COMMAND'] = anterior
    c = gc.classificar_erro
    check('non-fast-forward é PushRecusado', c('! [rejected] a -> main (non-fast-forward)') is gc.PushRecusado)
    check('fetch first é PushRecusado', c('! [rejected] a -> main (fetch first)') is gc.PushRecusado)
    check('hook recusando não é PushRecusado', c('! [remote rejected] main -> main (protected branch hook declined)') is gc.ErroGit)
    check('403 de permissão é SemAcesso', c('remote: Permission to x/y.git denied to z') is gc.SemAcesso)
    check('HTTP 403 é SemAcesso', c('The requested URL returned error: 403') is gc.SemAcesso)
    check('publickey é SemAcesso', c('git@github.com: Permission denied (publickey).') is gc.SemAcesso)


def main():
    test_formato()
    tmp = Path(tempfile.mkdtemp(prefix='skills_git_'))
    try:
        test_git_client(tmp)
        test_git_robustez(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if _falhas:
        print(f'\n{len(_falhas)} falha(s): ' + '; '.join(_falhas))
        sys.exit(1)
    print('\nTudo certo.')


if __name__ == '__main__':
    main()
