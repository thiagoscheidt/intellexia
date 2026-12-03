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
EMAIL_DANIELLA = 'daniella@advrodriguez.com.br'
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
        check('trava ao lado da cópia', sgs._caminho_trava(cfg) == tmp / 'r5' / '.skills_github.lock',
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
