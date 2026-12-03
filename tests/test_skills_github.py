#!/usr/bin/env python3
"""
Skills do escritório sincronizadas com o GitHub: formato, git, sincronização.

    uv run python tests/test_skills_github.py
"""

import io
import json
import os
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


# ── seção 4: trazer do GitHub (banco) ───────────────────────────────────────

CNPJ_TESTE = '00000000002233'
EMAIL_DANIELLA = 'daniella__test_skills_github@example.com'
_VARS = ('SKILLS_GIT_REMOTE', 'SKILLS_GIT_LAW_FIRM_ID', 'SKILLS_GIT_DIR', 'SKILLS_GIT_ENVIAR',
         'SKILLS_GIT_BRANCH', 'SKILLS_GIT_PATH')


def _cleanup_db():
    from app.models import (
        db, LawFirm, PromptLibraryFavorite, PromptLibraryGithub, PromptLibraryGithubControle,
        PromptLibraryItem, PromptLibraryVersion, User, UserMcpCall, UserPageVisit,
    )
    db.session.rollback()
    firm = LawFirm.query.filter_by(cnpj=CNPJ_TESTE).first()
    if not firm:
        return
    PromptLibraryGithub.query.filter_by(law_firm_id=firm.id).delete()
    PromptLibraryGithubControle.query.filter_by(law_firm_id=firm.id).delete()
    PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).delete()
    PromptLibraryFavorite.query.filter_by(law_firm_id=firm.id).delete()
    PromptLibraryItem.query.filter_by(law_firm_id=firm.id).delete()
    for u in User.query.filter_by(law_firm_id=firm.id).all():
        UserPageVisit.query.filter_by(user_id=u.id).delete()
        UserMcpCall.query.filter_by(user_id=u.id).delete()
        db.session.delete(u)
    db.session.delete(firm)
    db.session.commit()


def _setup_db():
    from app.models import db, LawFirm, User
    _cleanup_db()
    firm = LawFirm(name='Escritório Teste Skills GitHub', cnpj=CNPJ_TESTE)
    db.session.add(firm)
    db.session.flush()
    us = {}
    for papel in ('admin', 'lawyer', 'lawyer2'):
        u = User(law_firm_id=firm.id, name=f'{papel} 0', role='lawyer' if papel == 'lawyer2' else papel,
                 is_active=True, email=f'{papel}0__test_skills_github@example.com')
        u.set_password('x')
        db.session.add(u)
        us[papel] = u
    d = User(law_firm_id=firm.id, name='Daniella', role='admin', is_active=True, email=EMAIL_DANIELLA)
    d.set_password('x')
    db.session.add(d)
    us['daniella'] = d
    db.session.commit()
    return firm, us


def _ambiente(remoto, firm_id, pasta_local):
    anterior = {k: os.environ.get(k) for k in _VARS}
    for k in _VARS:
        os.environ.pop(k, None)
    os.environ.update({'SKILLS_GIT_REMOTE': str(remoto), 'SKILLS_GIT_LAW_FIRM_ID': str(firm_id),
                       'SKILLS_GIT_DIR': str(pasta_local), 'SKILLS_GIT_ENVIAR': 'false'})
    return anterior


def _restaurar_ambiente(anterior):
    for k, v in anterior.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def test_trazer(tmp, firm, us):
    print('\n== Trazer do GitHub para a Biblioteca ==')
    from app.models import db, PromptLibraryGithub, PromptLibraryItem, PromptLibraryVersion
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def ligacao(pasta):
        return PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, pasta=pasta).first()

    def n_versoes():
        return PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).count()

    # anexos com caminho relativo só para skill sincronizada
    check('anexo comum continua com basename', svc._limpar_anexos([{'nome': 'a/b.md', 'conteudo': 'x'}])[0]['nome'] == 'b.md')
    check('anexo sincronizado mantém o caminho',
          svc._limpar_anexos([{'nome': 'teses/b.md', 'conteudo': 'x'}], manter_caminho=True)[0]['nome'] == 'teses/b.md')
    check('caminho com .. é recusado',
          _levanta(svc.ErroBiblioteca, svc._limpar_anexos, [{'nome': '../b.md', 'conteudo': 'x'}], True))
    check('caminho absoluto é recusado',
          _levanta(svc.ErroBiblioteca, svc._limpar_anexos, [{'nome': '/etc/b.md', 'conteudo': 'x'}], True))

    (tmp / 'r4').mkdir()
    remoto = fx.criar_remoto(tmp / 'r4')
    anterior = _ambiente(remoto, firm.id, tmp / 'local4')
    try:
        os.environ.pop('SKILLS_GIT_REMOTE')
        check('sem remoto, recurso desligado', sgs.configuracao() is None and not sgs.ativo_para(firm.id))
        os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
        cfg = sgs.configuracao()
        check('configuração lida do ambiente', cfg is not None and cfg.law_firm_id == firm.id
              and cfg.branch == 'main' and cfg.pasta == fx.RAIZ and cfg.enviar is False
              and cfg.local == tmp / 'local4' / str(firm.id), str(cfg))
        check('ativo para o escritório configurado', sgs.ativo_para(firm.id) and not sgs.ativo_para(firm.id + 1))

        r = sgs.trazer()
        check('1ª rodada cria 3 itens', r['novas'] == 3 and not r['erros'], str(r))
        fap = item('fap_juris')
        corpo_fap = fx.SKILL_FAP_JURIS.split('---\n', 2)[2]
        check('corpo byte a byte', fap is not None and fap.corpo == corpo_fap, repr(fap.corpo if fap else None))
        check('descrição sem as aspas', fap.descricao == 'Busca jurisprudência: FAP', repr(fap.descricao))
        check('skill do escritório sem dono', fap.owner_id is None and fap.visibilidade == 'escritorio'
              and fap.tipo == 'skill' and fap.area == 'geral')
        check('título do primeiro #', fap.titulo == 'FAP Juris', fap.titulo)
        oi = item('organizacao_da_inicial')
        nomes_oi = [a['nome'] for a in svc.anexos(oi)]
        check('anexo em subpasta com caminho', nomes_oi == ['teses/trajeto.md'], str(nomes_oi))
        cr = item('criacao')
        nomes_cr = [a['nome'] for a in svc.anexos(cr)]
        check('anexo sem extensão entra; binários não', nomes_cr == ['Modelo'], str(nomes_cr))
        lfap = ligacao('fap-juris')
        check('linha ligada', lfap is not None and lfap.item_id == fap.id and lfap.estado == 'ok'
              and lfap.commit_sha == r['head'] and lfap.versao_publicada == 1 and lfap.frontmatter_bruto
              and 'scripts/grifo.py' in json.loads(ligacao('organizacao-da-inicial').arquivos_json))
        v1 = PromptLibraryVersion.query.filter_by(item_id=fap.id, versao=1).first()
        check('versão 1 com o commit e o autor', v1 is not None and v1.github_commit_sha == r['head']
              and v1.editado_por_id == us['daniella'].id and v1.nota == 'GitHub: Daniella')
        check('ids sincronizados', sgs.ids_sincronizados(firm.id) == {fap.id, oi.id, cr.id})
        check('link(item)', sgs.link(fap).pasta == 'fap-juris' and sgs.link(svc.criar(us['admin'], {
            'titulo': 'Solto', 'corpo': 'x'})) is None)

        n = n_versoes()
        r = sgs.trazer()
        check('2ª rodada sem mudança: nada novo', r['novas'] == r['atualizadas'] == r['arquivadas'] == 0
              and n_versoes() == n, str(r))

        sha = fx.commit_externo(remoto, {f'{fx.RAIZ}/organizacao-da-inicial/scripts/grifo.py': b'print("novo")\n'},
                                'grifo novo')
        r = sgs.trazer()
        oi = item('organizacao_da_inicial')
        ult = PromptLibraryVersion.query.filter_by(item_id=oi.id).order_by(PromptLibraryVersion.versao.desc()).first()
        check('mudança só no script vira versão', r['atualizadas'] == 1 and oi.versao == 2, str(r))
        check('versão com nota, autor e commit', ult.nota == 'GitHub: Daniella'
              and ult.editado_por_id == us['daniella'].id and ult.github_commit_sha == sha,
              f'{ult.nota} {ult.editado_por_id} {ult.github_commit_sha}')
        check('linha alinhada ao commit', ligacao('organizacao-da-inicial').commit_sha == sha
              and ligacao('organizacao-da-inicial').versao_publicada == 2)

        cr_id = item('criacao').id
        fx.commit_externo(remoto, {f'{fx.RAIZ}/criacao/{c}': None
                                   for c in ('SKILL.md', 'assets/modelo.docx', 'Modelo', 'Planilha')}, 'some criacao')
        r = sgs.trazer()
        db.session.expire_all()
        cr = db.session.get(PromptLibraryItem, cr_id)
        check('pasta apagada arquiva o item', r['arquivadas'] == 1 and cr.arquivado_em is not None, str(r))
        check('linha apagada', ligacao('criacao') is None and item('criacao') is None)

        pessoal = svc.criar(us['lawyer'], {'titulo': 'Nova skill', 'corpo': 'meu', 'comando': 'nova_skill'})
        fx.commit_externo(remoto, {f'{fx.RAIZ}/nova-skill/SKILL.md':
                                   b'---\nname: nova-skill\ndescription: Nova\n---\n\n# Nova\n'}, 'nova')
        r = sgs.trazer()
        check('comando de item pessoal: não cria nem liga', r['novas'] == 0 and ligacao('nova-skill') is None
              and PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug='nova_skill').count() == 1, str(r))
        check('erro cita o comando', 'nova_skill' in str(r['erros']), str(r['erros']))
        n = n_versoes()
        r = sgs.trazer()
        check('pasta recusada é tentada de novo na rodada seguinte', 'nova_skill' in str(r['erros']), str(r))
        check('rodada completa sem mudança não cria versão', n_versoes() == n and r['atualizadas'] == 0)
        from app.models import PromptLibraryGithubControle
        check('recusa guardada no controle', 'nova_skill' in (db.session.get(
            PromptLibraryGithubControle, firm.id).mensagem or ''))
        db.session.expire_all()
        check('item pessoal intocado', db.session.get(PromptLibraryItem, pessoal.id).corpo == 'meu')

        adotada = svc.criar(us['lawyer'], {'titulo': 'Adotada', 'corpo': 'Texto antigo', 'tipo': 'skill',
                                          'visibilidade': 'escritorio', 'comando': 'adotada'})
        fx.commit_externo(remoto, {f'{fx.RAIZ}/adotada/SKILL.md':
                                   b'---\nname: adotada\ndescription: Adota\n---\n\n# Adotada\n\nTexto novo\n'},
                          'adotada')
        r = sgs.trazer()
        ad = item('adotada')
        la = ligacao('adotada')
        check('skill do escritório com o comando é adotada', ad.id == adotada.id and ad.versao == 2
              and 'Texto novo' in ad.corpo and la is not None and la.item_id == ad.id, str(r))
        check('adotada fica sem dono', ad.owner_id is None)

        corpo_novo = fx.SKILL_FAP_JURIS.replace('Texto.', 'Texto revisto.')
        fx.commit_externo(remoto, {f'{fx.RAIZ}/quebrada/SKILL.md': b'# sem frontmatter',
                                   f'{fx.RAIZ}/fap-juris/SKILL.md': corpo_novo.encode()}, 'quebrada')
        r = sgs.trazer()
        erros = [e for e in r['erros'] if 'nova_skill' not in e]
        check('só a pasta quebrada em erro', len(erros) == 1 and 'quebrada' in erros[0], str(r['erros']))
        check('mudança simultânea em outra pasta aplicada', 'Texto revisto.' in item('fap_juris').corpo
              and item('fap_juris').versao == 2 and item('quebrada') is None)

        fx.commit_externo(remoto, {f'{fx.RAIZ}/organizacao-da-inicial/SKILL.md': b'sem frontmatter'}, 'quebra oi')
        r = sgs.trazer()
        lo = ligacao('organizacao-da-inicial')
        check('pasta ligada quebrada fica em erro sem mexer no item', lo.estado == 'erro' and lo.mensagem
              and item('organizacao_da_inicial').versao == 2, f'{lo.estado} {lo.mensagem}')
        r = sgs.trazer()
        check('linha em erro faz a rodada seguir mesmo com o head igual',
              any('organizacao-da-inicial' in e for e in r['erros']), str(r))
        fx.commit_externo(remoto, {f'{fx.RAIZ}/organizacao-da-inicial/SKILL.md':
                                   b"---\nname: organizacao-da-inicial\ndescription: Organiza a inicial\n---\n\n# Organizacao\n"},
                          'conserta oi')
        r = sgs.trazer()
        lo = ligacao('organizacao-da-inicial')
        check('pasta consertada volta a ok', lo.estado == 'ok' and not lo.mensagem
              and item('organizacao_da_inicial').versao == 2, f'{lo.estado} {lo.mensagem} {r}')

        # Eco do próprio envio: arquivos_json desatualizado, conteúdo igual → só alinha.
        lf = ligacao('fap-juris')
        lf.arquivos_json = json.dumps({'SKILL.md': '0' * 40})
        db.session.commit()
        n = n_versoes()
        sgs.trazer()
        lf = ligacao('fap-juris')
        check('eco sem versão nova', n_versoes() == n and lf.estado == 'ok'
              and json.loads(lf.arquivos_json).get('SKILL.md') != '0' * 40)

        # Edição pendente + mudança no GitHub → conflito; pedido aguardando → superado.
        fap = item('fap_juris')
        fap.corpo = fap.corpo + '\nEdição local\n'
        fap.versao += 1
        svc._gravar_versao(fap, us['admin'].id)
        lf = ligacao('fap-juris')
        lf.estado, lf.pedido_estado = 'pendente', 'aguardando'
        db.session.commit()
        versao_local = fap.versao
        fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/SKILL.md': corpo_novo.replace('revisto', 'de novo').encode()},
                          'de novo')
        sgs.trazer()
        lf = ligacao('fap-juris')
        fap = item('fap_juris')
        check('pendente + GitHub mudou = conflito', lf.estado == 'conflito'
              and f'versão {versao_local} do histórico' in (lf.mensagem or ''), f'{lf.estado} {lf.mensagem}')
        check('vale a do GitHub', 'Texto de novo.' in fap.corpo and 'Edição local' not in fap.corpo
              and fap.versao == versao_local + 1)
        check('pedido aguardando vira superado', lf.pedido_estado == 'superado')

        # Edição local não publicada em qualquer estado: mudança no GitHub avisa (nunca some calada).
        def skill_md(nome, texto):
            return f'---\nname: {nome}\ndescription: {nome}\n---\n\n# {nome}\n\n{texto}\n'.encode()

        locais = ('local-a', 'local-b', 'local-c', 'local-d')
        novas = {f'{fx.RAIZ}/{p}/SKILL.md': skill_md(p, 'Original') for p in locais}
        novas[f'{fx.RAIZ}/local-c/scripts/s.py'] = b'print(1)\n'
        fx.commit_externo(remoto, novas, 'locais')
        r = sgs.trazer()
        check('pastas locais criadas', r['novas'] == 4, str(r))

        def editar_local(pasta, estado, mensagem=None):
            it = item(fmt.pasta_para_slug(pasta))
            it.corpo = it.corpo + 'Edição local\n'
            it.versao += 1
            svc._gravar_versao(it, us['admin'].id)
            lg = ligacao(pasta)
            lg.estado, lg.mensagem = estado, mensagem
            db.session.commit()
            return it.id, it.versao

        def conferir_conflito(nome, pasta, item_id, versao_local, texto_github):
            lg = ligacao(pasta)
            it = item(fmt.pasta_para_slug(pasta))
            guardada = PromptLibraryVersion.query.filter_by(item_id=item_id, versao=versao_local).first()
            check(nome, lg.estado == 'conflito' and f'versão {versao_local} do histórico' in (lg.mensagem or '')
                  and 'Edição local' not in it.corpo and texto_github in it.corpo
                  and guardada is not None and 'Edição local' in guardada.corpo,
                  f'{lg.estado} {lg.mensagem}')

        ida, va = editar_local('local-a', 'erro', 'CPF/CNPJ no texto: não enviado ao GitHub')
        idb, vb = editar_local('local-b', 'desligado')
        idc, vc = editar_local('local-c', 'ok')
        fx.commit_externo(remoto, {f'{fx.RAIZ}/local-a/SKILL.md': skill_md('local-a', 'Do GitHub'),
                                   f'{fx.RAIZ}/local-b/SKILL.md': skill_md('local-b', 'Do GitHub'),
                                   f'{fx.RAIZ}/local-c/scripts/s.py': b'print(2)\n'}, 'mudam')
        sgs.trazer()
        conferir_conflito('envio bloqueado (erro) + GitHub mudou = conflito', 'local-a', ida, va, 'Do GitHub')
        conferir_conflito('desligado + GitHub mudou = conflito', 'local-b', idb, vb, 'Do GitHub')
        conferir_conflito('só o script mudou com edição local = conflito', 'local-c', idc, vc, 'Original')

        idd, vd = editar_local('local-d', 'pendente', 'Envio pendente')
        fx.commit_externo(remoto, {f'{fx.RAIZ}/local-d/SKILL.md': b'quebrado sem frontmatter'}, 'quebra d')
        r = sgs.trazer()
        ld = ligacao('local-d')
        check('pendente com pasta quebrada continua pendente', ld.estado == 'pendente'
              and 'Envio pendente' in (ld.mensagem or '') and sgs.ERRO_DO_GITHUB in (ld.mensagem or '')
              and 'Edição local' in item('local_d').corpo, f'{ld.estado} {ld.mensagem}')
        r = sgs.trazer()
        check('e é tentada de novo na rodada seguinte', any(e.startswith('local-d') for e in r['erros'])
              and ligacao('local-d').estado == 'pendente', str(r))
        fx.commit_externo(remoto, {f'{fx.RAIZ}/local-d/SKILL.md': skill_md('local-d', 'Consertado')}, 'conserta d')
        sgs.trazer()
        conferir_conflito('pasta consertada com outro conteúdo = conflito', 'local-d', idd, vd, 'Consertado')
    finally:
        _restaurar_ambiente(anterior)

# ── seção 5: enviar da Biblioteca para o GitHub ─────────────────────────────

CPF_VALIDO = '529.982.247-25'


def _git_remoto(remoto, *args):
    return subprocess.run(['git', '--git-dir', str(remoto), *args], capture_output=True, text=True).stdout.strip()


def test_enviar(tmp, firm, us):
    print('\n== Enviar da Biblioteca para o GitHub ==')
    import threading
    import time
    from app.models import db, PromptLibraryGithub, PromptLibraryItem, PromptLibraryVersion
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs
    from app.utils.timezone import now_sp

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def ligacao(pasta):
        return PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, pasta=pasta).first()

    def n_versoes():
        return PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).count()

    def editar(slug, mudar, user_id=None):
        it = item(slug)
        mudar(it)
        it.versao += 1
        svc._gravar_versao(it, us['admin'].id if user_id is None else user_id)
        db.session.commit()
        return it

    def mais_texto(texto):
        return lambda it: setattr(it, 'corpo', it.corpo + texto)

    def ultima_msg():
        return _git_remoto(remoto, 'log', '-1', '--format=%s', 'main')

    def ultimo_autor():
        return _git_remoto(remoto, 'log', '-1', '--format=%an|%ae|%cn|%ce', 'main')

    hoje = now_sp().strftime('%d/%m/%Y')
    (tmp / 'r5').mkdir()
    remoto = fx.criar_remoto(tmp / 'r5')
    anterior = _ambiente(remoto, firm.id, tmp / 'r5' / 'local')
    os.environ['SKILLS_GIT_ENVIAR'] = 'true'
    try:
        cfg = sgs.configuracao()
        check('trava na pasta das cópias', sgs._caminho_trava(cfg) == tmp / 'r5' / 'local' / '.skills_github.lock',
              str(sgs._caminho_trava(cfg)))
        sgs.trazer()
        n0 = fx.contar_commits(remoto)
        fap = item('fap_juris')
        check('ida e volta sem edição: ok sem commit', sgs.enviar(fap, us['admin']) == 'ok'
              and fx.contar_commits(remoto) == n0)

        # Edição do corpo: versão da skill e do plugin, frontmatter intocado, mensagem no formato.
        nv = n_versoes()
        fap = editar('fap_juris', mais_texto('\nMais texto.\n'))
        estado = sgs.enviar(fap, us['admin'])
        check('edição enviada: ok com 1 commit', estado == 'ok' and fx.contar_commits(remoto) == n0 + 1, estado)
        skill = (fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') or b'').decode()
        check('frontmatter original (aspas simples)',
              skill.startswith("---\nname: fap-juris\ndescription: 'Busca jurisprudência: FAP'\n---\n"), skill[:80])
        check('versão da skill subiu com a data de hoje', f'Versão 1.3.2 · {hoje} (x) · créditos' in skill
              and 'Mais texto.' in skill, skill)
        fap = item('fap_juris')
        ult = (PromptLibraryVersion.query.filter_by(item_id=fap.id)
               .order_by(PromptLibraryVersion.versao.desc()).first())
        check('versão nova gravada no item e na última versão, sem versão a mais',
              'Versão 1.3.2' in fap.corpo and 'Versão 1.3.2' in ult.corpo and ult.versao == fap.versao
              and n_versoes() == nv + 1)
        check('plugin.json com PATCH', '"version": "1.5.8"' in (fx.ler_remoto(
            remoto, 'plugins/intellexia/.claude-plugin/plugin.json') or b'').decode())
        check('mensagem do commit', ultima_msg() == 'plugin 1.5.8: fap-juris v1.3.2 (Biblioteca do IntellexIA, admin 0)',
              ultima_msg())
        check('autor e committer = usuário', ultimo_autor() ==
              f'admin 0|{us["admin"].email}|admin 0|{us["admin"].email}', ultimo_autor())
        lf = ligacao('fap-juris')
        head_remoto = _git_remoto(remoto, 'rev-parse', 'main')
        check('linha alinhada depois do envio', lf.estado == 'ok' and lf.mensagem is None
              and lf.commit_sha == head_remoto and lf.versao_publicada == fap.versao
              and json.loads(lf.arquivos_json)['SKILL.md'] == _git_remoto(
                  remoto, 'rev-parse', f'main:{fx.RAIZ}/fap-juris/SKILL.md'))
        nv = n_versoes()
        r = sgs.trazer()
        check('trazer depois do envio não cria versão', n_versoes() == nv and r['atualizadas'] == 0
              and ligacao('fap-juris').estado == 'ok', str(r))
        check('reenviar sem edição: zero commits', sgs.enviar(item('fap_juris'), us['admin']) == 'ok'
              and fx.contar_commits(remoto) == n0 + 1)

        # Segunda edição salva durante o envio da primeira (achou a trava ocupada):
        # não é sobrescrita nem dada como publicada; o cron a publica depois.
        from sqlalchemy.orm import Session
        fap = editar('fap_juris', mais_texto('Primeira.\n'))
        versao_1, corpo_1 = fap.versao, fap.corpo
        corpo_2 = corpo_1 + 'Segunda.\n'
        original_enviar = sgs.RepositorioSkills.enviar

        def enviar_com_segunda_edicao(self, base, mudancas, mensagem, autor):
            with Session(db.engine) as s2:
                it2 = s2.get(PromptLibraryItem, fap.id)
                it2.corpo = corpo_2
                it2.versao = versao_1 + 1
                s2.add(PromptLibraryVersion(item_id=it2.id, law_firm_id=it2.law_firm_id, versao=it2.versao,
                                            titulo=it2.titulo, descricao=it2.descricao, corpo=corpo_2,
                                            anexos_json=it2.anexos_json, editado_por_id=us['admin'].id,
                                            created_at=svc._agora()))
                lg2 = s2.query(PromptLibraryGithub).filter_by(law_firm_id=firm.id, pasta='fap-juris').one()
                lg2.estado, lg2.mensagem = 'pendente', 'Envio pendente (outra sincronização em andamento)'
                s2.commit()
            return original_enviar(self, base, mudancas, mensagem, autor)

        sgs.RepositorioSkills.enviar = enviar_com_segunda_edicao
        try:
            estado = sgs.enviar(fap, us['admin'])
        finally:
            sgs.RepositorioSkills.enviar = original_enviar
        fap = item('fap_juris')
        lf = ligacao('fap-juris')
        v1 = PromptLibraryVersion.query.filter_by(item_id=fap.id, versao=versao_1).first()
        v2 = PromptLibraryVersion.query.filter_by(item_id=fap.id, versao=versao_1 + 1).first()
        remoto_md = (fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') or b'').decode()
        check('edição salva no meio do envio sobrevive no item e no histórico',
              fap.corpo == corpo_2 and v2.corpo == corpo_2 and 'Versão 1.3.3' in v1.corpo
              and 'Primeira.' in remoto_md and 'Segunda.' not in remoto_md, repr(fap.corpo[-60:]))
        check('e a linha fica pendente da versão enviada', estado == 'pendente' and lf.estado == 'pendente'
              and lf.versao_publicada == versao_1, f'{estado} {lf.estado} {lf.versao_publicada}')
        r = sgs.enviar_pendentes()
        remoto_md = (fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') or b'').decode()
        fap = item('fap_juris')
        check('enviar_pendentes publica a edição mais nova, sem voltar a versão', r.get('enviadas') == 1
              and 'Segunda.' in remoto_md and f'Versão 1.3.4 · {hoje}' in remoto_md
              and ligacao('fap-juris').estado == 'ok' and ligacao('fap-juris').versao_publicada == fap.versao
              and 'Versão 1.3.4' in fap.corpo, f'{r} {remoto_md[:200]!r}')

        # Segunda edição salva antes do bump da primeira: o UPDATE condicionado
        # não a sobrescreve e nada é enviado nesta tentativa.
        fap = editar('fap_juris', mais_texto('Terceira.\n'))
        versao_3 = fap.versao
        corpo_4 = fap.corpo + 'Quarta.\n'
        n = fx.contar_commits(remoto)
        original_publicado = sgs._corpo_publicado

        def publicado_com_segunda_edicao(*args):
            with Session(db.engine) as s2:
                it2 = s2.get(PromptLibraryItem, fap.id)
                it2.corpo, it2.versao = corpo_4, versao_3 + 1
                s2.add(PromptLibraryVersion(item_id=it2.id, law_firm_id=it2.law_firm_id, versao=it2.versao,
                                            titulo=it2.titulo, descricao=it2.descricao, corpo=corpo_4,
                                            anexos_json=it2.anexos_json, editado_por_id=us['admin'].id,
                                            created_at=svc._agora()))
                s2.commit()
            return original_publicado(*args)

        sgs._corpo_publicado = publicado_com_segunda_edicao
        try:
            estado = sgs.enviar(fap, us['admin'])
        finally:
            sgs._corpo_publicado = original_publicado
        fap = item('fap_juris')
        v3 = PromptLibraryVersion.query.filter_by(item_id=fap.id, versao=versao_3).first()
        check('edição salva antes do bump não é sobrescrita', estado == 'pendente' and fap.corpo == corpo_4
              and 'Versão 1.3.4' in v3.corpo and fx.contar_commits(remoto) == n
              and ligacao('fap-juris').estado == 'pendente', f'{estado} {fap.corpo[-40:]!r}')
        r = sgs.enviar_pendentes()
        remoto_md = (fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') or b'').decode()
        check('e o cron publica a mais nova', r.get('enviadas') == 1 and 'Quarta.' in remoto_md
              and f'Versão 1.3.5 · {hoje}' in remoto_md and ligacao('fap-juris').estado == 'ok', str(r))

        # Scripts e binários nunca são reescritos.
        estado = sgs.enviar(editar('organizacao_da_inicial', mais_texto('Mais.\n')), us['admin'])
        oi = f'{fx.RAIZ}/organizacao-da-inicial'
        modo = _git_remoto(remoto, 'ls-tree', 'main', f'{oi}/scripts/grifo.py')
        check('script intocado e com modo 100755', estado == 'ok'
              and fx.ler_remoto(remoto, f'{oi}/scripts/grifo.py') == fx.GRIFO and modo.startswith('100755'), modo)
        check('skill sem linha de versão: mensagem sem v', ultima_msg() ==
              'plugin 1.5.12: organizacao-da-inicial (Biblioteca do IntellexIA, admin 0)', ultima_msg())

        def mexe_criacao(it):
            it.corpo = it.corpo + 'Mais.\n'
            it.anexos_json = svc._anexos_json([{'nome': 'Modelo', 'conteudo': 'Modelo revisto\n'}])

        estado = sgs.enviar(editar('criacao', mexe_criacao), us['admin'])
        cr = f'{fx.RAIZ}/criacao'
        check('binários intocados (docx e sem extensão)', estado == 'ok'
              and fx.ler_remoto(remoto, f'{cr}/assets/modelo.docx') == fx.DOCX
              and fx.ler_remoto(remoto, f'{cr}/Planilha') == fx.PLANILHA, estado)
        check('anexo de texto editado vai', fx.ler_remoto(remoto, f'{cr}/Modelo') == b'Modelo revisto\n')

        # Só o anexo mudou: commit sem tocar no SKILL.md.
        skill_antes = fx.ler_remoto(remoto, f'{oi}/SKILL.md')
        n = fx.contar_commits(remoto)
        estado = sgs.enviar(editar('organizacao_da_inicial', lambda it: setattr(it, 'anexos_json', None)),
                            us['admin'])
        check('anexo removido some do repositório', estado == 'ok' and fx.contar_commits(remoto) == n + 1
              and fx.ler_remoto(remoto, f'{oi}/teses/trajeto.md') is None
              and fx.ler_remoto(remoto, f'{oi}/scripts/grifo.py') == fx.GRIFO, estado)
        check('SKILL.md sem versão e sem mudança não é reescrito', fx.ler_remoto(remoto, f'{oi}/SKILL.md') == skill_antes)

        # Branch andou em outra pasta: o envio passa.
        fap_md = fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md').decode()
        fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/SKILL.md': fap_md.replace('Texto.', 'Texto dela.').encode()},
                          'dela')
        estado = sgs.enviar(editar('organizacao_da_inicial', mais_texto('De novo.\n')), us['admin'])
        check('mudança alheia em outra pasta: ok', estado == 'ok' and b'De novo.' in fx.ler_remoto(remoto, f'{oi}/SKILL.md')
              and b'Texto dela.' in fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md'), estado)

        # Push recusado (branch andou entre o fetch e o push) → tenta de novo e passa.
        original = sgs.RepositorioSkills.enviar
        chamadas = []

        def enviar_com_corrida(self, base, mudancas, mensagem, autor):
            if not chamadas:
                chamadas.append(1)
                fx.commit_externo(remoto, {'README.md': b'corrida\n'}, 'corrida')
            else:
                chamadas.append(1)
            return original(self, base, mudancas, mensagem, autor)

        sgs.RepositorioSkills.enviar = enviar_com_corrida
        try:
            estado = sgs.enviar(editar('criacao', mais_texto('Corrida.\n')), us['admin'])
        finally:
            sgs.RepositorioSkills.enviar = original
        check('push recusado é repetido sobre o head novo', estado == 'ok' and len(chamadas) == 2
              and b'Corrida.' in fx.ler_remoto(remoto, f'{cr}/SKILL.md')
              and fx.ler_remoto(remoto, 'README.md') == b'corrida\n', f'{estado} {chamadas}')

        # A mesma pasta mudou nos dois lados: conflito, vale a do GitHub.
        fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/SKILL.md':
                                   fap_md.replace('Texto.', 'Texto dela de novo.').encode()}, 'dela 2')
        n = fx.contar_commits(remoto)
        fap = editar('fap_juris', mais_texto('Minha edição.\n'))
        versao_local = fap.versao
        estado = sgs.enviar(fap, us['admin'])
        fap = item('fap_juris')
        lf = ligacao('fap-juris')
        guardada = PromptLibraryVersion.query.filter_by(item_id=fap.id, versao=versao_local).first()
        corpo_github = fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md').decode().split('---\n', 2)[2]
        check('mesma pasta mudou: conflito sem commit', estado == 'conflito' and fx.contar_commits(remoto) == n, estado)
        check('vale a do GitHub', fap.corpo == corpo_github and fap.versao == versao_local + 1)
        check('edição guardada na versão anterior', guardada is not None and 'Minha edição.' in guardada.corpo
              and f'versão {versao_local} do histórico' in (lf.mensagem or ''), lf.mensagem)

        # CPF no texto bloqueia.
        n = fx.contar_commits(remoto)
        estado = sgs.enviar(editar('fap_juris', mais_texto(f'CPF {CPF_VALIDO}\n')), us['admin'])
        lf = ligacao('fap-juris')
        check('CPF bloqueia o envio', estado == 'erro' and fx.contar_commits(remoto) == n
              and (lf.mensagem or '').startswith('CPF/CNPJ no texto: não enviado ao GitHub')
              and CPF_VALIDO in item('fap_juris').corpo, f'{estado} {lf.mensagem}')

        # Saída cedo do trazer não é impedida por erro de envio (só pelo do GitHub).
        sgs.trazer()
        contagem = []
        original_arquivos = sgs.RepositorioSkills.arquivos

        def arquivos_contados(self, commit, prefixo):
            contagem.append(prefixo)
            return original_arquivos(self, commit, prefixo)

        sgs.RepositorioSkills.arquivos = arquivos_contados
        try:
            sgs.trazer()
        finally:
            sgs.RepositorioSkills.arquivos = original_arquivos
        check('erro de envio (CPF) não força varredura no trazer', contagem == [], str(contagem))
        check('e a linha continua em erro', ligacao('fap-juris').estado == 'erro')

        # Publicação desligada.
        os.environ['SKILLS_GIT_ENVIAR'] = 'false'
        n = fx.contar_commits(remoto)
        estado = sgs.enviar(editar('organizacao_da_inicial', mais_texto('Desligado.\n')), us['admin'])
        check('desligado: nenhum commit', estado == 'desligado' and fx.contar_commits(remoto) == n
              and ligacao('organizacao-da-inicial').estado == 'desligado', estado)
        os.environ['SKILLS_GIT_ENVIAR'] = 'true'
        cfg = sgs.configuracao()

        # Trava ocupada por outra requisição: pendente; o cron envia depois.
        pronta, soltar = threading.Event(), threading.Event()

        def segurar():
            with sgs.trava(cfg, True):
                pronta.set()
                soltar.wait(30)

        t = threading.Thread(target=segurar)
        t.start()
        pronta.wait(10)
        try:
            check('trava ocupada sem esperar levanta TravaOcupada',
                  _levanta(sgs.TravaOcupada, lambda: sgs.trava(cfg, False).__enter__()))
            estado = sgs.enviar(item('organizacao_da_inicial'), us['admin'], esperar=False)
        finally:
            soltar.set()
            t.join()
        lo = ligacao('organizacao-da-inicial')
        check('trava ocupada: pendente sem commit', estado == 'pendente' and fx.contar_commits(remoto) == n
              and lo.estado == 'pendente' and lo.mensagem, f'{estado} {lo.mensagem}')
        with sgs.trava(cfg, False):  # o cron segura a trava e chama enviar_pendentes na mesma thread
            r = sgs.enviar_pendentes()
        check('enviar_pendentes envia', r.get('enviadas') == 1 and r.get('falhas') == 0
              and fx.contar_commits(remoto) == n + 1 and b'Desligado.' in fx.ler_remoto(remoto, f'{oi}/SKILL.md')
              and ligacao('organizacao-da-inicial').estado == 'ok', str(r))
        check('autor do pendente = quem editou', ultimo_autor().startswith('admin 0|'), ultimo_autor())

        # Pendente sem usuário: autor IntellexIA.
        cr_it = editar('criacao', mais_texto('Órfão.\n'))
        ultima = PromptLibraryVersion.query.filter_by(item_id=cr_it.id, versao=cr_it.versao).first()
        ultima.editado_por_id = None
        ligacao('criacao').estado = 'pendente'
        db.session.commit()
        r = sgs.enviar_pendentes()
        check('pendente órfão sai como IntellexIA', r.get('enviadas') == 1
              and ultimo_autor() == 'IntellexIA|noreply@intellexia.com.br|IntellexIA|noreply@intellexia.com.br',
              f'{r} {ultimo_autor()}')

        # Review Focus 1: push feito, banco não atualizado.
        lo = ligacao('organizacao-da-inicial')
        antes = (lo.arquivos_json, lo.commit_sha, lo.versao_publicada, lo.frontmatter_bruto)
        estado = sgs.enviar(editar('organizacao_da_inicial', mais_texto('Antes da queda.\n')), us['admin'])
        lo = ligacao('organizacao-da-inicial')
        lo.arquivos_json, lo.commit_sha, lo.versao_publicada, lo.frontmatter_bruto = antes
        lo.estado = 'pendente'
        db.session.commit()
        nv = n_versoes()
        r = sgs.trazer()
        lo = ligacao('organizacao-da-inicial')
        oi_it = item('organizacao_da_inicial')
        check('push sem banco: trazer não cria versão nem conflito', estado == 'ok' and n_versoes() == nv
              and lo.estado == 'ok' and lo.versao_publicada == oi_it.versao
              and lo.commit_sha == _git_remoto(remoto, 'rev-parse', 'main'), f'{lo.estado} {lo.mensagem} {r}')

        # ... e com outra edição feita antes do trazer: o envio seguinte passa, sem conflito.
        lo.arquivos_json, lo.commit_sha, lo.versao_publicada, lo.frontmatter_bruto = antes
        db.session.commit()
        n = fx.contar_commits(remoto)
        estado = sgs.enviar(editar('organizacao_da_inicial', mais_texto('Depois da queda.\n')), us['admin'])
        oi_md = fx.ler_remoto(remoto, f'{oi}/SKILL.md')
        check('push sem banco + nova edição: envio ok', estado == 'ok' and fx.contar_commits(remoto) == n + 1
              and b'Antes da queda.' in oi_md and b'Depois da queda.' in oi_md, estado)

        # Review Focus 2: remoto inacessível ao salvar.
        os.environ['SKILLS_GIT_REMOTE'] = str(tmp / 'r5' / 'nao-existe.git')
        os.environ['SKILLS_GIT_DIR'] = str(tmp / 'r5' / 'local-ruim')
        t0 = time.time()
        estado = sgs.enviar(editar('organizacao_da_inicial', mais_texto('Sem rede.\n')), us['admin'])
        dt = time.time() - t0
        lo = ligacao('organizacao-da-inicial')
        check('remoto inacessível: erro legível em menos de 15 s', estado == 'erro' and dt < 15
              and lo.mensagem == 'Sem acesso ao repositório (chave SSH)', f'{estado} {dt:.1f}s {lo.mensagem}')
        check('item continua salvo', 'Sem rede.' in item('organizacao_da_inicial').corpo)
    finally:
        _restaurar_ambiente(anterior)


# ── seção 6: aprovação, permissões e ganchos na Biblioteca ──────────────────

def test_aprovacao(tmp, firm, us):
    print('\n== Aprovação, permissões e ganchos na Biblioteca ==')
    import re
    from app.models import db, PromptLibraryGithub, PromptLibraryItem, PromptLibraryVersion
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs
    from app.utils.timezone import now_sp

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def por_id(item_id):
        db.session.expire_all()
        return db.session.get(PromptLibraryItem, item_id)

    def ligacao_do(item_id):
        db.session.expire_all()
        return PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, item_id=item_id).first()

    def ultima_versao(item_id):
        return (PromptLibraryVersion.query.filter_by(item_id=item_id)
                .order_by(PromptLibraryVersion.versao.desc()).first())

    def versao_plugin():
        texto = (fx.ler_remoto(remoto, 'plugins/intellexia/.claude-plugin/plugin.json') or b'').decode()
        m = re.search(r'"version"\s*:\s*"(\d+)\.(\d+)\.(\d+)"', texto)
        return tuple(int(x) for x in m.groups()) if m else None

    def skill_remota(pasta):
        return (fx.ler_remoto(remoto, f'{fx.RAIZ}/{pasta}/SKILL.md') or b'').decode()

    def mais(it, texto):
        return {'corpo': it.corpo + texto}

    hoje = now_sp().strftime('%d/%m/%Y')
    admin, lawyer = us['admin'], us['lawyer']

    # Caminhos de anexo de skill sincronizada: só caminho relativo limpo.
    for ruim in ('a//b.md', './a.md', 'a/./b.md', '.git/x', 'a/.git/x', 'SKILL.md', 'a/', '../b.md', '/b.md'):
        check(f'caminho de anexo recusado: {ruim}',
              _levanta(svc.ErroBiblioteca, svc._limpar_anexos, [{'nome': ruim, 'conteudo': 'x'}], True))
    check('caminho bom continua aceito', svc._limpar_anexos(
        [{'nome': 'teses/sub/x.md', 'conteudo': 'x'}], True)[0]['nome'] == 'teses/sub/x.md')

    (tmp / 'r6').mkdir()
    remoto = fx.criar_remoto(tmp / 'r6')
    anterior = _ambiente(remoto, firm.id, tmp / 'r6' / 'local')
    os.environ['SKILLS_GIT_ENVIAR'] = 'true'
    try:
        sgs.trazer()
        fap = item('fap_juris')
        fap_id = fap.id
        check('qualquer usuário do escritório edita skill sincronizada', svc.pode_editar(fap, lawyer)
              and svc.pode_editar(fap, us['lawyer2']))
        check('nenhum pedido no começo', sgs.pedidos_pendentes(firm.id) == 0)

        # Edição de não-admin: vira pedido, nada vai ao GitHub.
        n = fx.contar_commits(remoto)
        salvo = svc.editar(fap, lawyer, mais(fap, 'Texto do lawyer.\n'))
        lf = ligacao_do(fap_id)
        check('edição do lawyer: nenhum commit', fx.contar_commits(remoto) == n)
        check('edição do lawyer vira pedido aguardando', lf.pedido_estado == 'aguardando'
              and lf.pedido_por_id == lawyer.id and lf.pedido_em is not None
              and getattr(salvo, '_estado_github', None) == 'aguardando', f'{lf.pedido_estado}')
        check('pedidos_pendentes conta 1', sgs.pedidos_pendentes(firm.id) == 1)
        check('lawyer não aprova', _levanta(PermissionError, sgs.aprovar, item('fap_juris'), lawyer))
        check('lawyer não recusa', _levanta(PermissionError, sgs.recusar, item('fap_juris'), lawyer, 'x'))
        check('lawyer não despublica', _levanta(PermissionError, sgs.despublicar, item('fap_juris'), lawyer))

        # Pedido aguardando não sai pelo cron, mesmo com a linha pendente.
        lf.estado = 'pendente'
        db.session.commit()
        sgs.enviar_pendentes()
        check('enviar_pendentes não publica pedido aguardando', fx.contar_commits(remoto) == n
              and 'Texto do lawyer.' not in skill_remota('fap-juris'))
        lf = ligacao_do(fap_id)
        lf.estado = 'ok'
        db.session.commit()

        # Aprovar envia a versão pedida.
        estado = sgs.aprovar(item('fap_juris'), admin)
        lf = ligacao_do(fap_id)
        fap = item('fap_juris')
        check('aprovar envia o texto do lawyer', estado == 'ok' and fx.contar_commits(remoto) == n + 1
              and 'Texto do lawyer.' in skill_remota('fap-juris'), estado)
        check('aprovado: pedido encerrado e versão publicada', lf.pedido_estado == 'nenhum'
              and lf.versao_publicada == fap.versao and lf.decidido_por_id == admin.id
              and lf.decidido_em is not None)
        check('nada a aprovar depois', _levanta(svc.ErroBiblioteca, sgs.aprovar, item('fap_juris'), admin)
              and sgs.pedidos_pendentes(firm.id) == 0)

        # Recusar volta ao texto publicado numa versão nova.
        publicado = item('fap_juris').corpo
        n = fx.contar_commits(remoto)
        svc.editar(item('fap_juris'), lawyer, mais(item('fap_juris'), 'Não é o padrão.\n'))
        check('recusar exige motivo', _levanta(svc.ErroBiblioteca, sgs.recusar, item('fap_juris'), admin, '  '))
        versao_pedida = item('fap_juris').versao
        sgs.recusar(item('fap_juris'), admin, 'não é o padrão')
        fap = item('fap_juris')
        lf = ligacao_do(fap_id)
        ult = ultima_versao(fap_id)
        check('recusa volta ao corpo publicado', fap.corpo == publicado and fap.versao == versao_pedida + 1
              and ult.versao == fap.versao and (ult.nota or '').startswith('Pedido recusado')
              and 'não é o padrão' in ult.nota, f'{ult.nota}')
        check('recusa: nenhum commit, pedido recusado com motivo', fx.contar_commits(remoto) == n
              and lf.pedido_estado == 'recusado' and lf.motivo_recusa == 'não é o padrão'
              and lf.decidido_por_id == admin.id)
        check('versão recusada fica no histórico', 'Não é o padrão.' in PromptLibraryVersion.query.filter_by(
            item_id=fap_id, versao=versao_pedida).first().corpo)
        nv = PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).count()
        sgs.trazer()
        check('trazer depois da recusa não vê conflito', ligacao_do(fap_id).estado == 'ok'
              and PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).count() == nv)

        # Salvar de admin que envia resolve o pedido aguardando (o texto pedido foi junto).
        svc.editar(item('fap_juris'), lawyer, mais(item('fap_juris'), 'Pedido 2.\n'))
        n = fx.contar_commits(remoto)
        salvo = svc.editar(item('fap_juris'), admin, mais(item('fap_juris'), 'Ajuste do admin.\n'))
        lf = ligacao_do(fap_id)
        check('admin salva: envia direto', getattr(salvo, '_estado_github', None) == 'ok'
              and fx.contar_commits(remoto) == n + 1 and 'Pedido 2.' in skill_remota('fap-juris')
              and 'Ajuste do admin.' in skill_remota('fap-juris'))
        check('e resolve o pedido aguardando', lf.pedido_estado == 'nenhum' and lf.decidido_por_id == admin.id)

        # ── Fix I-1/I-2: nenhum texto de não-admin vai ao GitHub sem decisão de admin ──
        import threading
        from sqlalchemy import event
        from app.models import User
        from main import app

        def salvar_em_paralelo(item_id, texto, user_id=None):
            """O lawyer salva por outra requisição (thread com a própria sessão), pelo svc.editar real."""
            erros = []

            def corre():
                with app.app_context():
                    try:
                        it = db.session.get(PromptLibraryItem, item_id)
                        u = db.session.get(User, user_id or lawyer.id)
                        svc.editar(it, u, {'corpo': it.corpo + texto})
                    except Exception as e:  # noqa: BLE001
                        erros.append(e)
                    finally:
                        db.session.remove()

            t = threading.Thread(target=corre)
            t.start()
            t.join(60)
            return erros

        def no_push(item_id, texto):
            """Troca RepositorioSkills.enviar: o lawyer salva no meio do push (uma vez)."""
            original = sgs.RepositorioSkills.enviar
            feito = []

            def enviar_com_edicao(self, base, mudancas, mensagem, autor):
                if not feito:
                    feito.extend(salvar_em_paralelo(item_id, texto) or ['ok'])
                return original(self, base, mudancas, mensagem, autor)
            sgs.RepositorioSkills.enviar = enviar_com_edicao
            return original, feito

        # I-2a: a versão do lawyer e o pedido saem no mesmo commit.
        commits = []
        sessao = db.session()

        def contar_commit(_s):
            commits.append(1)
        event.listen(sessao, 'after_commit', contar_commit)
        original_hook = sgs.depois_de_salvar
        visto_no_gancho = {}

        def gancho(item_, user_, versao=None):
            visto_no_gancho['commits'] = len(commits)
            from sqlalchemy.orm import Session
            with Session(db.engine) as s2:
                lg2 = s2.query(PromptLibraryGithub).filter_by(law_firm_id=firm.id, item_id=fap_id).one()
                visto_no_gancho['pedido'] = lg2.pedido_estado
                visto_no_gancho['versao'] = s2.get(PromptLibraryItem, fap_id).versao
            return original_hook(item_, user_, versao)

        sgs.depois_de_salvar = gancho
        try:
            salvo = svc.editar(item('fap_juris'), lawyer, mais(item('fap_juris'), 'Atômico.\n'))
        finally:
            sgs.depois_de_salvar = original_hook
            event.remove(sessao, 'after_commit', contar_commit)
        check('I-2a: versão do lawyer e pedido no mesmo commit', visto_no_gancho.get('commits') == 1
              and visto_no_gancho.get('pedido') == 'aguardando' and visto_no_gancho.get('versao') == salvo.versao,
              str(visto_no_gancho))

        # aprovar com a versão vista: o lawyer editou de novo depois → recusa, nada enviado.
        versao_vista = item('fap_juris').versao
        svc.editar(item('fap_juris'), lawyer, mais(item('fap_juris'), 'Depois de aberto.\n'))
        n = fx.contar_commits(remoto)
        check('aprovar com versão velha: erro', _levanta(svc.ErroBiblioteca, sgs.aprovar, item('fap_juris'), admin,
                                                         versao_vista))
        check('e nada foi ao GitHub', fx.contar_commits(remoto) == n and 'Depois de aberto.' not in skill_remota('fap-juris')
              and ligacao_do(fap_id).pedido_estado == 'aguardando')

        # Lawyer salva entre a conferência do aprovar e o retrato do envio: nada é enviado.
        original_atualizar = sgs.RepositorioSkills.atualizar
        antes_do_retrato = []

        def atualizar_com_edicao(self):
            if not antes_do_retrato:
                antes_do_retrato.extend(salvar_em_paralelo(fap_id, 'Antes do retrato.\n') or ['ok'])
            return original_atualizar(self)

        sgs.RepositorioSkills.atualizar = atualizar_com_edicao
        try:
            levantou = _levanta(svc.ErroBiblioteca, sgs.aprovar, item('fap_juris'), admin, item('fap_juris').versao)
        finally:
            sgs.RepositorioSkills.atualizar = original_atualizar
        check('edição antes do retrato: aprovar recusa sem enviar', antes_do_retrato == ['ok'] and levantou
              and fx.contar_commits(remoto) == n and 'Antes do retrato.' not in skill_remota('fap-juris')
              and ligacao_do(fap_id).pedido_estado == 'aguardando', str(antes_do_retrato))

        # Lawyer salva no meio do push do aprovar: vai o aprovado, a edição nova continua aguardando.
        versao_aprovada = item('fap_juris').versao
        original, feito = no_push(fap_id, 'No meio do push.\n')
        try:
            estado = sgs.aprovar(item('fap_juris'), admin, versao_aprovada)
        finally:
            sgs.RepositorioSkills.enviar = original
        lf = ligacao_do(fap_id)
        check('push do aprovar com edição no meio: vai o aprovado', feito == ['ok'] and fx.contar_commits(remoto) == n + 1
              and 'Antes do retrato.' in skill_remota('fap-juris') and 'No meio do push.' not in skill_remota('fap-juris')
              and lf.versao_publicada == versao_aprovada, f'{estado} {feito}')
        check('e a edição do meio continua aguardando', lf.pedido_estado == 'aguardando'
              and lf.pedido_por_id == lawyer.id and item('fap_juris').versao == versao_aprovada + 1
              and lf.estado == 'ok', f'{lf.pedido_estado} {lf.estado} {lf.mensagem}')
        sgs.enviar_pendentes()
        check('o cron não envia a edição do meio', 'No meio do push.' not in skill_remota('fap-juris')
              and fx.contar_commits(remoto) == n + 1)

        # O mesmo no salvar do admin (ruling 3): só encerra o pedido se nada mais novo ficou sem revisão.
        n = fx.contar_commits(remoto)
        original, feito = no_push(fap_id, 'Lawyer no push do admin.\n')
        try:
            salvo = svc.editar(item('fap_juris'), admin, mais(item('fap_juris'), 'Admin salva.\n'))
        finally:
            sgs.RepositorioSkills.enviar = original
        lf = ligacao_do(fap_id)
        check('salvar do admin com edição no meio: vai o do admin', feito == ['ok'] and fx.contar_commits(remoto) == n + 1
              and 'Admin salva.' in skill_remota('fap-juris')
              and 'Lawyer no push do admin.' not in skill_remota('fap-juris'), str(feito))
        check('e o pedido do lawyer continua na fila', lf.pedido_estado == 'aguardando'
              and sgs.pedidos_pendentes(firm.id) >= 1, f'{lf.pedido_estado}')
        sgs.enviar_pendentes()
        check('o cron não envia a edição do lawyer', 'Lawyer no push do admin.' not in skill_remota('fap-juris'))
        estado = sgs.aprovar(item('fap_juris'), admin, item('fap_juris').versao)
        lf = ligacao_do(fap_id)
        check('aprovada depois, sai e encerra', estado == 'ok' and 'Lawyer no push do admin.' in skill_remota('fap-juris')
              and lf.pedido_estado == 'nenhum', estado)

        # Aprovação que não chega ao GitHub: o pedido continua e a mensagem não promete o cron.
        svc.editar(item('fap_juris'), lawyer, mais(item('fap_juris'), 'Sem rede na aprovação.\n'))
        os.environ['SKILLS_GIT_REMOTE'] = str(tmp / 'r6' / 'nao-existe.git')
        os.environ['SKILLS_GIT_DIR'] = str(tmp / 'r6' / 'local-ruim')
        try:
            estado = sgs.aprovar(item('fap_juris'), admin, item('fap_juris').versao)
        finally:
            os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
            os.environ['SKILLS_GIT_DIR'] = str(tmp / 'r6' / 'local')
        lf = ligacao_do(fap_id)
        check('aprovação sem rede: pedido continua aguardando', estado == 'erro' and lf.pedido_estado == 'aguardando'
              and 'aguardando aprovação' in (lf.mensagem or ''), f'{estado} {lf.mensagem}')
        estado = sgs.aprovar(item('fap_juris'), admin, item('fap_juris').versao)
        check('aprovar de novo envia', estado == 'ok' and 'Sem rede na aprovação.' in skill_remota('fap-juris')
              and ligacao_do(fap_id).pedido_estado == 'nenhum' and ligacao_do(fap_id).estado == 'ok', estado)

        # Trocar o comando de item sincronizado: ignorado.
        svc.editar(item('fap_juris'), admin, {'comando': 'outro_nome', 'titulo': 'FAP Juris'})
        check('comando de item sincronizado não muda', por_id(fap_id).slug == 'fap_juris'
              and item('outro_nome') is None)
        check('skill sincronizada não vira prompt', _levanta(
            svc.ErroBiblioteca, svc.editar, item('fap_juris'), admin, {'tipo': 'prompt'}))

        # Erro inesperado no envio não estraga o salvar.
        original_enviar = sgs.enviar

        def enviar_quebrado(*a, **k):
            raise RuntimeError('quebrou')

        sgs.enviar = enviar_quebrado
        try:
            ok_salvar = True
            try:
                salvo = svc.editar(item('fap_juris'), admin, mais(item('fap_juris'), 'Com erro.\n'))
            except Exception:
                ok_salvar = False
        finally:
            sgs.enviar = original_enviar
        lf = ligacao_do(fap_id)
        check('exceção no envio: salvo e pendente', ok_salvar and 'Com erro.' in item('fap_juris').corpo
              and lf.estado == 'pendente' and lf.mensagem, f'{lf.estado} {lf.mensagem}')
        sgs.enviar_pendentes()
        check('o cron publica depois', ligacao_do(fap_id).estado == 'ok' and 'Com erro.' in skill_remota('fap-juris'))

        # Anexo em subpasta de skill sincronizada mantém o caminho no editar.
        oi = item('organizacao_da_inicial')
        oi_id = oi.id
        anexos = svc.anexos(oi)
        anexos[0]['conteudo'] = 'Tese de trajeto revista\n'
        n = fx.contar_commits(remoto)
        svc.editar(oi, admin, {'anexos': anexos})
        oi = por_id(oi_id)
        base = f'{fx.RAIZ}/organizacao-da-inicial'
        check('anexo teses/trajeto.md mantém o caminho', [a['nome'] for a in svc.anexos(oi)] == ['teses/trajeto.md'],
              str([a['nome'] for a in svc.anexos(oi)]))
        check('remoto atualiza teses/trajeto.md sem criar trajeto.md', fx.contar_commits(remoto) == n + 1
              and fx.ler_remoto(remoto, f'{base}/teses/trajeto.md') == b'Tese de trajeto revista\n'
              and fx.ler_remoto(remoto, f'{base}/trajeto.md') is None)

        # Pedido de skill nova (lawyer) → aprovação do admin.
        tri = svc.criar(lawyer, {'titulo': 'Triagem', 'corpo': '# Triagem\n\nFaz a triagem.\n', 'tipo': 'skill',
                                 'visibilidade': 'escritorio', 'descricao': 'Triagem de casos', 'comando': 'triagem'})
        check('pedir publicação de item pessoal é erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao,
              svc.criar(lawyer, {'titulo': 'P', 'corpo': 'x', 'tipo': 'skill'}), lawyer))
        check('pedir publicação de prompt é erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao,
              svc.criar(lawyer, {'titulo': 'Q', 'corpo': 'x', 'visibilidade': 'escritorio'}), lawyer))
        n = fx.contar_commits(remoto)
        plugin_antes = versao_plugin()
        estado = sgs.pedir_publicacao(tri, lawyer)
        lt = ligacao_do(tri.id)
        check('lawyer pede: aguardando, sem commit', estado == 'aguardando' and fx.contar_commits(remoto) == n
              and lt.pasta is None and lt.commit_sha is None and lt.pedido_por_id == lawyer.id, estado)
        check('pedido de skill nova conta na fila e não é sincronizado', sgs.pedidos_pendentes(firm.id) == 1
              and tri.id not in sgs.ids_sincronizados(firm.id))
        check('pedido de skill nova segue as regras do dono', svc.pode_editar(por_id(tri.id), lawyer)
              and not svc.pode_editar(por_id(tri.id), us['lawyer2']))
        sgs.trazer()
        check('trazer não mexe no pedido', ligacao_do(tri.id).pedido_estado == 'aguardando'
              and por_id(tri.id).arquivado_em is None)
        estado = sgs.aprovar(por_id(tri.id), admin)
        tri = por_id(tri.id)
        lt = ligacao_do(tri.id)
        md = skill_remota('triagem')
        check('aprovar publica a pasta triagem/', estado == 'ok' and fx.contar_commits(remoto) == n + 1
              and md.startswith('---\nname: triagem\ndescription: Triagem de casos\n---\n'), md[:120])
        check('com Versão 0.1 de hoje', f'Versão 0.1 · {hoje}' in md and 'Faz a triagem.' in md
              and f'Versão 0.1 · {hoje}' in tri.corpo, md)
        pv = versao_plugin()
        check('plugin.json sobe o MINOR', pv == (plugin_antes[0], plugin_antes[1] + 1, 0), f'{plugin_antes} → {pv}')
        check('publicada: sem dono, linha ligada', tri.owner_id is None and lt.pasta == 'triagem'
              and lt.pedido_estado == 'nenhum' and lt.commit_sha and lt.versao_publicada == tri.versao
              and lt.estado == 'ok' and tri.id in sgs.ids_sincronizados(firm.id))
        nv = PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).count()
        n = fx.contar_commits(remoto)
        sgs.trazer()
        check('trazer depois da publicação: nada novo', PromptLibraryVersion.query.filter_by(
            law_firm_id=firm.id).count() == nv and ligacao_do(tri.id).estado == 'ok')
        check('reenviar sem edição: zero commits', sgs.enviar(por_id(tri.id), admin) == 'ok'
              and fx.contar_commits(remoto) == n)

        # Fix I-2b: o dono salva no meio do push da publicação de skill nova.
        meio = svc.criar(lawyer, {'titulo': 'Meio', 'corpo': '# Meio\n\nVersão 1.0 · 01/12/2026\n\nOriginal.\n',
                                  'tipo': 'skill', 'visibilidade': 'escritorio', 'comando': 'meio'})
        meio_id = meio.id
        sgs.pedir_publicacao(meio, lawyer)
        n = fx.contar_commits(remoto)
        original, feito = no_push(meio_id, 'Edição no meio da publicação.\n')
        try:
            estado = sgs.aprovar(por_id(meio_id), admin, por_id(meio_id).versao)
        finally:
            sgs.RepositorioSkills.enviar = original
        lm = ligacao_do(meio_id)
        check('publicação com edição no meio: vai o aprovado', feito == ['ok'] and estado == 'ok'
              and 'Original.' in skill_remota('meio') and 'Edição no meio' not in skill_remota('meio')
              and lm.pasta == 'meio' and fx.contar_commits(remoto) == n + 1, f'{estado} {feito}')
        check('e a edição do meio vira pedido aguardando', lm.pedido_estado == 'aguardando'
              and lm.pedido_por_id == lawyer.id and lm.versao_publicada == por_id(meio_id).versao - 1,
              f'{lm.pedido_estado} {lm.pedido_por_id}')
        sgs.enviar_pendentes()
        check('o cron não envia a edição do meio da publicação', 'Edição no meio' not in skill_remota('meio')
              and fx.contar_commits(remoto) == n + 1)
        sgs.recusar(por_id(meio_id), admin, 'fica a publicada')
        check('recusada, volta ao texto publicado', 'Edição no meio' not in por_id(meio_id).corpo
              and ligacao_do(meio_id).pedido_estado == 'recusado')

        # Admin publica direto.
        rel = svc.criar(admin, {'titulo': 'Relatório', 'corpo': 'Versão 2.0 · 01/01/2026\n\nRelata.\n',
                                'tipo': 'skill', 'visibilidade': 'escritorio', 'comando': 'relatorio'})
        estado = sgs.pedir_publicacao(rel, admin)
        rel = por_id(rel.id)
        check('admin pede: publica direto', estado == 'ok' and 'Relata.' in skill_remota('relatorio')
              and 'Versão 2.0 · 01/01/2026' in skill_remota('relatorio') and rel.owner_id is None
              and ligacao_do(rel.id).pasta == 'relatorio', estado)
        check('já publicada: pedir de novo é erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao, rel, admin))

        # Pasta já existe no GitHub: não publica por cima.
        fx.commit_externo(remoto, {f'{fx.RAIZ}/existente/SKILL.md': b'---\nname: existente\ndescription: x\n---\n# E\n'},
                          'existente')
        ex = svc.criar(admin, {'titulo': 'Existente', 'corpo': 'Meu.', 'tipo': 'skill', 'visibilidade': 'escritorio',
                               'comando': 'existente'})
        n = fx.contar_commits(remoto)
        check('pasta já existe no remoto: erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao, ex, admin)
              and fx.contar_commits(remoto) == n and ligacao_do(ex.id) is None)
        svc.arquivar(por_id(ex.id), admin)
        sgs.trazer()

        # Tornar pessoal remove a pasta; o admin vira o dono.
        check('lawyer não torna pessoal', _levanta(PermissionError, svc.alterar_visibilidade,
                                                   por_id(rel.id), lawyer, 'pessoal'))
        svc.alterar_visibilidade(por_id(rel.id), admin, 'pessoal')
        rel = por_id(rel.id)
        check('tornar pessoal remove a pasta', fx.ler_remoto(remoto, f'{fx.RAIZ}/relatorio/SKILL.md') is None
              and rel.visibilidade == 'pessoal' and rel.owner_id == admin.id and ligacao_do(rel.id) is None)

        # Despublicar que falha interrompe o arquivar.
        os.environ['SKILLS_GIT_REMOTE'] = str(tmp / 'r6' / 'nao-existe.git')
        os.environ['SKILLS_GIT_DIR'] = str(tmp / 'r6' / 'local-ruim')
        try:
            check('arquivar com remoto inacessível: erro', _levanta(svc.ErroBiblioteca, svc.arquivar,
                                                                     por_id(fap_id), admin))
        finally:
            os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
            os.environ['SKILLS_GIT_DIR'] = str(tmp / 'r6' / 'local')
        lf = ligacao_do(fap_id)
        check('e o item continua, ligado e em dia', por_id(fap_id).arquivado_em is None and lf is not None
              and lf.estado == 'ok' and skill_remota('fap-juris'), f'{lf and lf.estado} {lf and lf.mensagem}')

        # Arquivar: só admin; remove a pasta inteira, scripts inclusive.
        check('lawyer não arquiva sincronizada', _levanta(PermissionError, svc.arquivar, por_id(oi_id), lawyer))
        n = fx.contar_commits(remoto)
        pv = versao_plugin()
        svc.arquivar(por_id(oi_id), admin)
        check('arquivar remove a pasta (com o script)', fx.ler_remoto(remoto, f'{base}/SKILL.md') is None
              and fx.ler_remoto(remoto, f'{base}/scripts/grifo.py') is None
              and fx.ler_remoto(remoto, f'{base}/teses/trajeto.md') is None and fx.contar_commits(remoto) == n + 1)
        check('com PATCH do plugin', versao_plugin() == (pv[0], pv[1], pv[2] + 1), f'{pv} → {versao_plugin()}')
        check('item arquivado e linha apagada', por_id(oi_id).arquivado_em is not None and ligacao_do(oi_id) is None)
        r = sgs.trazer()
        check('trazer depois do arquivar não recria', r['novas'] == 0 and item('organizacao_da_inicial') is None, str(r))

        # Review Focus 5: pasta apagada no GitHub com pedido aguardando.
        svc.editar(item('fap_juris'), lawyer, mais(item('fap_juris'), 'Pedido antes de apagar.\n'))
        check('pedido aguardando', ligacao_do(fap_id).pedido_estado == 'aguardando')
        fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/SKILL.md': None}, 'apaga fap-juris')
        sgs.trazer()
        check('pasta apagada: item arquivado, sem linha', por_id(fap_id).arquivado_em is not None
              and ligacao_do(fap_id) is None and sgs.pedidos_pendentes(firm.id) == 0)
        sgs.enviar_pendentes()
        check('nenhum envio ressuscita a pasta', fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') is None)

        # Instalação só leitura (SKILLS_GIT_ENVIAR=false).
        os.environ['SKILLS_GIT_ENVIAR'] = 'false'
        n = fx.contar_commits(remoto)
        cr = item('criacao')
        salvo = svc.editar(cr, lawyer, mais(cr, 'Só leitura.\n'))
        check('só leitura: edição do lawyer vira pedido', ligacao_do(cr.id).pedido_estado == 'aguardando'
              and getattr(salvo, '_estado_github', None) == 'aguardando' and fx.contar_commits(remoto) == n)
        check('só leitura: aprovar é erro', _levanta(svc.ErroBiblioteca, sgs.aprovar, item('criacao'), admin))
        check('só leitura: despublicar é erro', _levanta(svc.ErroBiblioteca, sgs.despublicar, item('criacao'), admin))
        check('só leitura: arquivar sincronizada é erro', _levanta(svc.ErroBiblioteca, svc.arquivar,
                                                                    item('criacao'), admin)
              and item('criacao') is not None)
        check('só leitura: tornar pessoal é erro', _levanta(svc.ErroBiblioteca, svc.alterar_visibilidade,
                                                             item('criacao'), admin, 'pessoal'))
        nova = svc.criar(lawyer, {'titulo': 'Leitura', 'corpo': 'x', 'tipo': 'skill', 'visibilidade': 'escritorio',
                                  'comando': 'leitura'})
        check('só leitura: pedido do lawyer só grava', sgs.pedir_publicacao(nova, lawyer) == 'aguardando'
              and fx.contar_commits(remoto) == n)
        nova2 = svc.criar(admin, {'titulo': 'Leitura 2', 'corpo': 'x', 'tipo': 'skill', 'visibilidade': 'escritorio',
                                  'comando': 'leitura_2'})
        check('só leitura: admin pedir publicação é erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao,
                                                                     nova2, admin))
        check('só leitura: recusar funciona', sgs.recusar(item('leitura'), admin, 'não') is None
              and ligacao_do(nova.id).pedido_estado == 'recusado')

        # Recurso desligado ou outro escritório.
        os.environ.pop('SKILLS_GIT_REMOTE')
        check('desligado: depois_de_salvar devolve None', sgs.depois_de_salvar(item('criacao'), admin) is None)
        check('desligado: pedir publicação é erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao,
                                                              item('leitura_2'), admin))
        os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
        os.environ['SKILLS_GIT_LAW_FIRM_ID'] = str(firm.id + 100000)
        check('outro escritório: depois_de_salvar devolve None', sgs.depois_de_salvar(item('criacao'), admin) is None)
        check('outro escritório: pedir publicação é erro', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao,
                                                                     item('leitura_2'), admin))
    finally:
        _restaurar_ambiente(anterior)


# ── seção 7: arquivos só leitura e baixar a pasta inteira ────────────────────

def test_arquivos(tmp, firm, us):
    print('\n== Scripts e modelos só leitura ==')
    from app.models import db, PromptLibraryGithub, PromptLibraryItem, PromptLibraryVersion
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs

    (tmp / 'r7').mkdir()
    remoto = fx.criar_remoto(tmp / 'r7')
    anterior = _ambiente(remoto, firm.id, tmp / 'r7' / 'local')
    try:
        sgs.trazer()
        db.session.expire_all()
        lg = PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, pasta='organizacao-da-inicial').first()
        item = db.session.get(PromptLibraryItem, lg.item_id)
        lista = sgs.arquivos_da_skill(item)
        por_caminho = {a['caminho']: a for a in lista}
        check('lista ordenada por caminho', [a['caminho'] for a in lista] == sorted(por_caminho))
        check('script não é editável', por_caminho['scripts/grifo.py']['editavel'] is False
              and por_caminho['scripts/grifo.py']['tamanho'] == len(fx.GRIFO))
        check('SKILL.md é editável', por_caminho['SKILL.md']['editavel'] is True)

        novo = b'print("novo grifo")\n'
        fx.commit_externo(remoto, {f'{fx.RAIZ}/organizacao-da-inicial/scripts/grifo.py': novo}, 'muda o script')
        check('sem trazer, devolve o conteúdo do commit sincronizado',
              sgs.ler_arquivo(item, 'scripts/grifo.py') == fx.GRIFO)
        sgs.trazer()
        db.session.expire_all()
        item = db.session.get(PromptLibraryItem, lg.item_id)
        check('depois de trazer, devolve o novo', sgs.ler_arquivo(item, 'scripts/grifo.py') == novo)
        check('caminho fora da lista é recusado', _levanta(svc.ErroBiblioteca, sgs.ler_arquivo, item, '../README.md')
              and _levanta(svc.ErroBiblioteca, sgs.ler_arquivo, item, 'nao_existe'))

        nome, conteudo = sgs.zip_da_skill(item)
        nomes = zipfile.ZipFile(io.BytesIO(conteudo)).namelist()
        check('zip com a pasta inteira', nome == 'organizacao-da-inicial.zip'
              and 'organizacao-da-inicial/scripts/grifo.py' in nomes
              and 'organizacao-da-inicial/SKILL.md' in nomes, str(nomes))

        # script_diferente: versão com commit antigo × atual.
        versoes = (PromptLibraryVersion.query.filter_by(item_id=item.id)
                   .order_by(PromptLibraryVersion.versao).all())
        check('versão guarda o commit', all(v.github_commit_sha for v in versoes), str([v.versao for v in versoes]))
        check('script mudou: versão anterior é diferente', len(versoes) >= 2
              and sgs.script_diferente(item, versoes[0].versao) is True)
        check('versão atual não é diferente', sgs.script_diferente(item, versoes[-1].versao) is False)
        check('versão inexistente: falso', sgs.script_diferente(item, 0) is False)

        # Rotas.
        from main import app
        c = app.test_client()
        with c.session_transaction() as sess:
            sess.clear()
            sess['user_id'] = us['lawyer'].id
            sess['law_firm_id'] = firm.id
            sess['user_role'] = us['lawyer'].role
        r = c.get(f'/prompts/{item.id}/arquivo?caminho=scripts/grifo.py')
        check('rota do arquivo: 200 e corpo igual', r.status_code == 200 and r.data == novo, str(r.status_code))
        check('texto inline, text/plain e nosniff', r.headers['Content-Type'].startswith('text/plain; charset=utf-8')
              and r.headers.get('X-Content-Type-Options') == 'nosniff'
              and 'attachment' not in r.headers.get('Content-Disposition', ''))
        check('caminho inexistente: 404', c.get(f'/prompts/{item.id}/arquivo?caminho=nao_existe').status_code == 404)
        check('caminho com ..: 404', c.get(f'/prompts/{item.id}/arquivo?caminho=../README.md').status_code == 404)
        r = c.get(f'/prompts/{item.id}/skill.zip')
        check('skill.zip tem o script', r.status_code == 200 and 'organizacao-da-inicial/scripts/grifo.py'
              in zipfile.ZipFile(io.BytesIO(r.data)).namelist(), str(r.status_code))
        r = c.post(f'/prompts/{item.id}/versoes/{versoes[0].versao}/restaurar')
        with c.session_transaction() as sess:
            avisos = [m for cat, m in sess.get('_flashes', []) if cat == 'warning']
        check('restaurar versão de outro script avisa', any('o script continua o atual' in m for m in avisos), str(avisos))
        # Clone ausente: 404, nunca 500.
        shutil.rmtree(tmp / 'r7' / 'local')
        check('sem a cópia local: 404', c.get(f'/prompts/{item.id}/arquivo?caminho=scripts/grifo.py').status_code == 404)
        check('sem a cópia local, skill.zip: 404', c.get(f'/prompts/{item.id}/skill.zip').status_code == 404)
    finally:
        _restaurar_ambiente(anterior)


# ── seção 8: tela da Biblioteca, fila de aprovação e chip na header ──────────

def test_tela(tmp, firm, us):
    print('\n== Tela: selo, fila de aprovação e chip ==')
    import re
    import subprocess as sp
    import threading
    from sqlalchemy import event
    from app.models import db, PromptLibraryGithub, PromptLibraryItem
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs
    from main import app

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def ligacao_do(item_id):
        db.session.expire_all()
        return PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, item_id=item_id).first()

    def cliente(user):
        c = app.test_client()
        with c.session_transaction() as sess:
            sess.clear()
            sess['user_id'] = user.id
            sess['law_firm_id'] = firm.id
            sess['user_role'] = user.role
            sess['user_name'] = user.name
        return c

    def flashes(c, categoria=None):
        with c.session_transaction() as sess:
            lista = sess.pop('_flashes', [])
        return [m for cat, m in lista if categoria is None or cat == categoria]

    def chip(html):
        m = re.search(r'<a class="module-counter-chip"[^>]*filtro=aguardando[^>]*>.*?</a>', html, re.S)
        return m.group(0) if m else ''

    def versao_do_modal(html):
        m = re.search(r'name="versao" value="(\d+)"', html)
        return int(m.group(1)) if m else None

    def input_comando(html):
        m = re.search(r'<input[^>]*id="plbComando"[^>]*>', html, re.S)
        return m.group(0) if m else ''

    def form_de(it, **mudar):
        dados = {'titulo': it.titulo, 'descricao': it.descricao or '', 'corpo': it.corpo, 'tipo': it.tipo,
                 'area': it.area, 'visibilidade': it.visibilidade}
        dados.update(mudar)
        lista = svc.anexos(it)
        dados['anexo_nome'] = [a['nome'] for a in lista]
        dados['anexo_conteudo'] = [a['conteudo'] for a in lista]
        return dados

    def skill_nova(user, titulo, comando):
        return svc.criar(user, {'titulo': titulo, 'comando': comando, 'descricao': 'Quando triar',
                                'corpo': f'# {titulo}\n\nTexto.\n', 'tipo': 'skill', 'area': 'geral',
                                'visibilidade': 'escritorio', 'anexos': []}, True)

    (tmp / 'r8').mkdir()
    remoto = fx.criar_remoto(tmp / 'r8')
    fx.commit_externo(remoto, {f'{fx.RAIZ}/criacao/assets/petição modelo.docx': fx.DOCX}, 'modelo com acento')
    anterior = _ambiente(remoto, firm.id, tmp / 'r8' / 'local')
    os.environ['SKILLS_GIT_ENVIAR'] = 'true'
    try:
        sgs.trazer()
        admin, lawyer = us['admin'], us['lawyer']
        fap_id = item('fap_juris').id
        org_id = item('organizacao_da_inicial').id
        cri_id = item('criacao').id
        ca, cl = cliente(admin), cliente(lawyer)

        # Cliente git: listagem com tamanho, sem ler blob.
        lg = ligacao_do(org_id)
        repo = sgs._repositorio(sgs.configuracao())
        com_tamanho = repo.arquivos_com_tamanho(lg.commit_sha, f'{fx.RAIZ}/organizacao-da-inicial')
        check('ls-tree -l: sha e tamanho', com_tamanho.get('scripts/grifo.py')
              == (json.loads(lg.arquivos_json)['scripts/grifo.py'], len(fx.GRIFO)), str(com_tamanho))
        ler_original = gc.RepositorioSkills.ler

        def _nao_ler(*a, **k):
            raise AssertionError('leu o blob inteiro')
        gc.RepositorioSkills.ler = _nao_ler
        try:
            lista = sgs.arquivos_da_skill(item('criacao'))
        except AssertionError:
            lista = None
        finally:
            gc.RepositorioSkills.ler = ler_original
        por = {a['caminho']: a for a in lista or []}
        check('arquivos_da_skill não lê os blobs', lista is not None)
        check('editável pelo nome: Modelo sim; Planilha e .docx não',
              por.get('Modelo', {}).get('editavel') is True and por.get('Planilha', {}).get('editavel') is False
              and por.get('assets/modelo.docx', {}).get('editavel') is False
              and por.get('assets/modelo.docx', {}).get('tamanho') == len(fx.DOCX), str(por))

        # Índice sem pedido.
        html = cl.get('/prompts/?aba=escritorio').get_data(as_text=True)
        check('selo no card', 'No Claude do escritório · GitHub' in html)
        check('lawyer: sem chip', not chip(html))
        check('lawyer: sem "Sincronizar agora"', 'Sincronizar agora' not in html)
        html = ca.get('/prompts/?aba=escritorio').get_data(as_text=True)
        check('admin sem pedido: sem chip', not chip(html))
        check('admin: "Sincronizar agora"', 'Sincronizar agora' in html)

        # Lawyer salva skill publicada: vira pedido, aviso sem alarde.
        n = fx.contar_commits(remoto)
        r = cl.post(f'/prompts/{fap_id}/editar',
                    data=form_de(item('fap_juris'), corpo=item('fap_juris').corpo + 'Texto do lawyer.\n'))
        check('lawyer salva: redireciona', r.status_code == 302, str(r.status_code))
        check('salvar do lawyer: "Aguardando aprovação…" como info',
              'Aguardando aprovação de um administrador' in flashes(cl, 'info'))
        check('salvar do lawyer: nenhum commit', fx.contar_commits(remoto) == n)

        html = ca.get('/prompts/?aba=escritorio').get_data(as_text=True)
        bloco = chip(html)
        check('admin com 1 pedido: chip com o badge 1', 'bi-box-seam' in bloco and '>1<' in bloco
              and 'text-bg-warning' in bloco and 'Skills' in bloco, bloco[:300])
        html = cl.get('/prompts/?aba=escritorio').get_data(as_text=True)
        check('lawyer com pedido aberto: sem chip', not chip(html))
        check('card mostra aguardando', 'Aguardando aprovação de um administrador' in html)
        html = ca.get('/prompts/?aba=escritorio&filtro=aguardando').get_data(as_text=True)
        check('filtro "aguardando" chega à tela', 'filtro: "aguardando"' in html and 'data-filtro="pedido"' in html)

        # Lawyer não aprova.
        r = cl.post(f'/prompts/{fap_id}/aprovar', data={'versao': item('fap_juris').versao})
        check('lawyer aprova: redireciona com flash de permissão', r.status_code == 302
              and any('Só administradores' in m for m in flashes(cl, 'danger')))
        check('lawyer aprova: nada muda', ligacao_do(fap_id).pedido_estado == 'aguardando'
              and fx.contar_commits(remoto) == n)

        # Admin abre o pedido; o lawyer edita depois; aprovar o que foi visto é recusado.
        html = ca.get(f'/prompts/{fap_id}/editar').get_data(as_text=True)
        check('admin vê Aprovar e Recusar', 'Aprovar' in html and 'Recusar' in html)
        check('modal com a diferença em <pre>',
              re.search(r'<pre[^>]*>(?:(?!</pre>).)*\+Texto do lawyer\.', html, re.S) is not None)
        vista = versao_do_modal(html)
        check('modal leva a versão exibida', vista == item('fap_juris').versao, str(vista))
        svc.editar(item('fap_juris'), lawyer, {'corpo': item('fap_juris').corpo + 'Mais do lawyer.\n'})
        versao_depois = item('fap_juris').versao
        r = ca.post(f'/prompts/{fap_id}/aprovar', data={'versao': vista})
        check('versão mudou depois do GET: flash danger', r.status_code == 302
              and any('mudou depois' in m for m in flashes(ca, 'danger')))
        check('versão mudou: nada enviado, pedido aguardando', fx.contar_commits(remoto) == n
              and ligacao_do(fap_id).pedido_estado == 'aguardando' and item('fap_juris').versao == versao_depois)
        for ruim in ({}, {'versao': 'abc'}, {'versao': ''}):
            r = ca.post(f'/prompts/{fap_id}/aprovar', data=ruim)
            check(f'versão inválida {ruim}: flash danger e nada muda', r.status_code == 302
                  and flashes(ca, 'danger') and fx.contar_commits(remoto) == n
                  and ligacao_do(fap_id).pedido_estado == 'aguardando')

        vista = versao_do_modal(ca.get(f'/prompts/{fap_id}/editar').get_data(as_text=True))
        r = ca.post(f'/prompts/{fap_id}/aprovar', data={'versao': vista})
        check('admin aprova: pedido encerrado e enviado', ligacao_do(fap_id).pedido_estado == 'nenhum'
              and fx.contar_commits(remoto) == n + 1, ligacao_do(fap_id).pedido_estado)
        check('aprovar: flash de sucesso', bool(flashes(ca, 'success')))
        check('sem pedido: chip some', not chip(ca.get('/prompts/').get_data(as_text=True)))

        # Recusar.
        svc.editar(item('fap_juris'), lawyer, {'corpo': item('fap_juris').corpo + 'Pedido ruim.\n'})
        r = ca.post(f'/prompts/{fap_id}/recusar', data={'motivo': '  '})
        check('recusar sem motivo: danger e nada muda', bool(flashes(ca, 'danger'))
              and ligacao_do(fap_id).pedido_estado == 'aguardando')
        r = cl.post(f'/prompts/{fap_id}/recusar', data={'motivo': 'x'})
        check('lawyer não recusa', bool(flashes(cl, 'danger')) and ligacao_do(fap_id).pedido_estado == 'aguardando')
        r = ca.post(f'/prompts/{fap_id}/recusar', data={'motivo': 'Texto fora do padrão'})
        check('admin recusa', ligacao_do(fap_id).pedido_estado == 'recusado' and bool(flashes(ca, 'success')))
        html = cl.get(f'/prompts/{fap_id}/editar').get_data(as_text=True)
        check('quem pediu vê o motivo', 'Pedido recusado: Texto fora do padrão' in html)

        # Editor de skill sincronizada.
        html = cl.get(f'/prompts/{org_id}/editar').get_data(as_text=True)
        inp = input_comando(html)
        check('comando desabilitado', 'disabled' in inp, inp)
        check('dica do comando', 'É o nome da skill no Claude; não muda enquanto estiver publicada' in html)
        check('scripts/grifo.py listado com link para o arquivo', 'scripts/grifo.py' in html
              and f'/prompts/{org_id}/arquivo?caminho=scripts' in html)
        check('selo "alterado só pelo GitHub"', 'alterado só pelo GitHub' in html)
        check('estado no editor', 'No Claude do escritório' in html)
        cfg_ssh = sgs.Config(remote='git@github-skills:advrodriguez/skills-intellexia.git', branch='main',
                             pasta=fx.RAIZ, law_firm_id=firm.id, enviar=True, local=tmp)
        check('link do GitHub derivado do remoto', sgs.url_github(cfg_ssh, 'fap-juris')
              == f'https://github.com/advrodriguez/skills-intellexia/tree/main/{fx.RAIZ}/fap-juris')
        check('remoto local: sem link', sgs.url_github(sgs.configuracao(), 'fap-juris') is None
              and 'Abrir no GitHub' not in html)
        check('lawyer não vê Despublicar nem Aprovar', 'Despublicar' not in html and 'plbAprovar' not in html)

        # Arquivo com acento no nome: download seguro, nunca 500.
        r = cl.get(f'/prompts/{cri_id}/arquivo', query_string={'caminho': 'assets/petição modelo.docx'})
        cd = r.headers.get('Content-Disposition', '')
        check('nome com acento: attachment com filename* UTF-8', r.status_code == 200 and 'attachment' in cd
              and "filename*=UTF-8''peti%C3%A7%C3%A3o" in cd and r.data == fx.DOCX, f'{r.status_code} {cd}')

        # Salvar de admin: o estado do envio, sem alarde.
        r = ca.post(f'/prompts/{org_id}/editar', data=form_de(item('organizacao_da_inicial'),
                                                                corpo=item('organizacao_da_inicial').corpo
                                                                + 'Ajuste do admin.\n'))
        check('salvar do admin: "No Claude do escritório"', r.status_code == 302
              and 'No Claude do escritório' in flashes(ca, 'info'))
        os.environ['SKILLS_GIT_ENVIAR'] = 'false'
        r = ca.post(f'/prompts/{org_id}/editar', data=form_de(item('organizacao_da_inicial'),
                                                                corpo=item('organizacao_da_inicial').corpo
                                                                + 'Outro ajuste.\n'))
        check('salvar com envio desligado: aviso', r.status_code == 302
              and 'Publicação desligada neste ambiente' in flashes(ca, 'info'))
        html = ca.get(f'/prompts/{org_id}/editar').get_data(as_text=True)
        check('editor mostra "Publicação desligada"', 'Publicação desligada neste ambiente' in html)
        os.environ['SKILLS_GIT_ENVIAR'] = 'true'

        # Publicar skill nova: pedido do lawyer, aprovação do admin.
        nova_id = skill_nova(lawyer, 'Triagem nova', 'triagem_nova').id
        html = cl.get(f'/prompts/{nova_id}/editar').get_data(as_text=True)
        check('lawyer: "Pedir publicação…"', 'Pedir publicação no Claude do escritório' in html
              and 'No Claude do escritório · GitHub' not in html)
        html = ca.get(f'/prompts/{nova_id}/editar').get_data(as_text=True)
        check('admin: "Publicar…"', 'Publicar no Claude do escritório' in html and 'Pedir publicação' not in html)
        cl.post(f'/prompts/{nova_id}/publicar')
        lg = ligacao_do(nova_id)
        check('pedido de skill nova aguardando', lg is not None and lg.pasta is None
              and lg.pedido_estado == 'aguardando' and bool(flashes(cl, 'success')))
        html = ca.get(f'/prompts/{nova_id}/editar').get_data(as_text=True)
        vista = versao_do_modal(html)
        check('skill nova: modal com a diferença', vista is not None and '+# Triagem nova' in html)
        ca.post(f'/prompts/{nova_id}/aprovar', data={'versao': vista})
        lg = ligacao_do(nova_id)
        check('aprovada: pasta criada no GitHub', lg is not None and lg.pasta == 'triagem-nova'
              and fx.ler_remoto(remoto, f'{fx.RAIZ}/triagem-nova/SKILL.md') is not None,
              f'{lg and lg.pasta} {flashes(ca)}')

        # Despublicar.
        html = ca.get(f'/prompts/{nova_id}/editar').get_data(as_text=True)
        check('admin vê Despublicar com os arquivos', 'Despublicar' in html and 'plbDespublicar' in html)
        cl.post(f'/prompts/{nova_id}/despublicar')
        check('lawyer não despublica', bool(flashes(cl, 'danger')) and ligacao_do(nova_id) is not None)
        ca.post(f'/prompts/{nova_id}/despublicar')
        check('admin despublica', ligacao_do(nova_id) is None
              and fx.ler_remoto(remoto, f'{fx.RAIZ}/triagem-nova/SKILL.md') is None and bool(flashes(ca, 'success')))

        # Sincronizar agora.
        cl.post('/prompts/github/sincronizar')
        check('lawyer não sincroniza', bool(flashes(cl, 'danger')))
        fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/teses.md': b'Tese nova\n'}, 'tese nova')
        ca.post('/prompts/github/sincronizar')
        check('admin sincroniza', bool(flashes(ca, 'success'))
              and any(a['nome'] == 'teses.md' for a in svc.anexos(item('fap_juris'))))

        # A tela só traz: envio pendente fica para o cron, sem push na requisição.
        lg_org = ligacao_do(org_id)
        lg_org.estado = 'pendente'
        db.session.commit()
        pushes = []
        enviar_original = gc.RepositorioSkills.enviar

        def _espiar_envio(self, *a, **k):
            pushes.append(a)
            return enviar_original(self, *a, **k)
        gc.RepositorioSkills.enviar = _espiar_envio
        n = fx.contar_commits(remoto)
        try:
            ca.post('/prompts/github/sincronizar')
        finally:
            gc.RepositorioSkills.enviar = enviar_original
        infos = flashes(ca, 'info')
        check('sincronizar na tela: nenhum push com linha pendente', not pushes and fx.contar_commits(remoto) == n
              and ligacao_do(org_id).estado == 'pendente', str(pushes))
        check('sincronizar na tela: avisa os envios pendentes',
              any('1 envio(s) pendente(s) seguem na próxima rodada automática' in m for m in infos), str(infos))
        resumo = sgs.rodada_completa()
        check('rodada do cron reenvia o pendente', resumo.get('enviadas') == 1 and ligacao_do(org_id).estado == 'ok',
              str(resumo))

        # Diferença do pedido com teto de linhas e de bytes.
        longa = skill_nova(lawyer, 'Longa', 'longa')
        longa.corpo = ''.join(f'linha {k}\n' for k in range(3000))
        db.session.commit()
        dif = sgs.diferenca_do_pedido(longa)
        check('diferença cortada em linhas', dif.count('\n') <= sgs.DIFERENCA_MAX_LINHAS + 1
              and 'diferença cortada' in dif.splitlines()[-1], str(dif.count('\n')))
        longa.corpo = ''.join('ç' * 1500 + '\n' for _ in range(100))
        db.session.commit()
        dif = sgs.diferenca_do_pedido(longa)
        check('diferença cortada em bytes', len(dif.encode('utf-8')) <= sgs.DIFERENCA_MAX_BYTES + 500
              and 'diferença cortada' in dif.splitlines()[-1], str(len(dif.encode('utf-8'))))
        pequena = sgs.diferenca_do_pedido(item('fap_juris'))
        check('diferença pequena não é cortada', 'diferença cortada' not in pequena)
        svc.arquivar(longa, lawyer)

        # Autor da skill publicada: o escritório, na tela e no MCP.
        def card(html, item_id):
            m = re.search(rf'<article class="plb-card[^"]*" id="item-{item_id}".*?</article>', html, re.S)
            return m.group(0) if m else ''
        html = ca.get('/prompts/?aba=escritorio').get_data(as_text=True)
        c_org = card(html, org_id)
        check('card da skill publicada: autor "Escritório"', 'Escritório' in c_org
              and 'Ex-integrante' not in c_org, c_org[:200])
        from mcp_server.tools import prompt_library as tools_mcp
        de = {i['titulo']: i['de'] for i in tools_mcp.biblioteca_prompts_handler(firm.id, lawyer.id)['itens']}
        check('MCP: "de" da skill publicada é "Escritório"', de.get(item('organizacao_da_inicial').titulo)
              == 'Escritório', str(de))

        # Arquivar skill publicada: confirmação diz que sai do Claude e lista o que só está no GitHub.
        conf = re.search(r'data-acao="/prompts/%d/arquivar" data-confirmar="([^"]*)"' % org_id, c_org)
        texto_conf = conf.group(1) if conf else ''
        check('arquivar publicada: confirmação fala do Claude do escritório e do GitHub',
              'Ela sai do Claude do escritório' in texto_conf and 'apagados do GitHub' in texto_conf, texto_conf)
        check('arquivar publicada: lista os arquivos só no GitHub', 'scripts/grifo.py' in texto_conf
              and 'teses/trajeto.md' not in texto_conf, texto_conf)
        c_cri = card(html, cri_id)
        check('lista do .docx e da Planilha, não do Modelo', 'assets/modelo.docx' in c_cri and 'Planilha' in c_cri
              and 'Modelo,' not in c_cri.split('só existem no GitHub')[-1].split('"')[0])
        html_l = cl.get('/prompts/?aba=escritorio').get_data(as_text=True)
        check('lawyer: sem Arquivar na skill publicada', f'/prompts/{org_id}/arquivar' not in card(html_l, org_id)
              and 'Arquivar' not in card(html_l, org_id))
        cfg = sgs.configuracao()
        pronto, soltar = threading.Event(), threading.Event()

        def segurar():
            with sgs.trava(cfg, esperar=True):
                pronto.set()
                soltar.wait(10)
        t = threading.Thread(target=segurar)
        t.start()
        pronto.wait(5)
        try:
            ca.post('/prompts/github/sincronizar')
            msgs = flashes(ca)
        finally:
            soltar.set()
            t.join()
        check('trava ocupada: "sincronização em andamento"', any('sincronização em andamento' in m for m in msgs),
              str(msgs))

        # Sem N+1 na listagem: mais itens não somam consultas.
        contador = [0]

        def contar(*a, **k):
            contador[0] += 1
        event.listen(db.engine, 'before_cursor_execute', contar)
        try:
            ca.get('/prompts/')
            contador[0] = 0
            ca.get('/prompts/')
            antes = contador[0]
            for k in range(6):
                skill_nova(lawyer, f'Extra {k}', f'extra_{k}')
            svc.editar(item('organizacao_da_inicial'), lawyer, {'corpo': 'Pedido de novo.\n'})
            ca.get('/prompts/')
            contador[0] = 0
            ca.get('/prompts/')
            depois = contador[0]
        finally:
            event.remove(db.engine, 'before_cursor_execute', contar)
        check('índice sem consulta por item', depois - antes < 3, f'{antes} → {depois}')

        # Recurso desligado: nada do GitHub e nenhum subprocess.
        check('há pedido aberto antes de desligar', sgs.pedidos_pendentes(firm.id) >= 1)
        os.environ['SKILLS_GIT_REMOTE'] = ''
        chamadas = []
        popen = sp.Popen

        class Espiao(popen):
            def __init__(self, *a, **k):
                chamadas.append(a)
                super().__init__(*a, **k)
        sp.Popen = Espiao
        try:
            paginas = {
                'índice admin': ca.get('/prompts/?aba=escritorio').get_data(as_text=True),
                'filtro admin': ca.get('/prompts/?aba=escritorio&filtro=aguardando').get_data(as_text=True),
                'editor sincronizado': ca.get(f'/prompts/{org_id}/editar').get_data(as_text=True),
                'editor lawyer': cl.get(f'/prompts/{fap_id}/editar').get_data(as_text=True),
                'skill nova': cl.get(f'/prompts/{skill_nova(lawyer, "Outra", "outra").id}/editar').get_data(as_text=True),
            }
        finally:
            sp.Popen = popen
        for nome, h in paginas.items():
            achados = [t for t in ('GitHub', 'mc-label">Skills', 'data-filtro="pedido"', 'Sincronizar agora', 'Pedir publicação',
                                   'Publicar no Claude', 'Claude do escritório', 'plbAprovar') if t in h]
            check(f'desligado ({nome}): nada do GitHub', not achados, str(achados))
        check('desligado: comando editável', 'disabled' not in input_comando(paginas['editor sincronizado']))
        check('desligado: nenhum subprocess', not chamadas, str(chamadas[:2]))
        os.environ['SKILLS_GIT_LAW_FIRM_ID'] = str(firm.id + 999)
        os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
        h = ca.get('/prompts/?aba=escritorio').get_data(as_text=True)
        check('outro escritório: nada do GitHub', 'GitHub' not in h and not chip(h))
    finally:
        _restaurar_ambiente(anterior)


# ── seção 9: conector MCP sem duplicar a skill ───────────────────────────────

def test_conector(tmp, firm, us):
    print('\n== Conector MCP: skill sincronizada não vira comando ==')
    from main import app
    from mcp_server import prompt_library as pl
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs

    claims = {'user_id': us['lawyer'].id, 'law_firm_id': firm.id}
    solto = svc.criar(us['admin'], {'titulo': 'Prompt solto', 'corpo': 'texto {{x}}',
                                    'visibilidade': 'escritorio', 'tipo': 'prompt'})
    nome_solto = svc.nome_comando(solto)

    (tmp / 'r9').mkdir()
    remoto = fx.criar_remoto(tmp / 'r9')
    anterior = _ambiente(remoto, firm.id, tmp / 'r9' / 'local')
    try:
        os.environ.pop('SKILLS_GIT_REMOTE')
        nomes = {p.name for p in pl._prompts_do_usuario(app, claims)}
        check('recurso desligado: lista o prompt solto', nome_solto in nomes, str(nomes))
        os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
        sgs.trazer()
        nomes = {p.name for p in pl._prompts_do_usuario(app, claims)}
        check('skill sincronizada fora do prompts/list', 'escritorio_skill_fap_juris' not in nomes, str(nomes))
        check('prompt não sincronizado continua listado', nome_solto in nomes, str(nomes))
        check('prompts/get da skill sincronizada: como nome inexistente',
              pl._renderizar(app, claims, 'escritorio_skill_fap_juris', {}) is None
              and pl._renderizar(app, claims, 'escritorio_skill_inexistente', {}) is None)
        check('prompts/get do prompt solto responde', pl._renderizar(app, claims, nome_solto, {'x': '1'}) is not None)
        check('item_por_comando ainda acha a skill',
              svc.item_por_comando(us['lawyer'], 'escritorio_skill_fap_juris') is not None)
        check('biblioteca_prompts (visiveis) ainda traz a skill',
              any(i.slug == 'fap_juris' for i in svc.visiveis(us['lawyer']).all()))
    finally:
        _restaurar_ambiente(anterior)


# ── seção 10: revisão final (salvar pelo navegador, robustez, envio retomado) ─

def _clientes(app, firm):
    def cliente(user):
        c = app.test_client()
        with c.session_transaction() as sess:
            sess.clear()
            sess['user_id'] = user.id
            sess['law_firm_id'] = firm.id
            sess['user_role'] = user.role
            sess['user_name'] = user.name
        return c

    def flashes(c, categoria=None):
        with c.session_transaction() as sess:
            lista = sess.pop('_flashes', [])
        return [m for cat, m in lista if categoria is None or cat == categoria]

    return cliente, flashes


def _parser_descarta_1a_quebra() -> bool:
    """O ``html.parser`` desta versão do Python já descarta a quebra de linha
    logo depois de ``<textarea>``, como o navegador?"""
    from html.parser import HTMLParser

    class P(HTMLParser):
        texto = ''

        def handle_data(self, data):
            self.texto += data
    p = P()
    p.feed('<textarea>\nx</textarea>')
    p.close()
    return p.texto == 'x'


def _formulario_como_navegador(html: str, form_id: str) -> list[tuple[str, str]]:
    """Os pares que o navegador manda ao enviar o formulário ``form_id``: campos
    habilitados, checkbox/radio marcados, ``<select>`` na opção escolhida e
    ``<textarea>`` sem a quebra de linha inicial (regra do HTML) e com as quebras
    de linha em CRLF (como todo navegador manda)."""
    from html.parser import HTMLParser
    descartar = not _parser_descarta_1a_quebra()

    class Form(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.dentro, self.pares, self.textarea, self.select = False, [], None, None
            self.modelos = 0  # dentro de <template>: inerte, o navegador não envia

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == 'form':
                self.dentro = a.get('id') == form_id
                return
            if tag == 'template':
                self.modelos += 1
                return
            if not self.dentro or self.modelos or 'disabled' in a or a.get('form') not in (None, form_id):
                return
            nome = a.get('name')
            if tag == 'input' and nome:
                tipo = (a.get('type') or 'text').lower()
                if tipo in ('submit', 'button', 'file', 'reset'):
                    return
                if tipo in ('checkbox', 'radio') and 'checked' not in a:
                    return
                self.pares.append((nome, a.get('value') or ('on' if tipo in ('checkbox', 'radio') else '')))
            elif tag == 'textarea' and nome:
                self.textarea = [nome, '']
            elif tag == 'select' and nome:
                self.select = [nome, None, None]
            elif tag == 'option' and self.select is not None:
                if self.select[2] is None:
                    self.select[2] = a.get('value')
                if 'selected' in a:
                    self.select[1] = a.get('value')

        def handle_endtag(self, tag):
            if tag == 'form':
                self.dentro = False
            elif tag == 'template':
                self.modelos -= 1
            elif tag == 'textarea' and self.textarea is not None:
                nome, valor = self.textarea
                if descartar and valor.startswith('\n'):
                    valor = valor[1:]
                self.pares.append((nome, valor.replace('\n', '\r\n')))
                self.textarea = None
            elif tag == 'select' and self.select is not None:
                nome, escolhido, primeiro = self.select
                self.pares.append((nome, escolhido if escolhido is not None else primeiro or ''))
                self.select = None

        def handle_data(self, data):
            if self.textarea is not None:
                self.textarea[1] += data

    f = Form()
    f.feed(html)
    f.close()
    return f.pares


def test_salvar_pelo_navegador(tmp, firm, us):
    print('\n== Salvar pelo navegador sem mexer: nada muda ==')
    from werkzeug.datastructures import MultiDict
    from app.models import db, PromptLibraryGithub, PromptLibraryItem, PromptLibraryVersion
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs
    from main import app

    cliente, flashes = _clientes(app, firm)

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def n_versoes():
        return PromptLibraryVersion.query.filter_by(law_firm_id=firm.id).count()

    # Normalização no serviço (vale para tela, MCP e restaurar).
    v = svc._validar({'titulo': 'T', 'corpo': 'a\r\nb\rc\n', 'anexos': [{'nome': 'x.md', 'conteudo': '1\r\n2\r'}]})
    check('CRLF e CR viram LF no corpo e nos anexos', v['corpo'] == 'a\nb\nc\n'
          and v['anexos'][0]['conteudo'] == '1\n2\n', repr(v))
    texto = '\nLinha 1\r\n\r\nLinha 2\n'
    sem_cr = svc._validar({'titulo': 'T', 'corpo': texto})['corpo']
    check('normalizar não mexe em mais nada', sem_cr == '\nLinha 1\n\nLinha 2\n', repr(sem_cr))

    (tmp / 'r10').mkdir()
    remoto = fx.criar_remoto(tmp / 'r10')
    notas = '\n# Notas\n\nLinha 1\nLinha 2 com <tag> & "aspas"\n'
    fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/referencias/notas.md': notas.encode()}, 'notas')
    anterior = _ambiente(remoto, firm.id, tmp / 'r10' / 'local')
    os.environ['SKILLS_GIT_ENVIAR'] = 'true'
    try:
        sgs.trazer()
        fap = item('fap_juris')
        corpo, anexos_antes = fap.corpo, svc.anexos(fap)
        check('skill começa com linha em branco (como as reais)', corpo.startswith('\n'), repr(corpo[:10]))
        ca, cl = cliente(us['admin']), cliente(us['lawyer'])

        for nome, c, user in (('admin', ca, us['admin']), ('lawyer', cl, us['lawyer'])):
            html = c.get(f'/prompts/{fap.id}/editar').get_data(as_text=True)
            pares = _formulario_como_navegador(html, 'plbEditor')
            corpo_form = dict(pares).get('corpo', '')
            check(f'{nome}: o corpo do formulário é o do item (linha em branco inicial mantida)',
                  corpo_form.replace('\r\n', '\n') == corpo, repr(corpo_form[:30]))
            anexos_form = [p[1].replace('\r\n', '\n') for p in pares if p[0] == 'anexo_conteudo']
            check(f'{nome}: anexos do formulário iguais aos do item',
                  anexos_form == [a['conteudo'] for a in anexos_antes], repr(anexos_form))
            check(f'{nome}: o navegador manda CRLF', '\r\n' in corpo_form)
            n_commits, n_v = fx.contar_commits(remoto), n_versoes()
            r = c.post(f'/prompts/{fap.id}/editar', data=MultiDict(pares))
            check(f'{nome}: salvar sem mexer redireciona', r.status_code == 302, str(r.status_code))
            flashes(c)
            fap = item('fap_juris')
            lg = PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, item_id=fap.id).first()
            check(f'{nome}: nenhum commit no GitHub', fx.contar_commits(remoto) == n_commits)
            check(f'{nome}: nenhuma versão nova', n_versoes() == n_v and fap.versao == 1, f'{fap.versao}')
            check(f'{nome}: texto e anexos byte a byte', fap.corpo == corpo and svc.anexos(fap) == anexos_antes)
            check(f'{nome}: nenhum pedido aberto', lg.pedido_estado == 'nenhum' and lg.estado == 'ok',
                  f'{lg.pedido_estado} {lg.estado}')
        check('SKILL.md no GitHub intacto', fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md')
              == fx.SKILL_FAP_JURIS.encode())

        # Uma edição de verdade pelo navegador: o resto do arquivo continua em LF.
        html = ca.get(f'/prompts/{fap.id}/editar').get_data(as_text=True)
        pares = [(k, v.replace('Texto.', 'Texto editado.') if k == 'corpo' else v)
                 for k, v in _formulario_como_navegador(html, 'plbEditor')]
        ca.post(f'/prompts/{fap.id}/editar', data=MultiDict(pares))
        enviado = fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') or b''
        check('edição pelo navegador: SKILL.md sem CR e com a linha em branco depois do frontmatter',
              b'\r' not in enviado and b'---\n\n# FAP Juris' in enviado and b'Texto editado.' in enviado,
              repr(enviado[:120]))
        check('edição só no SKILL.md: anexo não reescrito',
              fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/referencias/notas.md') == notas.encode())

        # Arquivo com CRLF no GitHub: sem edição, nada é reescrito.
        crlf = fx.SKILL_FAP_JURIS.replace('\n', '\r\n').replace('Texto.', 'Texto editado.')
        fx.commit_externo(remoto, {f'{fx.RAIZ}/fap-juris/SKILL.md': crlf.encode()}, 'crlf')
        sgs.trazer()
        fap = item('fap_juris')
        n_commits = fx.contar_commits(remoto)
        check('GitHub com CRLF: reenvio sem edição não faz commit', sgs.enviar(fap, us['admin']) == 'ok'
              and fx.contar_commits(remoto) == n_commits)
    finally:
        _restaurar_ambiente(anterior)


def test_robustez_do_trazer(tmp, firm, us):
    print('\n== Trazer: uma pasta ruim não para a rodada; nada é arquivado em massa ==')
    from sqlalchemy.exc import DataError
    from app.models import db, PromptLibraryGithub, PromptLibraryGithubControle, PromptLibraryItem
    from app.services import skills_github_service as sgs

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def ligacao(pasta):
        return PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, pasta=pasta).first()

    def controle():
        db.session.expire_all()
        return db.session.get(PromptLibraryGithubControle, firm.id)

    def skill_md(nome, texto='Texto'):
        return f'---\nname: {nome}\ndescription: {nome}\n---\n\n# {nome}\n\n{texto}\n'.encode()

    (tmp / 'r11').mkdir()
    remoto = fx.criar_remoto(tmp / 'r11')
    anterior = _ambiente(remoto, firm.id, tmp / 'r11' / 'local')
    try:
        sgs.trazer()
        longa = 'a' * 70
        fx.commit_externo(remoto, {f'{fx.RAIZ}/{longa}/SKILL.md': skill_md(longa),
                                   f'{fx.RAIZ}/depois/SKILL.md': skill_md('depois'),
                                   f'{fx.RAIZ}/bomba/SKILL.md': skill_md('bomba'),
                                   f'{fx.RAIZ}/fap-juris/SKILL.md':
                                       fx.SKILL_FAP_JURIS.replace('Texto.', 'Texto novo.').encode()}, 'várias')
        original = sgs._pasta_nova

        def pasta_nova_com_erro(repo, cfg, commit, pasta, arquivos):
            if pasta == 'bomba':
                raise DataError('INSERT ...', {}, Exception('Data too long for column'))
            return original(repo, cfg, commit, pasta, arquivos)
        sgs._pasta_nova = pasta_nova_com_erro
        try:
            r = sgs.trazer()
        except Exception as e:  # noqa: BLE001
            r = {'erros': [f'a rodada parou: {e!r}'], 'novas': 0, 'atualizadas': 0, 'head': ''}
        finally:
            sgs._pasta_nova = original
        erros = ' | '.join(r['erros'])
        check('pasta de 70 caracteres: erro legível', f'{longa[:60]}' in erros and 'mais de 64 caracteres' in erros,
              erros)
        check('erro de banco numa pasta: só ela', 'bomba' in erros and 'DataError' in erros
              and 'Data too long' not in erros, erros)
        check('as outras pastas sincronizam', item('depois') is not None and 'Texto novo.' in item('fap_juris').corpo
              and r['novas'] == 1 and r['atualizadas'] == 1, str(r))
        check('controle avança o head', controle().head == r['head'] and 'bomba' in (controle().mensagem or ''))
        r = sgs.trazer()
        check('rodada seguinte tenta a pasta de novo (sem o erro injetado)',
              item('bomba') is not None and not any('bomba' in e for e in r['erros']), str(r['erros']))

        # Erro ao arquivar uma pasta que sumiu: as outras seguem.
        fx.commit_externo(remoto, {f'{fx.RAIZ}/depois/SKILL.md': None,
                                   f'{fx.RAIZ}/fap-juris/SKILL.md':
                                       fx.SKILL_FAP_JURIS.replace('Texto.', 'Texto de novo.').encode()}, 'some depois')
        original_sumiu = sgs._pasta_sumiu

        def sumiu_com_erro(lg):
            raise DataError('DELETE ...', {}, Exception('deadlock'))
        sgs._pasta_sumiu = sumiu_com_erro
        try:
            r = sgs.trazer()
        except Exception as e:  # noqa: BLE001
            r = {'erros': [f'a rodada parou: {e!r}'], 'arquivadas': 0}
        finally:
            sgs._pasta_sumiu = original_sumiu
        check('erro ao arquivar: registrado, nada arquivado', r['arquivadas'] == 0 and ligacao('depois') is not None
              and any('depois' in e and 'arquivar' in e for e in r['erros']), str(r['erros']))
        check('erro ao arquivar: as outras pastas seguem', 'Texto de novo.' in item('fap_juris').corpo)
        r = sgs.trazer()
        check('rodada seguinte arquiva', r['arquivadas'] == 1 and ligacao('depois') is None, str(r))

        # SKILLS_GIT_PATH errado: nada é arquivado.
        fx.commit_externo(remoto, {f'{fx.RAIZ}/{longa}/SKILL.md': None}, 'tira a pasta longa')
        ligadas = len(sgs.ids_sincronizados(firm.id))
        os.environ['SKILLS_GIT_PATH'] = 'plugins/intellexia/skils'
        try:
            r = sgs.trazer()
        finally:
            os.environ['SKILLS_GIT_PATH'] = fx.RAIZ
        check('pasta das skills inexistente: nada arquivado', r['arquivadas'] == 0
              and len(sgs.ids_sincronizados(firm.id)) == ligadas, str(r))
        check('pasta das skills inexistente: erro no controle', 'não encontrada no GitHub — nada foi arquivado'
              in (controle().mensagem or ''), controle().mensagem)
        r = sgs.trazer()
        check('caminho certo de novo: sem erro', not r['erros'] and not controle().mensagem, str(r))

        # Mais da metade some de uma vez: nada é arquivado.
        pastas = sorted(lg.pasta for lg in PromptLibraryGithub.query.filter(
            PromptLibraryGithub.law_firm_id == firm.id, PromptLibraryGithub.pasta.isnot(None)))
        metade_mais_um = pastas[:len(pastas) // 2 + 1]
        apagar = {}
        for p in metade_mais_um:
            for c in sgs._repositorio(sgs.configuracao()).arquivos(r['head'], f'{fx.RAIZ}/{p}'):
                apagar[f'{fx.RAIZ}/{p}/{c}'] = None
        fx.commit_externo(remoto, apagar, 'some a maioria')
        r = sgs.trazer()
        check('mais da metade sumiu: nada arquivado', r['arquivadas'] == 0
              and len(sgs.ids_sincronizados(firm.id)) == len(pastas), f'{r} {pastas}')
        check('mais da metade sumiu: erro no controle', 'sumiram do GitHub de uma vez' in (controle().mensagem or ''),
              controle().mensagem)
    finally:
        _restaurar_ambiente(anterior)


def test_envio_retomado(tmp, firm, us):
    print('\n== Envio: retomado pelo cron, prazo da tela, ordem das travas, versão do publicar ==')
    import re
    import time
    from sqlalchemy import event
    from app.models import db, PromptLibraryGithub, PromptLibraryItem
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs
    from main import app

    cliente, flashes = _clientes(app, firm)

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def ligacao_do(item_id):
        db.session.expire_all()
        return PromptLibraryGithub.query.filter_by(law_firm_id=firm.id, item_id=item_id).first()

    def mais(slug, texto, user=None):
        it = item(slug)
        return svc.editar(it, user or us['admin'], {'corpo': it.corpo + texto})

    (tmp / 'r12').mkdir()
    remoto = fx.criar_remoto(tmp / 'r12')
    plugin = 'plugins/intellexia/.claude-plugin/plugin.json'
    anterior = _ambiente(remoto, firm.id, tmp / 'r12' / 'local')
    os.environ['SKILLS_GIT_ENVIAR'] = 'true'
    try:
        sgs.trazer()
        fap_id = item('fap_juris').id

        # M8 caso 1: plugin.json sem versão (problema do GitHub fora da pasta).
        fx.commit_externo(remoto, {plugin: b'{\n  "name": "intellexia"\n}\n'}, 'plugin sem versão')
        n = fx.contar_commits(remoto)
        fap = mais('fap_juris', 'Edição A.\n')
        lg = ligacao_do(fap_id)
        check('plugin.json sem versão: erro do GitHub, nada enviado', fx.contar_commits(remoto) == n
              and sgs.ERRO_DO_GITHUB in (lg.mensagem or '') and lg.versao_publicada < fap.versao,
              f'{lg.estado} {lg.mensagem}')
        sgs.trazer()
        lg = ligacao_do(fap_id)
        check('trazer limpa o erro e deixa a edição pendente (não ok)', lg.estado == 'pendente'
              and sgs.ERRO_DO_GITHUB not in (lg.mensagem or ''), f'{lg.estado} {lg.mensagem}')
        fx.commit_externo(remoto, {plugin: fx.PLUGIN_JSON.encode()}, 'plugin consertado')
        sgs.enviar_pendentes()
        lg = ligacao_do(fap_id)
        check('cron reenvia a edição', lg.estado == 'ok' and lg.versao_publicada == item('fap_juris').versao
              and b'Edi\xc3\xa7\xc3\xa3o A.' in (fx.ler_remoto(remoto, f'{fx.RAIZ}/fap-juris/SKILL.md') or b''),
              f'{lg.estado} {lg.mensagem}')

        # Falha nossa no envio: pendente, sem o prefixo do GitHub (o trazer não a apagaria).
        original = sgs.fmt.subir_versao_skill

        def quebra(*a, **k):
            raise ValueError('falha local')
        sgs.fmt.subir_versao_skill = quebra
        try:
            mais('fap_juris', 'Edição B.\n')
        finally:
            sgs.fmt.subir_versao_skill = original
        lg = ligacao_do(fap_id)
        check('falha local: pendente, sem o prefixo do GitHub', lg.estado == 'pendente'
              and sgs.ERRO_DO_GITHUB not in (lg.mensagem or ''), f'{lg.estado} {lg.mensagem}')
        sgs.enviar_pendentes()
        check('falha local: o cron reenvia', ligacao_do(fap_id).estado == 'ok'
              and ligacao_do(fap_id).versao_publicada == item('fap_juris').versao)

        # M8 caso 2: salvo com o envio desligado; ligado, o cron envia.
        os.environ['SKILLS_GIT_ENVIAR'] = 'false'
        mais('organizacao_da_inicial', 'Edição em hml.\n')
        org_id = item('organizacao_da_inicial').id
        check('envio desligado: linha desligado', ligacao_do(org_id).estado == 'desligado')
        os.environ['SKILLS_GIT_ENVIAR'] = 'true'
        check('ligado o envio, o desligado conta como pendente', sgs.envios_pendentes(firm.id) >= 1)
        n = fx.contar_commits(remoto)
        sgs.enviar_pendentes()
        lg = ligacao_do(org_id)
        check('ligado o envio, o cron publica o que ficou desligado', lg.estado == 'ok'
              and lg.versao_publicada == item('organizacao_da_inicial').versao and fx.contar_commits(remoto) == n + 1,
              f'{lg.estado} {lg.mensagem}')

        # M2: prazo total da tela.
        repo = sgs._repositorio(sgs.configuracao(), 15, prazo=time.monotonic() - 1)
        check('prazo vencido: cada chamada ainda tem o mínimo', repo._tempo_limite() == gc.TEMPO_MINIMO)
        repo = sgs._repositorio(sgs.configuracao(), 15, prazo=time.monotonic() + 8)
        check('prazo corta o tempo-limite da chamada', 7 <= repo._tempo_limite() <= 8, str(repo._tempo_limite()))
        check('sem prazo: tempo-limite da chamada', sgs._repositorio(sgs.configuracao(), 60)._tempo_limite() == 60)
        falso = tmp / 'r12' / 'ssh_lento.sh'
        falso.write_text('#!/bin/sh\nsleep 30\n')
        falso.chmod(0o755)
        antes_ssh = os.environ.get('GIT_SSH_COMMAND')
        os.environ['GIT_SSH_COMMAND'] = str(falso)
        try:
            lento = gc.RepositorioSkills('ssh://git@exemplo.invalido/x.git', 'main', tmp / 'r12' / 'lento.git',
                                         timeout=30, prazo=time.monotonic() + 1)
            t0 = time.time()
            levantou = _levanta(gc.ErroGit, lento.atualizar)
            dt = time.time() - t0
        finally:
            if antes_ssh is None:
                os.environ.pop('GIT_SSH_COMMAND', None)
            else:
                os.environ['GIT_SSH_COMMAND'] = antes_ssh
        check('chamada lenta cortada pelo prazo, não pelo tempo-limite', levantou and dt < 8, f'{dt:.1f}s')

        tentativas = []
        original_tentar = sgs._tentar_envio

        def recusado_devagar(*a, **k):
            tentativas.append(time.monotonic())
            time.sleep(0.4)
            raise gc.PushRecusado('non-fast-forward')
        sgs._tentar_envio = recusado_devagar
        try:
            estado = sgs.enviar(item('fap_juris'), us['admin'], prazo=0.5)
            n_tela = len(tentativas)
            msg_tela = ligacao_do(fap_id).mensagem or ''
            tentativas.clear()
            estado_cron = sgs.enviar(item('fap_juris'), us['admin'], prazo=None)
            n_cron = len(tentativas)
        finally:
            sgs._tentar_envio = original_tentar
        check('tela: vencido o prazo, sem nova tentativa', estado == 'pendente' and n_tela == 2
              and 'tempo' in msg_tela, f'{estado} {n_tela} {msg_tela}')
        check('cron: todas as tentativas', estado_cron == 'pendente' and n_cron == sgs.TENTATIVAS_PUSH, str(n_cron))
        sgs.enviar_pendentes()

        # M11 + M1: publicar uma skill nova direto (admin).
        ca = cliente(us['admin'])
        nova = svc.criar(us['admin'], {'titulo': 'Triagem', 'comando': 'triagem', 'descricao': 'Quando triar',
                                       'corpo': '# Triagem\n\nVersão 0.1 · 01/12/2026\n\nTexto.\n', 'tipo': 'skill',
                                       'visibilidade': 'escritorio'}, True)
        html = ca.get(f'/prompts/{nova.id}/editar').get_data(as_text=True)
        m = re.search(r'<form id="plbPublicar"[^>]*>(.*?)</form>', html, re.S)
        vista = re.search(r'name="versao" value="(\d+)"', m.group(1) if m else '')
        check('formulário de publicar leva a versão exibida', vista is not None and int(vista.group(1)) == nova.versao)
        svc.editar(item('triagem'), us['admin'], {'corpo': item('triagem').corpo + 'Depois.\n'})
        n = fx.contar_commits(remoto)
        ca.post(f'/prompts/{nova.id}/publicar', data={'versao': vista.group(1) if vista else '1'})
        check('publicar com versão velha: recusado, nada enviado', fx.contar_commits(remoto) == n
              and any('mudou depois' in x for x in flashes(ca, 'danger')) and ligacao_do(nova.id) is None)
        check('serviço: versão diferente é recusada', _levanta(svc.ErroBiblioteca, sgs.pedir_publicacao,
                                                                item('triagem'), us['admin'], 1))

        sqls = []

        def guardar(conn, cursor, statement, params, context, executemany):
            sqls.append(' '.join(statement.split()).upper())
        event.listen(db.engine, 'before_cursor_execute', guardar)
        try:
            ca.post(f'/prompts/{nova.id}/publicar', data={'versao': str(item('triagem').versao)})
        finally:
            event.remove(db.engine, 'before_cursor_execute', guardar)
        lg = ligacao_do(nova.id)
        check('publicar com a versão certa: publicada', lg is not None and lg.pasta == 'triagem'
              and fx.contar_commits(remoto) == n + 1 and bool(flashes(ca, 'success')))
        i_item = next((i for i, q in enumerate(sqls)
                       if q.startswith('UPDATE PROMPT_LIBRARY_ITEMS SET OWNER_ID')), None)
        i_lig = next((i for i, q in enumerate(sqls)
                      if q.startswith('UPDATE PROMPT_LIBRARY_GITHUB SET') and 'PASTA=' in q.replace(' ', '')), None)
        check('publicar: trava o item antes da ligação (a ordem do salvar)',
              i_item is not None and i_lig is not None and i_item < i_lig, f'{i_item} {i_lig}')
    finally:
        _restaurar_ambiente(anterior)


def test_tela_e_script(tmp, firm, us):
    print('\n== "Sincronizar agora", chip sem publicação e script do cron ==')
    import contextlib
    import importlib.util
    import re
    from app.models import db, PromptLibraryItem
    from app.services import prompt_library_service as svc
    from app.services import skills_github_service as sgs
    from main import app

    cliente, flashes = _clientes(app, firm)

    def item(slug):
        db.session.expire_all()
        return PromptLibraryItem.query.filter_by(law_firm_id=firm.id, slug=slug).first()

    def chip(html):
        m = re.search(r'<a class="module-counter-chip"[^>]*filtro=aguardando[^>]*>.*?</a>', html, re.S)
        return m.group(0) if m else ''

    (tmp / 'r13').mkdir()
    remoto = fx.criar_remoto(tmp / 'r13')
    anterior = _ambiente(remoto, firm.id, tmp / 'r13' / 'local')
    try:
        sgs.trazer()
        ca = cliente(us['admin'])

        # M4: falha inesperada no "Sincronizar agora".
        original = sgs.sincronizar_agora
        for erro in (OSError('[Errno 2] No such file or directory: git'),
                     gc.ErroGit('ssh: Could not resolve hostname github-skills: Name or service not known')):
            def falha(*a, _e=erro, **k):
                raise _e
            sgs.sincronizar_agora = falha
            try:
                r = ca.post('/prompts/github/sincronizar')
            finally:
                sgs.sincronizar_agora = original
            msgs = flashes(ca, 'danger')
            check(f'sincronizar com {type(erro).__name__}: sem 500, mensagem genérica', r.status_code == 302
                  and msgs == ['Não foi possível sincronizar com o GitHub agora; o detalhe ficou no log.'], str(msgs))
            check(f'sincronizar com {type(erro).__name__}: sem detalhe do git na tela',
                  not any('github-skills' in x or 'Errno' in x for x in msgs))

        def ocupada(*a, **k):
            raise sgs.TravaOcupada('x')
        sgs.sincronizar_agora = ocupada
        try:
            ca.post('/prompts/github/sincronizar')
        finally:
            sgs.sincronizar_agora = original
        check('trava ocupada: "em andamento"', any('em andamento' in x for x in flashes(ca, 'info')))

        # M5: sem publicação neste ambiente, o pedido não vira chip (o filtro fica).
        fap = item('fap_juris')
        svc.editar(fap, us['lawyer'], {'corpo': fap.corpo + 'Do lawyer.\n'})
        check('pedido aberto', sgs.pedidos_pendentes(firm.id) == 1)
        html = ca.get('/prompts/?aba=escritorio').get_data(as_text=True)
        check('ENVIAR=false: admin sem chip', not chip(html))
        html = ca.get('/prompts/?aba=escritorio&filtro=aguardando').get_data(as_text=True)
        check('ENVIAR=false: filtro "aguardando" continua', 'filtro: "aguardando"' in html)
        os.environ['SKILLS_GIT_ENVIAR'] = 'true'
        check('ENVIAR=true: admin com chip', bool(chip(ca.get('/prompts/?aba=escritorio').get_data(as_text=True))))
        os.environ['SKILLS_GIT_ENVIAR'] = 'false'

        # M13: o script usa rodada_completa.
        caminho = Path(__file__).resolve().parent.parent / 'scripts' / 'sincronizar_skills_github.py'
        spec = importlib.util.spec_from_file_location('sincronizar_skills_github', caminho)
        script = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(script)
        chamadas = []
        original_rodada = sgs.rodada_completa

        def rodada(cfg=None, esperar=True, timeout=60, so_trazer=False):
            chamadas.append((esperar, timeout, so_trazer))
            return original_rodada(cfg, esperar=esperar, timeout=timeout, so_trazer=so_trazer)

        def rodar(*args):
            antes = sys.argv
            sys.argv = ['sincronizar_skills_github.py', *args]
            saida = io.StringIO()
            try:
                with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
                    codigo = script.main()
            finally:
                sys.argv = antes
            return codigo, saida.getvalue()

        sgs.rodada_completa = rodada
        try:
            codigo, _ = rodar('--so-trazer')
            check('script: rodada_completa com --so-trazer', codigo == 0 and chamadas == [(False, 60, True)],
                  f'{codigo} {chamadas}')
            chamadas.clear()
            codigo, _ = rodar()
            check('script: rodada completa', codigo == 0 and chamadas == [(False, 60, False)], f'{codigo} {chamadas}')

            def ocupada2(*a, **k):
                raise sgs.TravaOcupada('x')
            sgs.rodada_completa = ocupada2
            check('script: trava ocupada sai com 0', rodar()[0] == 0)

            def quebra(*a, **k):
                raise RuntimeError('quebra no script')
            sgs.rodada_completa = quebra
            codigo, saida = rodar()
            check('script: erro sai com 3 e traceback', codigo == 3 and 'Traceback' in saida
                  and 'quebra no script' in saida, saida[-300:])
        finally:
            sgs.rodada_completa = original_rodada
        os.environ.pop('SKILLS_GIT_REMOTE')
        check('script: sem configuração sai com 1', rodar()[0] == 1)
        os.environ['SKILLS_GIT_REMOTE'] = str(remoto)
    finally:
        _restaurar_ambiente(anterior)


def main():
    test_formato()
    tmp = Path(tempfile.mkdtemp(prefix='skills_git_'))
    try:
        test_git_client(tmp)
        test_git_robustez(tmp)
        from main import app
        with app.app_context():
            try:
                firm, us = _setup_db()
                test_trazer(tmp, firm, us)
                firm, us = _setup_db()
                test_enviar(tmp, firm, us)
                firm, us = _setup_db()
                test_aprovacao(tmp, firm, us)
                firm, us = _setup_db()
                test_arquivos(tmp, firm, us)
                firm, us = _setup_db()
                test_tela(tmp, firm, us)
                firm, us = _setup_db()
                test_conector(tmp, firm, us)
                firm, us = _setup_db()
                test_salvar_pelo_navegador(tmp, firm, us)
                firm, us = _setup_db()
                test_robustez_do_trazer(tmp, firm, us)
                firm, us = _setup_db()
                test_envio_retomado(tmp, firm, us)
                firm, us = _setup_db()
                test_tela_e_script(tmp, firm, us)
            finally:
                _cleanup_db()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if _falhas:
        print(f'\n{len(_falhas)} falha(s): ' + '; '.join(_falhas))
        sys.exit(1)
    print('\nTudo certo.')


if __name__ == '__main__':
    main()
