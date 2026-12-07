"""
Base de Jurisprudência: normalização, importação, teses, busca, fila de PDFs,
agente de leitura, geração e rotas.

Cada verificação tranca uma descoberta feita no Banco Mestre FAP real (515
decisões), não uma linha de código. Roda contra SQLite descartável; o agente
de leitura usa LLM falso, sem rede.

Executar:
    uv run python tests/test_jurisprudencia.py
"""

import io
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from main import app

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_tmp_jurisprudencia.db')
if os.path.exists(DB_FILE):
    os.remove(DB_FILE)
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{DB_FILE}'

from app.models import db  # noqa: E402

app.extensions.pop('sqlalchemy', None)
try:
    db._app_engines.pop(app, None)
except Exception:
    pass
db.init_app(app)

from app.services import jurisprudence_normalizer as norm  # noqa: E402
from app.services import jurisprudence_import_service as _imp  # noqa: E402
from app.services import jurisprudence_upload_service as _up  # noqa: E402
import tempfile  # noqa: E402

# Arquivos do teste numa pasta própria — nunca em uploads/, que em dev tem dado real.
PASTA_TMP = tempfile.mkdtemp(prefix='jurisprudencia_teste_')
_imp.UPLOAD_BASE_DIR = PASTA_TMP
_up.UPLOAD_BASE_DIR = PASTA_TMP

# Índice de teste: Qdrant em memória, embedding falso (sem rede) e o índice
# "jurisprudence_test" do Meilisearch local — nunca a coleção/índice de produção.
import hashlib  # noqa: E402
import math  # noqa: E402
import re as _re  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402
from app.services import jurisprudence_index_service as _indice  # noqa: E402


def _embedding_falso(textos):
    """Saco de palavras em 64 dimensões: textos com palavras em comum ficam próximos."""
    vetores = []
    for texto in textos:
        v = [0.0] * 64
        for palavra in _re.findall(r'\w{4,}', norm.texto_de_busca(texto)):
            v[int(hashlib.md5(palavra.encode()).hexdigest(), 16) % 64] += 1.0
        tamanho = math.sqrt(sum(x * x for x in v)) or 1.0
        vetores.append([x / tamanho for x in v])
    return vetores


def _meili_no_ar():
    try:
        from meilisearch_python_sdk import Client
        Client(_indice.MEILISEARCH_HOST, _indice.MEILISEARCH_API_KEY).health()
        return True
    except Exception:
        return False


MEILI_NO_AR = _meili_no_ar()
INDICE_TESTE = _indice.Indice(qdrant=QdrantClient(':memory:'), embedder=_embedding_falso,
                              colecao='jurisprudence_test', indice_meili='jurisprudence_test',
                              esperar_meili=True)
if MEILI_NO_AR:
    INDICE_TESTE.meili.delete_index_if_exists('jurisprudence_test')
else:
    class _MeiliFora:
        def __getattr__(self, nome):
            raise RuntimeError('Meilisearch fora do ar no teste')
    INDICE_TESTE._meili = _MeiliFora()
_indice.configurar(INDICE_TESTE)
_indice.SINCRONO = True

FALHAS = []
PLANILHA_REAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'BANCO_MESTRE_FAP.xlsx')


def check(rotulo, condicao, extra=''):
    print(f"  [{'OK ' if condicao else 'FALHA'}] {rotulo}{(' — ' + str(extra)) if extra else ''}")
    if not condicao:
        FALHAS.append(rotulo)


CABECALHO = ['documento_id', 'nome_arquivo', 'link_drive', 'processo', 'tribunal', 'orgao_julgador', 'relator',
             'data_julgamento', 'tipo_documento', 'resultado', 'motivo_resultado', 'teses', 'ementa',
             'fundamentos', 'precedentes', 'resumo_executivo', 'palavras_chave', 'data_indexacao',
             'parte_autora', 'vigencia_fap', 'classe_processual']


def linha(processo, tribunal, orgao, data_j, tipo, resultado, teses, motivo='', vigencia='2019 a 2021',
          parte='METALURGICA VALE LTDA', ementa='', precedentes=''):
    return ['DOC1', f'{tipo} - {processo}.pdf', 'https://drive.google.com/file/d/ID_' + processo[:7] + '/view', processo, tribunal, orgao, 'DESEMBARGADORA FEDERAL ANA',
            data_j, tipo, resultado, motivo, teses, ementa, 'Fundamento A; Fundamento B', precedentes,
            f'Resumo do caso {processo}', 'FAP', None, parte, vigencia, 'Apelação Cível']


LINHAS = [
    # processo com virada: sentença perdida, acórdão parcial
    linha('5012345-67.2021.4.04.7205', 'TRF4 - 2a Vara Federal de Blumenau', '2a Vara Federal de Blumenau',
          '2024-03-14', 'SENTENÇA', 'DESFAVORÁVEL', 'ACIDENTE DE TRAJETO; ERRO NA FREQUÊNCIA',
          motivo='Juízo entendeu que o percurso casa-trabalho integra o risco.'),
    linha('5012345-67.2021.4.04.7205', 'TRF4', '2a Turma', '2026-05-12', 'ACORDAO', 'PARCIALMENTE FAVORAVEL',
          'ACIDENTE DE TRAJETO; PRORROGAÇÃO DE BENEFÍCIO',
          motivo='Turma excluiu o acidente de trajeto e manteve a prorrogação.',
          ementa='TRIBUTÁRIO. FAP. ACIDENTE DE TRAJETO. 1. Exclusão.',
          precedentes='TRF4 AC 5003321-10.2023.4.04.7207; STJ REsp 1.999.888'),
    # a mesma decisão processada duas vezes com grafia diferente (medido: 6 casos na planilha real)
    linha('5012345-67.2021.4.04.7205', 'TRF4', '2a Turma', '2026-05-12', 'ACÓRDÃO', 'PARCIALMENTE FAVORAVEL',
          'ACIDENTE DE TRAJETO'),
    linha('5003321-10.2023.4.04.7207', 'TRF4 - 1a Vara Federal de Tubarão', None, '2025-02-02', 'SENTENCA',
          'FAVORAVEL', 'ACIDENTE DE TRAJETO; PRORROGACAO DE BENEFICIO; TAXA DE ROTATIVIDADE',
          motivo='Exclusão dos eventos de trajeto.', vigencia=2018.0),
    linha('5006749-11.2023.4.03.6114', 'TRF3 - 7a Vara Civel Federal de Sao Paulo', None, '2024-10-10',
          'EMBARGOS DE DECLARAÇÃO', 'DESFAVORAVEL', 'BIS IN IDEM; HONORARIOS ADVOCATICIOS', vigencia='teste',
          parte=None),
]


def planilha_xlsx(linhas, abas_extras=('ERROS_LOG', 'TESES')):
    from openpyxl import Workbook
    wb = Workbook()
    aba = wb.active
    aba.title = 'DOCUMENTOS'
    aba.append(CABECALHO)
    for l in linhas:
        aba.append(l)
    for nome in abas_extras:
        wb.create_sheet(nome).append(['x'])
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer


def test_normalizacao():
    print('\n1. Normalização (as grafias da planilha real)')
    check('"TRF4 - 2a Vara…" vira sigla + órgão com ordinal',
          norm.separar_tribunal('TRF4 - 2a Vara Federal de Blumenau', None) == ('TRF4', '2ª Vara Federal de Blumenau'))
    check('órgão explícito vence o que vem no texto do tribunal',
          norm.separar_tribunal('TRF4', '2a Turma') == ('TRF4', '2ª Turma'))
    check('grafia sem acento é corrigida ("Civel", "Sao Paulo")',
          norm.separar_tribunal('TRF3 - 7a Vara Civel Federal de Sao Paulo')[1] == '7ª Vara Cível Federal de São Paulo')
    check('UF pelo número CNJ (72 = SC no TRF4)', norm.uf_do_processo('5003321-10.2023.4.04.7207') == 'SC')
    check('UF pelo sufixo "/RS"', norm.uf_do_processo('5083928-14.2021.4.04.7100/RS') == 'RS')
    check('UF pela seção judiciária no órgão', norm.uf_do_processo('x', '4a Vara Federal Civel da SJGO') == 'GO')
    check('vigência 2018.0 (float do Excel) vira 2018', norm.vigencia(2018.0) == ('2018', 2018, 2018))
    check('vigência "teste" não vira vigência', norm.vigencia('teste') == (None, None, None))
    check('SENTENÇA e SENTENCA são a mesma instância',
          norm.tipo_documento('SENTENÇA') == norm.tipo_documento('SENTENCA') == norm.TIPO_SENTENCA)
    check('EMBARGOS DE DECLARAÇÃO → embargos', norm.tipo_documento('EMBARGOS DE DECLARAÇÃO') == norm.TIPO_EMBARGOS)
    check('instância rara vira "outra"', norm.tipo_documento('DECISÃO DE ADMISSIBILIDADE DE RECURSO ESPECIAL') == norm.TIPO_OUTRA)
    check('PARCIALMENTE FAVORÁVEL → parcial', norm.resultado('PARCIALMENTE FAVORÁVEL') == norm.RESULTADO_PARCIAL)
    termos = norm.termos_da_consulta('in itinere prorrogação')
    check('"in itinere" é um termo só, não "in" + "itinere"', len(termos) == 2 and 'in itinere' in termos[0], termos)
    check('sinônimo: trajeto acha percurso', 'percurso' in norm.expandir_termo('trajeto'))
    check('aspas juntam a expressão', norm.termos_da_consulta('"erro no custo"')[0][0] == 'erro no custo')
    cit = norm.citacao({'tribunal': 'TRF4', 'orgao_julgador': '2ª Turma', 'processo': '5083928-14.2021.4.04.7100/RS',
                        'tipo_documento': 'acordao', 'classe_processual': 'Apelação Cível',
                        'relator': 'DESEMBARGADORA FEDERAL MARIA DE FÁTIMA', 'data_julgamento': date(2026, 5, 12)})
    check('citação de acórdão com classe abreviada e relator legível',
          cit == '(TRF4, AC 5083928-14.2021.4.04.7100, 2ª Turma, Rel. Desembargadora Federal Maria de Fátima, julgado em 12/05/2026)', cit)
    cit = norm.citacao({'tribunal': 'TRF4', 'orgao_julgador': '2ª Vara Federal de Blumenau', 'processo': '5012345-67.2021.4.04.7205',
                        'tipo_documento': 'sentenca', 'data_julgamento': date(2024, 3, 14)})
    check('citação de sentença no formato de primeiro grau', 'sentença proferida em 14/03/2024' in cit and 'Vara' in cit, cit)


def _preparar_base():
    from app.models import LawFirm, User, JudicialLegalThesis
    db.create_all()
    db.session.add(LawFirm(id=1, name='Escritório', cnpj='00000000000191'))
    db.session.add(LawFirm(id=2, name='Outro', cnpj='00000000000272'))
    db.session.add(User(id=1, law_firm_id=1, name='Admin', email='a@b.c', password_hash='x', role='admin'))
    db.session.add(User(id=2, law_firm_id=2, name='Outra', email='o@b.c', password_hash='x', role='admin'))
    for i, nome in enumerate(['TRAJETO - B91', 'TRAJETO - B94', 'TAXA DE ROTATIVIDADE', 'CONCESSAO DUPLICADA DE BENEFICIO'], start=1):
        db.session.add(JudicialLegalThesis(id=i, law_firm_id=1, key=nome.lower().replace(' ', '_'), name=nome))
    db.session.commit()


def test_importacao():
    print('\n2. Importação da planilha')
    from app.services import jurisprudence_import_service as imp
    from app.services import jurisprudence_service as svc
    caminho = os.path.join(os.path.dirname(DB_FILE), '_tmp_jurisprudencia.xlsx')
    with open(caminho, 'wb') as f:
        f.write(planilha_xlsx(LINHAS).read())
    try:
        c = imp.conferir(1, caminho, 'BANCO.xlsx')
        check('lê a aba DOCUMENTOS', c['aba'] == 'DOCUMENTOS')
        check('5 lidas, 4 novas, 1 repetida na própria planilha',
              (c['lidas'], c['novas'], c['repetidas_na_planilha']) == (5, 4, 1), (c['lidas'], c['novas'], c['repetidas_na_planilha']))
        check('abas de log ficam de fora', c['outras_abas'] == ['ERROS_LOG', 'TESES'])
        check('grafias de tese unificadas por acento', c['padronizacao']['teses'] < c['padronizacao']['teses_brutas'],
              c['padronizacao'])
        check('"TAXA DE ROTATIVIDADE" ligaria sozinha (nome idêntico ao catálogo)', c['teses']['ligadas'] == 1, c['teses'])
        check('conferir não grava nada', svc.totais(1)['decisoes'] == 0)

        r = imp.importar(1, caminho, user_id=1, nome_arquivo='BANCO.xlsx')
        check('importa 4 e pula a repetida', (r['criadas'], r['puladas']) == (4, 1), r)
        r2 = imp.importar(1, caminho, user_id=1)
        check('reimportar não duplica nada', (r2['criadas'], r2['puladas']) == (0, 5), r2)
        check('processos distintos contados', svc.totais(1) == {'decisoes': 4, 'processos': 3}, svc.totais(1))
    finally:
        os.remove(caminho)

    from app.models import JurisprudenceDecision as D
    acordao = D.query.filter_by(law_firm_id=1, tipo_documento='acordao').first()
    check('órgão com ordinal e UF do CNJ gravados', (acordao.orgao_julgador, acordao.uf) == ('2ª Turma', 'SC'),
          (acordao.orgao_julgador, acordao.uf))
    check('data vira Date', acordao.data_julgamento == date(2026, 5, 12))
    check('teses gravadas como vieram', acordao.teses_brutas_json == ['ACIDENTE DE TRAJETO', 'PRORROGAÇÃO DE BENEFÍCIO'])
    embargos = D.query.filter_by(law_firm_id=1, tipo_documento='embargos').first()
    check('vigência inválida fica vazia e o resto entra', embargos.vigencia_texto is None and embargos.tribunal == 'TRF3')


def test_teses():
    print('\n3. Correspondência de teses')
    from app.models import JurisprudenceThesis as T, JurisprudenceDecision as D
    from app.services import jurisprudence_thesis_service as ts
    from app.services import jurisprudence_service as svc

    rot = T.query.filter_by(law_firm_id=1, key='TAXA DE ROTATIVIDADE').first()
    check('tese com nome do catálogo já nasce ligada', rot.status == 'ligada' and [c.id for c in rot.catalog_theses] == [3])
    prorrog_acento = T.query.filter_by(law_firm_id=1, key='PRORROGACAO DE BENEFICIO').first()
    check('PRORROGAÇÃO e PRORROGACAO são uma tese só',
          prorrog_acento is not None and T.query.filter_by(law_firm_id=1).filter(T.key.like('PRORROG%')).count() == 1)

    trajeto = T.query.filter_by(law_firm_id=1, key='ACIDENTE DE TRAJETO').first()
    ts.ligar(1, trajeto.id, [1, 2])
    check('ligar a várias teses do catálogo (trajeto ↔ B91 e B94)', sorted(c.id for c in trajeto.catalog_theses) == [1, 2])

    pendentes_antes = svc.contar_teses_pendentes(1)
    bis = T.query.filter_by(law_firm_id=1, key='BIS IN IDEM').first()
    hon = T.query.filter_by(law_firm_id=1, key='HONORARIOS ADVOCATICIOS').first()
    ts.marcar_sem_equivalente(1, hon.id)
    check('"sem equivalente" tira da fila', svc.contar_teses_pendentes(1) == pendentes_antes - 1)

    # mesclar: BIS IN IDEM passa a ser grafia de PRORROGACAO (só para exercitar)
    ts.mesclar(1, bis.id, prorrog_acento.id)
    embargos = D.query.filter_by(law_firm_id=1, tipo_documento='embargos').first()
    check('mesclar move as decisões para a canônica',
          [t.key for t in embargos.theses] == ['HONORARIOS ADVOCATICIOS', 'PRORROGACAO DE BENEFICIO'],
          [t.key for t in embargos.theses])
    check('a variante aponta para a canônica', db.session.get(T, bis.id).merged_into_id == prorrog_acento.id)
    from app.services.jurisprudence_service import ResolvedorDeTeses
    check('a grafia mesclada resolve para a canônica na próxima importação',
          ResolvedorDeTeses(1).resolver('Bis in idem').id == prorrog_acento.id)
    ts.desfazer_mescla(1, bis.id)
    embargos = db.session.get(D, embargos.id)
    check('desfazer devolve a decisão à variante pela tese bruta',
          sorted(t.key for t in embargos.theses) == ['BIS IN IDEM', 'HONORARIOS ADVOCATICIOS'],
          [t.key for t in embargos.theses])

    bis.suggestion_json = {'catalog_ids': [4], 'merge_into_id': None, 'sem_equivalente': False, 'motivo': 'x'}
    db.session.commit()
    ts.aceitar_sugestao(1, bis.id)
    check('aceitar sugestão liga ao catálogo', db.session.get(T, bis.id).status == 'ligada')
    try:
        ts.ligar(2, trajeto.id, [1])
        check('outro escritório não mexe na tese', False)
    except LookupError:
        check('outro escritório não mexe na tese', True)


def test_busca():
    print('\n4. Busca')
    from app.services import jurisprudence_search_service as s
    from werkzeug.datastructures import MultiDict

    def buscar(**kw):
        return s.buscar(1, s.Filtros.do_request(MultiDict(kw)))

    r = buscar(q='percurso')
    check('sinônimo: "percurso" acha as decisões de trajeto', r['total'] >= 3, r['total'])
    r = buscar(q='trajeto rotatividade')
    check('todos os termos (E): trajeto + rotatividade = 1', r['total'] == 1, r['total'])
    r = buscar(q='50123456720214047205')
    check('número sem pontuação acha o processo', r['total'] == 2 and r['processos'] == 1)
    r = buscar(q='5012345-67.2021.4.04.7205')
    check('número com pontuação também', r['total'] == 2)
    r = buscar(tese='1')
    check('filtro pela tese do catálogo (B91 via trajeto)', r['total'] == 3, r['total'])
    r = buscar(tribunal='TRF4')
    check('faceta disjuntiva: marcar TRF4 não zera TRF3', r['facetas']['tribunal'].get('TRF3') == 1, r['facetas']['tribunal'])
    check('barra de êxito soma o total', sum(e['n'] for e in r['exito']) == r['total'])
    r = buscar(vigencia='2020')
    check('vigência "2019 a 2021" vale para 2020', r['total'] == 2, r['total'])
    r = buscar(q='trajeto')
    cartao = next(c for c in r['cartoes'] if c['processo'].startswith('5012345'))
    check('um cartão por processo, com a trilha inteira', len(cartao['trilha']) == 2)
    check('sentença perdida + acórdão melhor = "virou no acórdão"', cartao['virada'] is True)
    check('instância que falta aparece como lacuna', cartao['faltando'] == ['Embargos'], cartao['faltando'])
    check('trecho vem com <mark> e escapado', '<mark>' in (cartao['trecho'] or ''), cartao['trecho'])
    r = buscar(q='trajeto', agrupar='decisao')
    check('por decisão: um cartão por decisão', len(r['cartoes']) == r['total'])
    check('trecho escapa HTML do texto', '&lt;b&gt;' in s.trecho('x <b> trajeto', [['trajeto']]))

    # Placar por órgão julgador (card do Placar de teses).
    check('órgão leva o tribunal na frente', s.orgao_da_decisao('TRF4', '1ª Turma') == 'TRF4 · 1ª Turma')
    check('sem órgão não vira grupo', s.orgao_da_decisao('TRF4', '  ') is None)
    r = buscar()
    turma = next((k for k in r['facetas']['orgao'] if k.startswith('TRF4 · ') and k.endswith('Turma')), None)
    check('faceta de órgão julgador', turma is not None, r['facetas']['orgao'])
    check('placar por órgão soma as decisões com órgão',
          sum(o['n'] for o in r['por_orgao']) == sum(r['facetas']['orgao'].values()), r['por_orgao'])
    check('placar do órgão soma o próprio total',
          all(sum(e['n'] for e in o['resultados']) + o['sem_resultado'] == o['n'] for o in r['por_orgao']))
    r = buscar(orgao=turma)
    check('filtro por órgão', r['total'] == r['facetas']['orgao'][turma] and [o['orgao'] for o in r['por_orgao']] == [turma],
          (r['total'], r['por_orgao']))
    check('faceta de órgão é disjuntiva', len(r['facetas']['orgao']) > 1, r['facetas']['orgao'])


def test_tese_original():
    """Dois campos de tese: a original (como veio) e a do catálogo.

    A original é agrupada só por acento e maiúsculas — nunca por sentido, e
    nunca pela mescla da correspondência, que serve para ligar ao catálogo.
    """
    print('\n4b. Tese original')
    from werkzeug.datastructures import MultiDict
    from app.models import JurisprudenceThesis as T
    from app.services import jurisprudence_search_service as s
    from app.services import jurisprudence_service as svc
    from app.services import jurisprudence_thesis_service as ts

    def buscar(*pares):
        return s.buscar(1, s.Filtros.do_request(MultiDict(list(pares))))

    r = buscar()
    k = 'PRORROGACAO DE BENEFICIO'
    check('PRORROGAÇÃO e PRORROGACAO contam juntas no filtro', r['facetas']['originais'].get(k) == 2,
          r['facetas']['originais'].get(k))
    check('no empate, o rótulo fica com a grafia acentuada',
          r['nomes_originais'].get(k) == 'PRORROGAÇÃO DE BENEFÍCIO', r['nomes_originais'].get(k))
    check('filtro aceita o texto como veio (com acento) na URL',
          buscar(('original', 'Prorrogação de benefício'))['total'] == 2)
    tres = buscar(('original', 'ACIDENTE DE TRAJETO'), ('original', 'TAXA DE ROTATIVIDADE'))
    check('duas teses marcadas = decisões com qualquer uma', tres['total'] == 3, tres['total'])
    sentenca = buscar(('q', '5003321-10.2023.4.04.7207'))['cartoes'][0]
    check('decisão com 3 teses mostra as 3 originais no cartão',
          [t['nome'] for t in sentenca['teses']] == ['ACIDENTE DE TRAJETO', 'PRORROGACAO DE BENEFICIO', 'TAXA DE ROTATIVIDADE'],
          [t['nome'] for t in sentenca['teses']])
    for tese in ('ACIDENTE DE TRAJETO', 'PRORROGACAO DE BENEFICIO', 'TAXA DE ROTATIVIDADE'):
        check(f'e aparece no filtro de {tese}',
              any(c['processo'].startswith('5003321') for c in buscar(('original', tese))['cartoes']))
    marcado = buscar(('original', 'TAXA DE ROTATIVIDADE'))['cartoes'][0]['teses']
    check('chip da tese filtrada vem destacado e primeiro', marcado[0]['destaque'] and marcado[0]['chave'] == 'TAXA DE ROTATIVIDADE')

    antes = buscar()['facetas']['originais']
    trajeto = T.query.filter_by(law_firm_id=1, key='ACIDENTE DE TRAJETO').first()
    rot = T.query.filter_by(law_firm_id=1, key='TAXA DE ROTATIVIDADE').first()
    ts.mesclar(1, rot.id, trajeto.id)
    depois = buscar()['facetas']['originais']
    check('mesclar na correspondência não muda o filtro de tese original', antes == depois)
    ts.desfazer_mescla(1, rot.id)

    d = svc.criar_decisao(1, {'processo': '5000000-00.2026.4.04.7200', 'tipo_documento': 'SENTENCA',
                              'resultado': 'FAVORAVEL', 'teses': ['Tese Escrita em Minúsculas']},
                          source='pdf', resolvedor=svc.ResolvedorDeTeses(1))
    db.session.flush()
    check('a tese original é gravada exatamente como veio', d.teses_brutas_json == ['Tese Escrita em Minúsculas'])
    check('tese nova ganha o nome com a grafia original', d.theses[0].name == 'Tese Escrita em Minúsculas')
    db.session.delete(d)
    db.session.commit()


def test_correcao_manual():
    print('\n5. Correção manual sobrevive ao reprocessamento')
    from app.models import JurisprudenceDecision as D
    from app.services import jurisprudence_service as svc
    d = D.query.filter_by(law_firm_id=1, tipo_documento='acordao').first()
    resolvedor = svc.ResolvedorDeTeses(1)
    mudou = svc.corrigir_manualmente(d, {**_bruto_de(d), 'relator': 'Des. Fed. Corrigido'}, resolvedor)
    check('só o campo alterado entra como manual', mudou == ['relator'], mudou)
    svc.atualizar_da_ia(d, {**_bruto_de(d), 'relator': 'ERRADO PELA IA', 'motivo_resultado': 'novo motivo'}, resolvedor)
    check('IA não sobrescreve o corrigido', d.relator == 'Des. Fed. Corrigido')
    check('IA atualiza o resto', d.motivo_resultado == 'novo motivo')
    db.session.commit()


def _bruto_de(d):
    return {
        'processo': d.processo, 'tribunal': d.tribunal, 'orgao_julgador': d.orgao_julgador, 'uf': d.uf,
        'relator': d.relator, 'data_julgamento': d.data_julgamento, 'tipo_documento': d.tipo_documento,
        'classe_processual': d.classe_processual, 'resultado': d.resultado, 'motivo_resultado': d.motivo_resultado,
        'parte_autora': d.parte_autora, 'vigencia_fap': d.vigencia_texto, 'ementa': d.ementa,
        'resumo_executivo': d.resumo_executivo, 'teses': d.teses_brutas_json, 'fundamentos': d.fundamentos_json,
        'precedentes': d.precedentes_json, 'argumentos_acolhidos': d.argumentos_acolhidos_json,
        'argumentos_rejeitados': d.argumentos_rejeitados_json,
    }


class _FakeRaw:
    def __init__(self, finish='stop'):
        self.response_metadata = {'finish_reason': finish}
        self.usage_metadata = {'input_tokens': 10, 'output_tokens': 5, 'total_tokens': 15}
        self.content = ''
        self.id = 'x'


class _FakeLLM:
    """Primeira chamada vem cortada; a segunda (sem raciocínio) responde."""
    def __init__(self, dados, cortar_primeira=True):
        self.dados, self.cortar, self.chamadas = dados, cortar_primeira, []

    def fabrica(self, com_raciocinio):
        chamadas, dados, cortar = self.chamadas, self.dados, self.cortar

        class _R:
            def invoke(self_inner, mensagens):
                chamadas.append((com_raciocinio, mensagens[0]['content']))
                if cortar and len(chamadas) == 1:
                    return {'raw': _FakeRaw('length'), 'parsed': None, 'parsing_error': 'cortado'}
                from app.agents.jurisprudence.decision_extractor_agent import DecisaoExtraida
                return {'raw': _FakeRaw(), 'parsed': DecisaoExtraida(**dados), 'parsing_error': None}
        return _R()


DADOS_PDF = {
    'processo': '5099999-11.2024.4.04.7200', 'tribunal': 'TRF4', 'orgao_julgador': '1ª Turma', 'uf': '',
    'relator': 'Des. X', 'data_julgamento': '21/03/2026', 'tipo_documento': 'ACORDAO',
    'classe_processual': 'Apelação Cível', 'resultado': 'FAVORAVEL', 'motivo_resultado': 'Excluiu o trajeto.',
    'parte_autora': 'EMPRESA NOVA S.A.', 'vigencia_fap': '2020', 'teses': ['ACIDENTE DE TRAJETO'],
    'ementa': 'Resumo da ementa.', 'fundamentos': ['F1'], 'precedentes': [], 'argumentos_acolhidos': ['A1'],
    'argumentos_rejeitados': [], 'resumo_executivo': 'História.', 'palavras_chave': ['FAP'],
}


def _pdf(nome='decisao.pdf'):
    from werkzeug.datastructures import FileStorage
    return FileStorage(stream=io.BytesIO(b'%PDF-1.4 teste ' + os.urandom(8)), filename=nome, content_type='application/pdf')


def test_agente():
    print('\n6. Agente de leitura: retomada quando a resposta vem cortada')
    from app.agents.jurisprudence.decision_extractor_agent import JurisprudenceDecisionExtractorAgent, ExtracaoFalhou
    import tempfile
    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
        f.write(b'%PDF-1.4 x')
        caminho = f.name
    try:
        fake = _FakeLLM(DADOS_PDF)
        agente = JurisprudenceDecisionExtractorAgent(model_name='fake', llm_factory=fake.fabrica)
        lido = agente.extrair(caminho, teses_referencia=['ACIDENTE DE TRAJETO'], law_firm_id=1)
        check('duas chamadas: a cortada e a retomada', len(fake.chamadas) == 2)
        check('a retomada vai sem raciocínio', fake.chamadas[1][0] is False and fake.chamadas[0][0] is True)
        check('a retomada pede a ementa resumida', 'NÃO transcreva a ementa' in fake.chamadas[1][1])
        check('a lista do escritório vai no prompt', 'ACIDENTE DE TRAJETO' in fake.chamadas[0][1])
        check('ementa da retomada é marcada como resumo', lido['ementa_modo'] == 'resumo')
        vazio = _FakeLLM({**DADOS_PDF, 'processo': '', 'resumo_executivo': ''}, cortar_primeira=False)
        try:
            JurisprudenceDecisionExtractorAgent(model_name='fake', llm_factory=vazio.fabrica).extrair(caminho)
            check('leitura sem processo nem conteúdo falha com motivo', False)
        except ExtracaoFalhou as erro:
            check('leitura sem processo nem conteúdo falha com motivo', 'imagem sem texto' in str(erro))
    finally:
        os.remove(caminho)

    # Markdown já é texto: vai direto na mensagem, sem o leitor de arquivo do provedor.
    with tempfile.NamedTemporaryFile(suffix='.md', delete=False, mode='w', encoding='utf-8') as f:
        f.write('# ACÓRDÃO\n\nProcesso 5099999-11.2024.4.04.7200. Excluído o acidente de trajeto.')
        caminho_md = f.name
    usuario = []

    class _Captura:
        def invoke(self, mensagens):
            usuario.append(mensagens[1]['content'])
            from app.agents.jurisprudence.decision_extractor_agent import DecisaoExtraida
            return {'raw': _FakeRaw(), 'parsed': DecisaoExtraida(**DADOS_PDF), 'parsing_error': None}
    try:
        JurisprudenceDecisionExtractorAgent(model_name='fake', llm_factory=lambda _r: _Captura()).extrair(caminho_md)
        partes = usuario[0] if usuario else []
        check('.md vai como texto na mensagem, sem parte de arquivo',
              not any(p.get('type') == 'file' for p in partes)
              and any('Excluído o acidente de trajeto' in (p.get('text') or '') for p in partes), partes)
    finally:
        os.remove(caminho_md)


def test_fila():
    print('\n7. Fila de PDFs')
    from app.models import JurisprudenceUpload as U, JurisprudenceDecision as D
    from app.services import jurisprudence_upload_service as up
    from app.agents.jurisprudence.decision_extractor_agent import JurisprudenceDecisionExtractorAgent

    def agente(dados):
        return JurisprudenceDecisionExtractorAgent(model_name='fake', llm_factory=_FakeLLM(dados, False).fabrica)

    with app.test_request_context():
        up.disparar = lambda *a, **k: None          # sem thread no teste
        ids, recusas = up.receber(1, [_pdf('nova.pdf'), _pdf('duplicada.pdf')], user_id=1)
        from werkzeug.datastructures import FileStorage
        _, recusas2 = up.receber(1, [FileStorage(stream=io.BytesIO(b'nao e pdf'), filename='x.pdf')], user_id=1)
    check('dois PDFs na fila', len(ids) == 2 and not recusas)
    check('arquivo que não começa com %PDF é recusado', len(recusas2) == 1)

    with app.test_request_context():
        ids_md, recusas_md = up.receber(1, [
            FileStorage(stream=io.BytesIO('# Sentença\n\nJulgo procedente.'.encode('utf-8')), filename='sentenca.md'),
            FileStorage(stream=io.BytesIO(b'\x89PNG\r\n\x1a\n\x00\x00binario'), filename='imagem.md'),
            FileStorage(stream=io.BytesIO(b'PK\x03\x04'), filename='decisao.docx'),
        ], user_id=1)
    check('.md entra na fila', len(ids_md) == 1, ids_md)
    check('binário renomeado para .md e .docx são recusados', len(recusas_md) == 2, recusas_md)
    for upload_md in U.query.filter(U.id.in_(ids_md)).all():   # fora da contagem do painel abaixo
        db.session.delete(upload_md)
    db.session.commit()

    u = up.processar(1, ids[0], agente=agente(DADOS_PDF))
    check('leitura nova vira decisão', u.status == 'done' and u.decision is not None and u.decision.source == 'pdf')
    check('resultado da IA normalizado', u.decision.resultado == 'favoravel' and u.decision.data_julgamento == date(2026, 3, 21))

    u2 = up.processar(1, ids[1], agente=agente({**DADOS_PDF, 'resultado': 'DESFAVORAVEL'}))
    check('mesmo processo, instância e data vai para "revisar"', u2.status == 'review' and u2.duplicate_of_id == u.decision_id)
    up.resolver_duplicata(1, u2.id, 'guardar_ambas', 1)
    check('"guardar as duas" cria a segunda', D.query.filter_by(law_firm_id=1, processo_digits='50999991120244047200').count() == 2)
    with app.test_request_context():
        ids_ag, _ = up.receber(1, [_pdf('29_07_2026 - ACÓRDÃO AG. INTERNO - NOVA.pdf')], user_id=1)
    agravo = up.processar(1, ids_ag[0], agente=agente({**DADOS_PDF, 'data_julgamento': '29/07/2026'}))
    check('mesmo processo e instância com outra data é outra decisão (agravo interno da ASTER)',
          agravo.status == 'done' and agravo.decision_id not in (u.decision_id, None), agravo.status)
    db.session.delete(agravo)
    db.session.delete(agravo.decision)
    db.session.commit()

    class _Quebra:
        model_name = 'fake'
        def extrair(self, *a, **k):
            from app.agents.jurisprudence.decision_extractor_agent import ExtracaoFalhou
            raise ExtracaoFalhou('O PDF é imagem sem texto.')
    with app.test_request_context():
        ids3, _ = up.receber(1, [_pdf('ruim.pdf')], user_id=1)
    u3 = up.processar(1, ids3[0], agente=_Quebra())
    check('falha fica na linha com o motivo', u3.status == 'failed' and 'imagem sem texto' in u3.error_message)
    painel = up.painel(1)
    check('painel conta por situação', painel['contagem']['failed'] == 1 and painel['contagem']['done'] == 2, painel['contagem'])
    check('fila é por escritório', up.painel(2)['linhas'] == [])


def test_embargos():
    print('\n7a. Embargos lidos como sentença (Drive, 12/11/2026)')
    from app.models import JurisprudenceUpload as U, JurisprudenceDecision as D
    from app.services import jurisprudence_upload_service as up
    from app.agents.jurisprudence.decision_extractor_agent import JurisprudenceDecisionExtractorAgent

    for nome in ('13_08_2025 - SENTENÇAED2 - MARCOPOLO - 5010916-38.2024.4.04.pdf',
                 '28_02_2022 - ACÓRDÃOEDSTJ - HIGISERV.pdf', '14_10_2026 - Decisão ED - Dana.pdf',
                 'Evento 33 - Decisão ED.pdf', '16.09.2026 - SENTENÇA ED - HAVAN.pdf',
                 '03_11_2026 - Acórdão ED  - EBS.pdf', 'EMBARGOS DE DECLARAÇÃO - X.pdf'):
        check(f'nome de ED reconhecido: {nome}', norm.embargos_pelo_nome(nome))
    for nome in ('13_12_2023 - SENTENÇA - UNIMED.pdf', '29_07_2026 - ACÓRDÃO AG. INTERNO - ASTER.pdf',
                 '09_06_2026 - DECRESP - KONECTA.pdf', 'SENTENÇA - EDITORA ABRIL.pdf',
                 '29_04_2024 - ACÓRDÃOSTFINT - SANETRAN.pdf', 'SENTENÇA - EDP ENERGIA.pdf'):
        check(f'nome sem ED não confunde: {nome}', not norm.embargos_pelo_nome(nome))
    check('classe "Embargos de Declaração em …" é ED',
          norm.embargos_pela_classe('EMBARGOS DE DECLARAÇÃO EM PROCEDIMENTO COMUM'))
    check('classe "Procedimento Comum" não é ED', not norm.embargos_pela_classe('Procedimento Comum'))

    processo = '5010916-38.2024.4.04.7205'
    sentenca = {**DADOS_PDF, 'processo': processo, 'tipo_documento': 'SENTENCA', 'orgao_julgador': '1ª Vara',
                'classe_processual': 'Procedimento Comum', 'data_julgamento': '30/05/2025'}

    def ler(nome, dados):
        with app.test_request_context():
            up.disparar = lambda *a, **k: None
            ids, _ = up.receber(1, [_pdf(nome)], user_id=1)
        agente = JurisprudenceDecisionExtractorAgent(model_name='fake', llm_factory=_FakeLLM(dados, False).fabrica)
        return up.processar(1, ids[0], agente=agente)

    u = ler('30_05_2025 - SENTENÇA - MARCOPOLO.pdf', sentenca)
    check('a sentença entra', u.status == 'done' and u.decision.tipo_documento == 'sentenca')

    ed1 = ler('07_07_2025 - SENTENÇAED1 - MARCOPOLO.pdf', {**sentenca, 'data_julgamento': '07/07/2025'})
    check('ED com cabeçalho de sentença vira embargos, não "Revisar"',
          ed1.status == 'done' and ed1.decision.tipo_documento == 'embargos', (ed1.status, ed1.decision_id))
    check('a leitura original fica registrada',
          ed1.extracted_json.get('tipo_documento_lido') == 'SENTENCA'
          and ed1.extracted_json.get('tipo_documento_ajuste') == 'nome do arquivo', ed1.extracted_json)

    ed2 = ler('13_08_2025 - SENTENÇAED2 - MARCOPOLO.pdf', {**sentenca, 'data_julgamento': '13/08/2025'})
    check('ED2 do mesmo processo é outra decisão', ed2.status == 'done' and ed2.decision_id != ed1.decision_id)

    de_novo = ler('13_08_2025 - SENTENÇAED2 - MARCOPOLO (1).pdf', {**sentenca, 'data_julgamento': '13/08/2025'})
    check('o mesmo ED compartilhado de novo vai para "Revisar"',
          de_novo.status == 'review' and de_novo.duplicate_of_id == ed2.decision_id)

    pela_classe = ler('Evento 39 - Decisão.pdf', {**sentenca, 'data_julgamento': '20/09/2025',
                                                  'classe_processual': 'Embargos de Declaração em Procedimento Comum'})
    check('sem ED no nome, a classe processual decide',
          pela_classe.status == 'done' and pela_classe.decision.tipo_documento == 'embargos'
          and pela_classe.extracted_json.get('tipo_documento_ajuste') == 'classe processual')

    # O que já estava parado em "Revisar" antes das correções: ED lido como
    # sentença, ED de outra data contra outro ED (EBS) e cópias do mesmo
    # arquivo lidas várias vezes (ASTER).
    def parar(nome, dados, contra, conteudo=None):
        from werkzeug.datastructures import FileStorage
        arquivo = (FileStorage(stream=io.BytesIO(conteudo), filename=nome, content_type='application/pdf')
                   if conteudo else _pdf(nome))
        with app.test_request_context():
            ids, _ = up.receber(1, [arquivo], user_id=1)
        item = db.session.get(U, ids[0])
        item.status, item.extracted_json, item.duplicate_of_id = U.STATUS_REVIEW, dados, contra
        db.session.commit()
        return item

    parado = parar('29_08_2025 - SENTENÇAED3 - MARCOPOLO.pdf', {**sentenca, 'data_julgamento': '29/08/2025'},
                   u.decision_id)
    ed_outra_data = parar('18_03_2025 - SENTENÇAED1 - MARCOPOLO.pdf',
                          {**sentenca, 'tipo_documento': 'EMBARGOS DE DECLARACAO', 'data_julgamento': '18/03/2025'},
                          ed2.decision_id)
    sentenca_avulsa = ler('SENTENÇA - OUTRA.pdf', {**sentenca, 'processo': '5000001-00.2025.4.04.7200'})
    sentenca_parada = parar('SENTENÇA - OUTRA (2).pdf', {**sentenca, 'processo': '5000001-00.2025.4.04.7200'},
                            sentenca_avulsa.decision_id)
    acordao = ler('06_02_2026 - ACÓRDÃO - MARCOPOLO.pdf',
                  {**sentenca, 'tipo_documento': 'ACORDAO', 'data_julgamento': '06/02/2026'})
    copia = b'%PDF-1.4 mesmo agravo ' + os.urandom(8)
    agravo_data_errada = parar('29_07_2026 - ACÓRDÃO AG. INTERNO - MARCOPOLO SA.pdf',
                               {**sentenca, 'tipo_documento': 'ACORDAO', 'data_julgamento': '31/07/2026'},
                               acordao.decision_id, copia)
    agravo_certo = parar('29_07_2026 - ACÓRDÃO AG. INTERNO - MARCOPOLO.pdf',
                         {**sentenca, 'tipo_documento': 'ACORDAO', 'data_julgamento': '29/07/2026'},
                         acordao.decision_id, copia)

    simulado = {i['upload_id']: i for i in up.reavaliar_revisar(1)}
    check('simulação: ED lido como sentença vai para a base',
          simulado.get(parado.id, {}).get('destino') == 'base' and simulado[parado.id]['tipo_de'] == 'SENTENCA')
    check('simulação: ED de outra data vai para a base', simulado.get(ed_outra_data.id, {}).get('destino') == 'base')
    check('simulação: a sentença repetida não muda', sentenca_parada.id not in simulado, simulado)
    check('simulação não grava', db.session.get(U, parado.id).status == U.STATUS_REVIEW)

    up.reavaliar_revisar(1, gravar=True)
    parado = db.session.get(U, parado.id)
    check('ED parado vira decisão de embargos', parado.status == 'done' and parado.decision.tipo_documento == 'embargos')
    check('ED1 de outra data vira decisão (EBS)', db.session.get(U, ed_outra_data.id).status == 'done')
    check('sentença repetida continua em "Revisar"', db.session.get(U, sentenca_parada.id).status == U.STATUS_REVIEW)
    certo, errado = db.session.get(U, agravo_certo.id), db.session.get(U, agravo_data_errada.id)
    check('agravo interno entra pela cópia cuja data bate com o nome',
          certo.status == 'done' and certo.decision.data_julgamento == date(2026, 7, 29), certo.status)
    check('a outra cópia do mesmo arquivo fica em "Revisar" contra ela',
          errado.status == U.STATUS_REVIEW and errado.duplicate_of_id == certo.decision_id,
          (errado.status, errado.duplicate_of_id))
    check('cinco EDs da MARCOPOLO na base', D.query.filter_by(
        law_firm_id=1, processo_digits='50109163820244047205', tipo_documento='embargos').count() == 5)

    # Nome de arquivo de decisão da planilha: repetido mesmo com a data lida um dia antes.
    planilha = D.query.filter_by(law_firm_id=1, processo_digits='50109163820244047205',
                                 tipo_documento='sentenca').first()
    planilha.original_filename = '30_05_2025 - SENTENÇA - MARCOPOLO.pdf'
    db.session.commit()
    pelo_nome = ler('30_05_2025 - SENTENÇA - MARCOPOLO.pdf', {**sentenca, 'data_julgamento': '29/05/2025'})
    check('mesmo nome de arquivo de decisão que já tem arquivo vai para "Revisar"',
          pelo_nome.status == U.STATUS_REVIEW and pelo_nome.duplicate_of_id == planilha.id)

    # Decisão da planilha ainda sem arquivo: o PDF repetido é anexado a ela, sem
    # "Revisar" e sem mexer nos dados (pedido do escritório em 18/11/2026).
    from app.services import jurisprudence_service as svc_
    da_planilha = svc_.criar_decisao(1, {**sentenca, 'processo': '5000077-11.2025.4.04.7200',
                                         'data_julgamento': '10/02/2025', 'resultado': 'DESFAVORAVEL'},
                                     source='planilha', resolvedor=svc_.ResolvedorDeTeses(1),
                                     original_filename='10_02_2025 - SENTENÇA - PLANILHA.pdf')
    db.session.commit()
    anexado = ler('10_02_2025 - SENTENÇA - PLANILHA.pdf', {**sentenca, 'processo': '5000077-11.2025.4.04.7200',
                                                            'data_julgamento': '11/02/2025', 'resultado': 'FAVORAVEL'})
    db.session.refresh(da_planilha)
    check('PDF de decisão da planilha sem arquivo é anexado sozinho',
          anexado.status == 'done' and anexado.decision_id == da_planilha.id
          and da_planilha.pdf_path == anexado.file_path, (anexado.status, anexado.decision_id))
    check('anexar não mexe nos dados da planilha',
          da_planilha.resultado == 'desfavoravel' and da_planilha.data_julgamento == date(2025, 2, 10)
          and D.query.filter_by(law_firm_id=1, processo_digits='50000771120254047200').count() == 1)
    de_novo = ler('10_02_2025 - SENTENÇA - PLANILHA (2).pdf', {**sentenca, 'processo': '5000077-11.2025.4.04.7200',
                                                               'data_julgamento': '10/02/2025'})
    check('com o arquivo já anexado, o próximo repetido vai para "Revisar"',
          de_novo.status == U.STATUS_REVIEW and de_novo.duplicate_of_id == da_planilha.id)

    # Já na base com o tipo errado (COAMO, "Decisão ED" gravada como sentença).
    coamo = ler('04_11_2026 - Decisão ED - COAMO.pdf', {**sentenca, 'processo': '5003509-10.2026.4.04.7010',
                                                         'data_julgamento': '04/11/2026'})
    coamo.decision.tipo_documento = 'sentenca'
    manual = ler('05_11_2026 - Decisão ED - OUTRA.pdf', {**sentenca, 'processo': '5003510-10.2026.4.04.7010',
                                                          'data_julgamento': '05/11/2026'})
    manual.decision.tipo_documento = 'sentenca'
    manual.decision.manual_fields_json = ['tipo_documento']
    db.session.commit()
    simulado = up.reclassificar_embargos_na_base(1)
    check('simulação lista só a decisão sem correção manual',
          [i['decision_id'] for i in simulado] == [coamo.decision_id], simulado)
    up.reclassificar_embargos_na_base(1, gravar=True)
    check('decisão ED gravada como sentença vira embargos', db.session.get(D, coamo.decision_id).tipo_documento == 'embargos')
    check('tipo corrigido à mão fica', db.session.get(D, manual.decision_id).tipo_documento == 'sentenca')


def test_placar():
    print('\n7b. Placar de teses: resultado por tese e homologação fora (PRC-24 e PRC-25)')
    from werkzeug.datastructures import MultiDict
    from app.models import JudicialLegalThesis, JurisprudenceDecision as D
    from app.services import jurisprudence_placar_service as placar
    from app.services import jurisprudence_search_service as s
    from app.services import jurisprudence_service as svc
    from app.services import process_knowledge_service as pk
    from mcp_server.tools.jurisprudence import jurisprudence_overview_handler

    check('tipo de julgamento normalizado',
          [norm.tipo_julgamento(x) for x in ('MERITO', 'HOMOLOGACAO DO RECONHECIMENTO', 'SEM RESOLUCAO DE MERITO', '')]
          == ['merito', 'homologacao', 'sem_merito', None])
    check('código da tela não vira "mérito"', norm.tipo_julgamento('sem_merito') == 'sem_merito'
          and norm.resultado_da_tese('nao_julgada') == 'nao_julgada')
    check('resultado da tese normalizado',
          [norm.resultado_da_tese(x) for x in ('FAVORAVEL', 'PARCIALMENTE FAVORAVEL', 'DESFAVORAVEL', 'NAO JULGADA')]
          == ['favoravel', 'parcial', 'desfavoravel', 'nao_julgada'])
    check('teses do recorte combinadas: uma ganha e outra perde = parcial',
          norm.combinar_resultados(['favoravel', 'desfavoravel']) == 'parcial')
    check('tese não julgada não pesa', norm.combinar_resultados(['nao_julgada', 'favoravel']) == 'favoravel')

    db.session.add(JudicialLegalThesis(id=10, law_firm_id=1, key='placar_x', name='PLACAR X DO CATALOGO'))
    db.session.commit()
    resolvedor = svc.ResolvedorDeTeses(1)

    def decisao(n, resultado, julgamento, por_tese, teses=('TESE PLACAR X', 'TESE PLACAR Y'), orgao='9ª Turma'):
        bruto = {'processo': f'50000{n:02d}-11.2024.4.04.7200', 'tribunal': 'TRF4', 'orgao_julgador': orgao,
                 'data_julgamento': f'{n:02d}/01/2026', 'tipo_documento': 'ACORDAO', 'resultado': resultado,
                 'teses': list(teses)}
        if julgamento is not None:
            bruto['tipo_julgamento'] = julgamento
            bruto['resultado_por_tese'] = [{'tese': t, 'resultado': r} for t, r in por_tese]
        return svc.criar_decisao(1, bruto, source='pdf', resolvedor=resolvedor, user_id=1)

    d1 = decisao(1, 'PARCIALMENTE FAVORAVEL', 'MERITO', [('TESE PLACAR X', 'DESFAVORAVEL'), ('TESE PLACAR Y', 'FAVORAVEL')])
    d2 = decisao(2, 'FAVORAVEL', 'HOMOLOGACAO DO RECONHECIMENTO', [('TESE PLACAR X', 'NAO JULGADA')])
    d3 = decisao(3, 'FAVORAVEL', 'MERITO', [('TESE PLACAR X', 'FAVORAVEL'), ('TESE PLACAR Y', 'NAO JULGADA')])
    d4 = decisao(4, 'DESFAVORAVEL', 'MERITO', [('TESE PLACAR Y', 'DESFAVORAVEL'), ('TESE PLACAR X', 'NAO JULGADA')])
    d5 = decisao(5, 'FAVORAVEL', None, [])                   # ainda não lida para o placar
    db.session.commit()
    check('leitura grava tipo de julgamento e resultado por tese',
          d1.tipo_julgamento == 'merito' and d1.resultado_por_tese_json[0] == {'tese': 'TESE PLACAR X', 'resultado': 'desfavoravel'},
          (d1.tipo_julgamento, d1.resultado_por_tese_json))
    check('decisão sem os campos (planilha) fica sem placar', d5.tipo_julgamento is None and d5.resultado_por_tese_json is None)

    def buscar(**kw):
        return s.buscar(1, s.Filtros.do_request(MultiDict(kw)))

    r = buscar(original='TESE PLACAR X')
    contagem = {e['resultado']: e['n'] for e in r['exito']}
    # d1 perdeu a X (desfavorável, embora a decisão seja parcial), d2 é homologação (fora),
    # d3 ganhou a X, d4 não julgou a X (fora), d5 sem leitura conta pelo resultado da decisão.
    check('placar da tese: resultado DAQUELA tese em cada decisão',
          contagem == {'favoravel': 2, 'parcial': 0, 'desfavoravel': 1}, contagem)
    check('placar diz o que ficou fora e o que foi aproximado',
          (r['placar']['homologacao'], r['placar']['tese_nao_julgada'], r['placar']['pela_decisao'], r['placar']['por_tese'])
          == (1, 1, 1, True), r['placar'])
    check('placar por órgão usa a mesma conta',
          [o for o in r['por_orgao'] if o['orgao'] == 'TRF4 · 9ª Turma'][0]['n'] == 3, r['por_orgao'])
    r = buscar(original=['TESE PLACAR X', 'TESE PLACAR Y'])
    check('duas teses no recorte: uma ganha e outra perde = parcial (d1)',
          {e['resultado']: e['n'] for e in r['exito']}['parcial'] == 1, r['exito'])
    r = buscar(julgamento='homologacao')
    check('filtro "o que foi julgado"', r['total'] == 1 and r['facetas']['julgamento'].get('merito') == 3, r['facetas']['julgamento'])

    # Tese do catálogo: a mesma conta, pelas grafias ligadas a ela.
    from app.models import JurisprudenceThesis
    tese_x = JurisprudenceThesis.query.filter_by(law_firm_id=1, key='TESE PLACAR X').first()
    tese_x.catalog_theses.append(db.session.get(JudicialLegalThesis, 10))
    db.session.commit()
    r = buscar(tese='10')
    check('pela tese do catálogo, o mesmo placar da original',
          {e['resultado']: e['n'] for e in r['exito']} == {'favoravel': 2, 'parcial': 0, 'desfavoravel': 1}, r['exito'])
    linha = next(l for l in pk.cobertura_por_tese(1) if l['tese'].id == 10)
    check('cobertura por tese conta pelo resultado da tese, sem homologação',
          linha['resultados'] == {'favoravel': 2, 'parcial': 0, 'desfavoravel': 1}, linha['resultados'])

    p = jurisprudence_overview_handler(1, None, teses_catalogo=['PLACAR X DO CATALOGO'])
    trf4 = next(t for t in p['por_tribunal'] if t['grupo'] == 'TRF4')
    check('Claude: panorama com o placar da tese', trf4.get('Favorável') == 2 and trf4.get('Desfavorável') == 1
          and p['placar']['homologacao'] == 1, (trf4, p['placar']))

    # Correção à mão: tipo de julgamento e resultado de uma tese.
    cliente = app.test_client()
    with cliente.session_transaction() as sessao:
        sessao.update(user_id=1, law_firm_id=1, user_role='admin')
    resposta = cliente.get(f'/process-panel/jurisprudencia/decisao/{d4.id}/editar')
    check('formulário mostra o resultado de cada tese', resposta.status_code == 200
          and 'name="rt_resultado"' in resposta.get_data(as_text=True), resposta.status_code)
    resposta = cliente.get(f'/process-panel/jurisprudencia/decisao/{d1.id}')
    corpo = resposta.get_data(as_text=True)
    check('página da decisão mostra o que julgou e o resultado da tese',
          resposta.status_code == 200 and 'Mérito' in corpo and 'Desfavorável' in corpo, resposta.status_code)
    resposta = cliente.get('/process-panel/jurisprudencia/?original=TESE+PLACAR+X')
    corpo = resposta.get_data(as_text=True)
    check('lista avisa o que ficou fora do placar', resposta.status_code == 200 and 'Fora da conta' in corpo
          and 'resultado da tese em cada decisão' in corpo, resposta.status_code)
    mudaram = svc.corrigir_manualmente(d4, {
        'processo': d4.processo, 'tribunal': d4.tribunal, 'orgao_julgador': d4.orgao_julgador, 'uf': d4.uf,
        'data_julgamento': d4.data_julgamento.strftime('%d/%m/%Y'), 'tipo_documento': 'ACORDAO',
        'resultado': 'DESFAVORAVEL', 'teses': list(d4.teses_brutas_json),
        'tipo_julgamento': 'sem_merito',
        'resultado_por_tese': [{'tese': 'TESE PLACAR Y', 'resultado': 'parcial'}]}, resolvedor)
    db.session.commit()
    check('correção manual do placar', set(mudaram) == {'tipo_julgamento', 'resultado_por_tese_json'}
          and d4.tipo_julgamento == 'sem_merito', mudaram)

    # Preencher as decisões que já estavam na base: o .md do lote pelo índice CSV.
    import tempfile
    pasta = Path(tempfile.mkdtemp())
    (pasta / '2026-01-05 - ACÓRDÃO - X.md').write_text('# Acórdão\n\nDou provimento: exclui o benefício.', encoding='utf-8')
    (pasta / '_INDICE_decisoes.csv').write_text(
        'Arquivo .md;PDF de origem\n2026-01-05 - ACÓRDÃO - X.md;05_01_2026 - ACÓRDÃO - X.pdf\n', encoding='utf-8')
    d5.original_filename = '05_01_2026 - ACÓRDÃO - X.pdf'
    db.session.commit()

    class _Agente:
        chamadas = []
        def ler(self, *, teses, texto=None, arquivo=None, law_firm_id=None, decision_id=None):
            self.chamadas.append((decision_id, arquivo))
            return {'tipo_julgamento': 'MERITO', 'resultado_por_tese': [{'tese': teses[0], 'resultado': 'FAVORAVEL'}]}

    simulado = placar.preencher(1, pastas=[pasta])
    check('simulação acha o texto da decisão da planilha no lote',
          simulado['por_origem'].get('lote de Markdown') == 1 and simulado['gravadas'] == 0, simulado)
    check('simulação não grava', d5.tipo_julgamento is None)
    agente = _Agente()
    feito = placar.preencher(1, gravar=True, pastas=[pasta], agente=agente, workers=2)
    db.session.refresh(d5)
    check('preenchimento grava o placar da decisão', d5.tipo_julgamento == 'merito'
          and d5.resultado_por_tese_json == [{'tese': 'TESE PLACAR X', 'resultado': 'favoravel'}],
          (d5.tipo_julgamento, d5.resultado_por_tese_json, feito))
    check('só lê quem não tem placar', [c[0] for c in agente.chamadas if c[0] in (d1.id, d3.id)] == [])

    from app.agents.jurisprudence.thesis_result_agent import JurisprudenceThesisResultAgent, PlacarDaDecisao, recortar
    check('texto longo guarda começo e fim', recortar('a' * 10 + 'b' * 10, 10) .startswith('aaaaa')
          and recortar('a' * 10 + 'b' * 10, 10).endswith('bbbbb'))

    class _Raw:
        response_metadata = {}
        usage_metadata = {}

    class _Llm:
        def invoke(self, mensagens):
            return {'raw': None, 'parsed': PlacarDaDecisao(tipo_julgamento='MERITO', resultado_por_tese=[
                {'tese': 'tese placar x', 'resultado': 'FAVORAVEL'}, {'tese': 'INVENTADA', 'resultado': 'FAVORAVEL'}])}
    lido = JurisprudenceThesisResultAgent(model_name='fake', llm_factory=lambda: _Llm()).ler(
        teses=['TESE PLACAR X'], texto='decisão')
    check('agente devolve só as teses da decisão, na grafia dela',
          lido['resultado_por_tese'] == [{'tese': 'TESE PLACAR X', 'resultado': 'FAVORAVEL'}], lido)

    # PRC-28: decisão mista — a União reconheceu a X e o juízo só homologou; a Y foi julgada.
    check('tese homologada normalizada', norm.resultado_da_tese('HOMOLOGADA') == 'homologada'
          and norm.resultado_da_tese('homologada') == 'homologada')
    check('tese homologada não pesa', norm.combinar_resultados(['homologada', 'desfavoravel']) == 'desfavoravel')
    antes = buscar(original='TESE PLACAR X')
    d6 = decisao(6, 'PARCIALMENTE FAVORAVEL', 'MERITO', [('TESE PLACAR X', 'HOMOLOGADA'), ('TESE PLACAR Y', 'DESFAVORAVEL')])
    db.session.commit()
    r = buscar(original='TESE PLACAR X')
    check('decisão mista: a tese só homologada entra em "homologação", não no placar',
          r['placar']['homologacao'] == antes['placar']['homologacao'] + 1
          and {e['resultado']: e['n'] for e in r['exito']} == {e['resultado']: e['n'] for e in antes['exito']},
          (r['placar'], r['exito']))
    r = buscar(original='TESE PLACAR Y')
    check('decisão mista: a tese julgada no mérito continua contando',
          r['placar']['homologacao'] == 1 and any(e['resultado'] == 'desfavoravel' and e['n'] >= 1 for e in r['exito']),
          (r['placar'], r['exito']))
    p = jurisprudence_overview_handler(1, None, teses_catalogo=['PLACAR X DO CATALOGO'])
    check('Claude: panorama da tese conta a mista em homologação', p['placar']['homologacao'] == 2, p['placar'])

    # Releitura das mistas já na base: só a tese homologada muda.
    d7 = decisao(7, 'FAVORAVEL', 'MERITO', [('TESE PLACAR X', 'FAVORAVEL'), ('TESE PLACAR Y', 'FAVORAVEL')])
    d7.motivo_resultado = 'A União reconheceu o pedido quanto aos benefícios de trajeto, o que homologo.'
    db.session.commit()

    class _AgenteMista:
        chamadas = []
        def ler(self, *, teses, texto=None, arquivo=None, law_firm_id=None, decision_id=None):
            self.chamadas.append(decision_id)
            return {'tipo_julgamento': 'MERITO', 'resultado_por_tese': [
                {'tese': 'TESE PLACAR X', 'resultado': 'HOMOLOGADA'}, {'tese': 'TESE PLACAR Y', 'resultado': 'DESFAVORAVEL'}]}

    d7.texto_integral = 'Homologo o reconhecimento da União quanto ao trajeto.'
    db.session.commit()
    simulado = placar.preencher(1, homologacao_mista=True)
    check('mistas: só decisões de mérito que falam em homologação', simulado['decisoes'] == 1, simulado)
    agente = _AgenteMista()
    feito = placar.preencher(1, gravar=True, homologacao_mista=True, agente=agente, workers=1)
    db.session.refresh(d7)
    check('mistas: só a tese homologada muda; a outra fica como estava',
          d7.resultado_por_tese_json == [{'tese': 'TESE PLACAR X', 'resultado': 'homologada'},
                                         {'tese': 'TESE PLACAR Y', 'resultado': 'favoravel'}]
          and d7.tipo_julgamento == 'merito', d7.resultado_por_tese_json)
    check('mistas: relatório diz quais foram ajustadas', feito['mistas'] == [{'id': d7.id, 'teses': ['TESE PLACAR X']}], feito)
    check('mistas: rodar de novo não muda nada',
          placar.preencher(1, gravar=True, homologacao_mista=True, agente=agente, workers=1)['mistas'] == [])

    for d in (d1, d2, d3, d4, d5, d6, d7):
        db.session.delete(d)
    tese_x.catalog_theses.clear()
    db.session.delete(db.session.get(JudicialLegalThesis, 10))
    db.session.commit()


def _pdf_com_texto(paginas):
    import fitz
    doc = fitz.open()
    for texto in paginas:
        pagina = doc.new_page()
        pagina.insert_textbox(fitz.Rect(50, 50, 550, 800), texto, fontsize=11)
    dados = doc.tobytes()
    doc.close()
    return dados


def test_indice():
    print('\n7b. Índice próprio da jurisprudência (inteiro teor, parecidas)')
    from werkzeug.datastructures import FileStorage
    from app.models import JurisprudenceDecision as D
    from app.services import jurisprudence_upload_service as up
    from app.services import jurisprudence_thesis_service as ts
    from qdrant_client.http import models as rest

    ids = [d.id for d in D.query.filter_by(law_firm_id=1).all()]
    _indice.agendar(1, ids)
    indexadas = D.query.filter_by(law_firm_id=1, index_status='indexada').count()
    esperado = len(ids) if MEILI_NO_AR else 0
    check('toda decisão entra no índice pela ficha, mesmo sem PDF', indexadas == esperado,
          f'{indexadas}/{len(ids)} (Meilisearch {"no ar" if MEILI_NO_AR else "fora"})')
    pontos = INDICE_TESTE.qdrant.count('jurisprudence_test', exact=True).count
    check('o Qdrant recebe um ponto de ficha por decisão', pontos == len(ids), pontos)

    sentenca = D.query.filter_by(law_firm_id=1, processo_digits='50033211020234047207').first()
    pdf = _pdf_com_texto(['Vistos. A empresa pede a exclusao do beneficio acidentario.',
                          'O laudo pericial afastou a concausalidade do evento ocupacional. Julgo procedente.'])
    with app.test_request_context():
        r = up.anexar_em_lote(1, [
            FileStorage(stream=io.BytesIO(pdf), filename='SENTENCA - 5003321-10.2023.4.04.7207.pdf'),
            FileStorage(stream=io.BytesIO(pdf), filename='nao-existe.pdf'),
        ])
    sentenca = db.session.get(D, sentenca.id)
    check('lote casa o PDF com a decisão pelo nome do arquivo', r['anexadas'] == 1 and r['sem_par'] == ['nao-existe.pdf'], r)
    check('o inteiro teor é extraído, página a página, sem IA',
          sentenca.texto_paginas == 2 and 'concausalidade' in (sentenca.texto_integral or ''), sentenca.texto_paginas)
    check('a decisão com PDF ganha um ponto por página', sentenca.index_chunks == 3, sentenca.index_chunks)

    caminho_md = os.path.join(PASTA_TMP, 'decisao.md')
    with open(caminho_md, 'w', encoding='utf-8') as f:
        f.write('## 1. RELATÓRIO\n\nA empresa pede a exclusão.\n\n## 2. VOTO\n\nO nexo foi afastado.')
    paginas_md = _indice.extrair_paginas(caminho_md)
    check('inteiro teor do .md sai lido direto', paginas_md and 'nexo foi afastado' in paginas_md[0], paginas_md)

    if MEILI_NO_AR:
        achados = _indice.buscar_inteiro_teor(1, 'concausalidade', indice=INDICE_TESTE)
        check('busca no inteiro teor acha o termo que só está no PDF',
              achados and achados[0]['decision_id'] == sentenca.id and achados[0]['page'] == 2, achados)
        check('o trecho vem grifado e escapado', achados and '<mark>concausalidade</mark>' in achados[0]['trecho'])
        check('uma linha por decisão (distinct)', len({a['decision_id'] for a in achados}) == len(achados))
        check('outro escritório não enxerga', _indice.buscar_inteiro_teor(2, 'concausalidade', indice=INDICE_TESTE) == [])
        por_numero = _indice.buscar_inteiro_teor(1, '5003321-10.2023.4.04.7207', indice=INDICE_TESTE)
        check('número de processo vira filtro exato', [a['decision_id'] for a in por_numero] == [sentenca.id], por_numero)
        filtrado = _indice.buscar_inteiro_teor(1, 'concausalidade', resultados=['desfavoravel'], indice=INDICE_TESTE)
        check('filtro de resultado vale no inteiro teor', filtrado == [], filtrado)
    else:
        check('Meilisearch fora — busca devolve "indisponível" em vez de quebrar',
              _indice.buscar_inteiro_teor(1, 'x', indice=INDICE_TESTE) is None)

    if MEILI_NO_AR:
        acordao = D.query.filter_by(law_firm_id=1, tipo_documento='acordao', processo_digits='50123456720214047205').first()
        vizinhas = _indice.parecidas(acordao, indice=INDICE_TESTE) or []
        check('parecidas nunca devolve a própria decisão', vizinhas and acordao.id not in [v['decision_id'] for v in vizinhas],
              vizinhas)
        from app.models import JurisprudenceThesis as T
        bis = T.query.filter_by(law_firm_id=1, key='BIS IN IDEM').first()
        embargos = D.query.filter_by(law_firm_id=1, tipo_documento='embargos').first()
        with app.test_request_context():
            ts.ligar(1, bis.id, [3])
        payload = INDICE_TESTE.qdrant.retrieve('jurisprudence_test', ids=[_indice.id_do_ponto(embargos.id, 0)])[0].payload
        check('ligar tese atualiza o catálogo no payload, sem reindexar', 3 in payload['catalogo_ids'], payload['catalogo_ids'])

    def contar(decision_id):
        return INDICE_TESTE.qdrant.count('jurisprudence_test', count_filter=rest.Filter(must=[
            rest.FieldCondition(key='decision_id', match=rest.MatchValue(value=decision_id))]), exact=True).count
    antes = contar(sentenca.id)
    _indice.remover(1, sentenca.id, indice=INDICE_TESTE)
    check('remover apaga os pontos da decisão', antes == 3 and contar(sentenca.id) == 0, (antes, contar(sentenca.id)))
    _indice.agendar(1, [sentenca.id])
    check('e reindexar a partir do banco não relê o PDF', contar(sentenca.id) == 3)

    class _BaixarFalso:
        def __init__(self):
            self.chamadas = 0

        def __call__(self, drive_id, pasta):
            from app.services.impugnacao_import_service import DriveAccessError
            self.chamadas += 1
            raise DriveAccessError('Arquivo sem compartilhamento público no Drive — libere o acesso.')
    baixar = _BaixarFalso()
    sem_pdf = [d.id for d in D.query.filter_by(law_firm_id=1).filter(D.pdf_path.is_(None), D.drive_link.isnot(None)).all()]
    r = up.baixar_do_drive(1, sem_pdf, baixar=baixar, pausa=0)
    check('Drive sem compartilhamento: para depois de 3 bloqueios seguidos',
          r['parou_por_bloqueio'] and baixar.chamadas == 3, (r, baixar.chamadas))
    check('o motivo fica na decisão para a tela', up.cobertura(1)['drive_erros'] == 3, up.cobertura(1))


def test_geracao():
    print('\n8. Geração da impugnação')
    from app.services import jurisprudence_generation_service as g

    class _Processo:
        process_number = '5009876-12.2025.4.04.7205'
        tribunal_name = 'TRF4'
        section = ''
        origin_unit = '2ª Vara Federal de Blumenau'
        judge_name = ''
    sugestoes = g.sugestoes_por_tese(1, _Processo(), [1])
    check('uma entrada por tese do catálogo', [s['tese'] for s in sugestoes] == ['TRAJETO - B91'])
    decisoes = sugestoes[0]['decisoes']
    check('favorável vem antes de parcial', decisoes[0]['resultado'] == 'favoravel', [d['resultado'] for d in decisoes])
    check('desfavorável aparece, marcada como contrária e desmarcada',
          any(d['contraria'] and not d['marcada'] for d in decisoes), decisoes)
    pares = g.pares_do_formulario([f"{decisoes[0]['id']}:1", f"{decisoes[-1]['id']}:1", 'lixo', f"{decisoes[0]['id']}:1"])
    check('pares do formulário sem repetição e sem lixo', len(pares) == 2, pares)
    bloco = g.bloco_do_prompt(1, pares)
    check('bloco traz a tese e a citação pronta', '[Tese: TRAJETO - B91]' in bloco and '(TRF4' in bloco, bloco[:300])
    check('decisão desfavorável vai rotulada CONTRÁRIA', 'CONTRÁRIA' in bloco)
    check('o bloco diz que a escolha do advogado prevalece sobre o catálogo da Seção 6',
          'prevalecem sobre a jurisprudência do catálogo da Seção 6' in bloco and 'DEVE ser citada inline' in bloco)

    from app.models import JurisprudenceDecision as D
    a_favor, contraria = db.session.get(D, pares[0]['decision_id']), db.session.get(D, pares[1]['decision_id'])
    texto_com_as_duas = (f'... conforme o TRF4 ({a_favor.processo}) ... e, embora o processo '
                         f'{contraria.processo_digits[:7]}.{contraria.processo_digits[7:9]}.{contraria.processo_digits[9:13]}.'
                         f'{contraria.processo_digits[13]}.{contraria.processo_digits[14:16]}.{contraria.processo_digits[16:]} '
                         'tenha decidido em sentido contrário...')
    check('citada com qualquer pontuação conta como citada', g.nao_citadas(1, pares, texto_com_as_duas) == [])
    avisos = g.avisos_de_citacao(1, pares, 'peça sem nenhum número de processo')
    check('as duas ausentes viram dois itens de checklist', len(avisos) == 2 and all(a.startswith('- [ ]') for a in avisos),
          avisos)
    check('a contrária ausente é cobrada como "não enfrentada"',
          any('contrária' in a and 'não foi enfrentada' in a for a in avisos), avisos)
    check('outro escritório não confere nada', g.avisos_de_citacao(2, pares, '') == [])
    check('bloco de outro escritório vem vazio', g.bloco_do_prompt(2, pares) == '')
    check('pares_confirmados lê o JSON da versão', g.pares_confirmados({'jurisprudence': pares}) == pares)


def test_rotas():
    print('\n9. Rotas')
    from app.models import JurisprudenceDecision as D
    cliente = app.test_client()
    with cliente.session_transaction() as sessao:
        sessao.update(user_id=1, law_firm_id=1, user_role='admin')

    def get(url):
        return cliente.get(url, follow_redirects=False)

    for url in ('/process-panel/jurisprudencia/', '/process-panel/jurisprudencia/?q=trajeto&tribunal=TRF4',
                '/process-panel/jurisprudencia/?agrupar=decisao&original=ACIDENTE+DE+TRAJETO', '/process-panel/jurisprudencia/teses',
                '/process-panel/jurisprudencia/teses?filtro=todas', '/process-panel/jurisprudencia/enviar',
                '/process-panel/jurisprudencia/importar'):
        resp = get(url)
        check(f'GET {url} → 200', resp.status_code == 200, resp.status_code)
    import io
    import openpyxl
    from app.models import JurisprudenceThesis as T
    from app.services import jurisprudence_thesis_service as ts
    pendente = next(l['tese'] for l in ts.listar(1, 'pendentes')['linhas'])
    pendente.suggestion_json = {'catalog_ids': [1], 'merge_into_id': None, 'sem_equivalente': False,
                                'motivo': 'trajeto casa com o catálogo'}
    db.session.commit()
    resp = get('/process-panel/jurisprudencia/teses/exportar?filtro=pendentes')
    check('exportar teses devolve .xlsx', resp.status_code == 200 and resp.mimetype.endswith('spreadsheetml.sheet'),
          (resp.status_code, resp.mimetype))
    ws = openpyxl.load_workbook(io.BytesIO(resp.data)).active
    linhas = list(ws.iter_rows(values_only=True))
    check('planilha tem as pendentes da tela, uma por linha',
          len(linhas) - 1 == ts.listar(1, 'pendentes')['totais']['pendentes'], len(linhas))
    linha = next((l for l in linhas[1:] if l[0] == pendente.id), None)
    check('linha traz a grafia e a sugestão da IA',
          linha is not None and linha[1] == pendente.name and linha[6] and linha[9] == 'trajeto casa com o catálogo',
          linha)
    check('colunas da curadoria vêm vazias', linha is not None and linha[10] is None and linha[11] is None, linha)
    db.session.get(T, pendente.id).suggestion_json = None
    db.session.commit()

    d = D.query.filter_by(law_firm_id=1, tipo_documento='acordao').first()
    resp = get(f'/process-panel/jurisprudencia/decisao/{d.id}')
    check('página da decisão abre', resp.status_code == 200 and 'Citação pronta' in resp.get_data(as_text=True))
    check('edição abre', get(f'/process-panel/jurisprudencia/decisao/{d.id}/editar').status_code == 200)

    caminho_md = os.path.join(PASTA_TMP, 'rota.md')
    with open(caminho_md, 'w', encoding='utf-8') as f:
        f.write('# Acórdão\n\n<script>alert(1)</script>')
    d.pdf_path = caminho_md
    db.session.commit()
    pagina = get(f'/process-panel/jurisprudencia/decisao/{d.id}').get_data(as_text=True)
    check('decisão com .md mostra a aba Markdown', 'bi-markdown' in pagina)
    resp = get(f'/process-panel/jurisprudencia/decisao/{d.id}/pdf')
    check('arquivo .md é servido como texto puro, nunca HTML',
          resp.status_code == 200 and resp.mimetype == 'text/plain'
          and resp.headers.get('X-Content-Type-Options') == 'nosniff', (resp.status_code, resp.mimetype))
    resp.close()
    d = db.session.get(D, d.id)
    d.pdf_path = None
    db.session.commit()
    resp = cliente.post(f'/process-panel/jurisprudencia/decisao/{d.id}/editar',
                        data={'processo': d.processo, 'tribunal': d.tribunal, 'orgao_julgador': d.orgao_julgador,
                              'tipo_documento': 'acordao', 'resultado': 'favoravel', 'uf': d.uf,
                              'relator': d.relator, 'data_julgamento': d.data_julgamento.isoformat(),
                              'classe_processual': d.classe_processual, 'parte_autora': d.parte_autora,
                              'vigencia_fap': d.vigencia_texto, 'motivo_resultado': d.motivo_resultado,
                              'resumo_executivo': d.resumo_executivo, 'ementa': d.ementa,
                              'teses': '\n'.join(d.teses_brutas_json), 'fundamentos': '\n'.join(d.fundamentos_json),
                              'precedentes': '\n'.join(d.precedentes_json),
                              'argumentos_acolhidos': '', 'argumentos_rejeitados': ''})
    d = db.session.get(D, d.id)
    check('POST de correção grava e marca o campo', resp.status_code == 302 and d.resultado == 'favoravel'
          and 'resultado' in (d.manual_fields_json or []), d.manual_fields_json)
    check('API do wizard devolve JSON', get('/process-panel/jurisprudencia/api/buscar?q=trajeto').is_json)

    resp = cliente.post('/process-panel/jurisprudencia/importar',
                        data={'arquivo': (planilha_xlsx(LINHAS), 'BANCO.xlsx')}, content_type='multipart/form-data')
    check('upload da planilha leva à conferência', resp.status_code == 302 and '/importar/' in resp.headers['Location'])
    resp = get(resp.headers['Location'])
    check('conferência mostra que nada é novo', resp.status_code == 200 and 'Nada novo para importar' in resp.get_data(as_text=True))

    resp = cliente.post('/process-panel/jurisprudencia/teses/1/descartar-sugestao', data={'voltar': 'https://malicioso.example/'})
    check('"voltar" externo é ignorado', resp.status_code == 302 and 'malicioso' not in resp.headers['Location'])

    outro = app.test_client()
    with outro.session_transaction() as sessao:
        sessao.update(user_id=2, law_firm_id=2, user_role='admin')
    check('outro escritório não vê a decisão (404)', outro.get(f'/process-panel/jurisprudencia/decisao/{d.id}').status_code == 404)
    check('outro escritório vê a base vazia', 'A base ainda está vazia' in outro.get('/process-panel/jurisprudencia/').get_data(as_text=True))


def test_geracao_no_painel():
    print('\n10. Geração no Painel de Processos (wizard, gravação, worker, detalhe)')
    from app.models import (JudicialProcess, JudicialProcessBenefit, JudicialLegalThesis,
                            JudicialProcessGeneratedDocument, JurisprudenceDecision as D)
    from app.blueprints import process_panel as pp
    processo = JudicialProcess(law_firm_id=1, user_id=1, process_number='5009876-12.2025.4.04.7205',
                               title='Cerâmica Sul', tribunal='TRF4', origin_unit='2ª Vara Federal de Blumenau')
    db.session.add(processo)
    db.session.flush()
    beneficio = JudicialProcessBenefit(process_id=processo.id, benefit_number='6012389500')
    beneficio.legal_theses = [db.session.get(JudicialLegalThesis, 1)]
    db.session.add(beneficio)
    db.session.commit()

    cliente = app.test_client()
    with cliente.session_transaction() as sessao:
        sessao.update(user_id=1, law_firm_id=1, user_role='admin')
    base = f'/process-panel/{processo.id}/documentos-gerados'
    resp = cliente.post(f'{base}/preview-documentos',
                        json={'document_type': 'impugnacao_contestacao', 'selections': [f'{beneficio.id}:1']})
    dados = resp.get_json() or {}
    juris = dados.get('jurisprudencia') or []
    check('preview traz a jurisprudência da tese do benefício',
          resp.status_code == 200 and juris and juris[0]['tese'] == 'TRAJETO - B91', dados.get('jurisprudencia_erro'))
    resp = cliente.post(f'{base}/preview-documentos',
                        json={'document_type': 'manifestacao', 'selections': [f'{beneficio.id}:1']})
    check('fora da impugnação não traz jurisprudência', resp.get_json().get('jurisprudencia') is None)

    novo = [r.rule for r in app.url_map.iter_rules() if r.endpoint == 'process_panel.generated_document_new'][0]
    resp = cliente.get(novo.replace('<int:process_id>', str(processo.id)))
    check('wizard abre com o bloco de jurisprudência',
          resp.status_code == 200 and 'docs-jurisprudence-block' in resp.get_data(as_text=True), resp.status_code)

    disparos = []
    original = pp._spawn_generated_document_generation
    pp._spawn_generated_document_generation = lambda *a, **k: disparos.append(a)
    try:
        escolhida = juris[0]['decisoes'][0]['id']
        resp = cliente.post(f'{base}/gerar', data={
            'document_type': 'impugnacao_contestacao', 'selections[]': [f'{beneficio.id}:1'],
            'documents_confirmed': '1', 'confirmed_jurisprudence[]': [f'{escolhida}:1', 'lixo'],
        })
    finally:
        pp._spawn_generated_document_generation = original
    doc = JudicialProcessGeneratedDocument.query.filter_by(process_id=processo.id).first()
    confirmado = doc.current_version.confirmed_documents_json if doc else None
    check('a escolha é gravada na versão como pares',
          resp.status_code == 302 and confirmado and confirmado.get('jurisprudence') == [{'decision_id': escolhida, 'thesis_id': 1}],
          confirmado)

    capturado = {}

    class _AgenteFalso:
        def __init__(self, model_name=None):
            pass

        def dispatch(self, *args, **kwargs):
            capturado.update(kwargs)
            return {}, 'texto gerado'
    processo_id, doc_id, versao_id = processo.id, doc.id, doc.current_version_id
    originais = (pp.AgentGeneratedDocument, pp._resolve_latest_contestation_pdf_path,
                 pp._resolve_latest_contestation_summary_payload)
    # A geração exige a contestação do processo — fora do escopo deste teste.
    pp.AgentGeneratedDocument = _AgenteFalso
    pp._resolve_latest_contestation_pdf_path = lambda processo: None
    pp._resolve_latest_contestation_summary_payload = lambda processo, firma: None
    try:
        pp._run_generated_document_generation(app, 1, processo_id, doc_id, versao_id, None, 'fake')
    finally:
        (pp.AgentGeneratedDocument, pp._resolve_latest_contestation_pdf_path,
         pp._resolve_latest_contestation_summary_payload) = originais
    from app.models import JudicialProcessGeneratedDocumentVersion as V
    versao = db.session.get(V, versao_id)
    bloco = capturado.get('jurisprudence_block') or ''
    decisao = db.session.get(D, escolhida)
    check('o worker entrega o bloco ao agente, com a citação da decisão escolhida',
          '[Tese: TRAJETO - B91]' in bloco and (decisao.processo or '')[:15] in bloco,
          f'{versao.generation_status} {versao.error_message} {bloco[:200]}')
    html_detalhe = cliente.get(f'{base}/{doc_id}').get_data(as_text=True)
    check('detalhe marca a decisão selecionada que não foi citada', 'não citada' in html_detalhe)
    check('a peça que não citou a decisão marcada ganha item de checklist nas notas internas',
          'Jurisprudência marcada não foi citada na tese "TRAJETO - B91"' in (versao.internal_notes or ''),
          versao.internal_notes)

    # Agora o gerador cita: nenhum aviso.
    _AgenteFalso.dispatch = lambda self, *a, **k: ({}, f'Nesse sentido: (TRF4, {decisao.processo}).')
    pp.AgentGeneratedDocument = _AgenteFalso
    pp._resolve_latest_contestation_pdf_path = lambda processo: None
    pp._resolve_latest_contestation_summary_payload = lambda processo, firma: None
    try:
        versao.generation_status = 'processing'
        db.session.commit()
        pp._run_generated_document_generation(app, 1, processo_id, doc_id, versao_id, None, 'fake')
    finally:
        (pp.AgentGeneratedDocument, pp._resolve_latest_contestation_pdf_path,
         pp._resolve_latest_contestation_summary_payload) = originais
    versao = db.session.get(V, versao_id)
    check('a peça que citou não ganha aviso', 'Jurisprudência marcada' not in (versao.internal_notes or ''),
          versao.internal_notes)

    resp = cliente.get(f'{base}/{doc_id}')
    html_detalhe = resp.get_data(as_text=True)
    check('detalhe lista a jurisprudência selecionada',
          resp.status_code == 200 and 'Jurisprudência selecionada' in html_detalhe, resp.status_code)
    check('a que foi citada não leva o selo "não citada"', 'não citada' not in html_detalhe)

    selecao = db.session.get(V, versao_id).confirmed_documents_json
    cliente.post(f'{base}/{doc_id}/salvar', data={'content': 'Texto editado à mão.'})
    doc = db.session.get(JudicialProcessGeneratedDocument, doc_id)
    check('a versão editada à mão herda a seleção', doc.current_version.confirmed_documents_json == selecao,
          doc.current_version.confirmed_documents_json)
    check('e o card continua na tela depois de editar',
          'Documentos Utilizados' in cliente.get(f'{base}/{doc_id}').get_data(as_text=True))

    disparos = []
    original = pp._spawn_generated_document_generation
    pp._spawn_generated_document_generation = lambda *a, **k: disparos.append(a)
    try:
        cliente.post(f'{base}/{doc_id}/regerar', data={})
    finally:
        pp._spawn_generated_document_generation = original
    doc = db.session.get(JudicialProcessGeneratedDocument, doc_id)
    check('regerar reaproveita a seleção do advogado (não volta ao automático)',
          disparos and doc.current_version.confirmed_documents_json == selecao, doc.current_version.confirmed_documents_json)
    check('a cópia é independente da versão de origem',
          doc.current_version.confirmed_documents_json is not db.session.get(V, versao_id).confirmed_documents_json)


def test_reset():
    print('\n10b. Resetar a base')
    from app.models import (User, JurisprudenceDecision as D, JurisprudenceThesis as T, JurisprudenceUpload as U,
                            JudicialLegalThesis, JudicialProcessGeneratedDocument, jurisprudence_decision_theses,
                            jurisprudence_thesis_catalog_links)
    from app.services import jurisprudence_service as svc
    from qdrant_client.http import models as rest

    # O outro escritório tem base própria, que tem de sobreviver.
    outra = svc.criar_decisao(2, {'processo': '5000001-11.2024.4.04.7200', 'tipo_documento': 'SENTENCA',
                                  'resultado': 'FAVORAVEL', 'teses': ['ACIDENTE DE TRAJETO']},
                              source='planilha', resolvedor=svc.ResolvedorDeTeses(2))
    db.session.commit()
    _indice.agendar(2, [outra.id])
    db.session.add(User(id=3, law_firm_id=1, name='Advogado', email='adv@b.c', password_hash='x', role='lawyer'))
    db.session.commit()

    def pontos(firma):
        return INDICE_TESTE.qdrant.count('jurisprudence_test', count_filter=rest.Filter(must=[
            rest.FieldCondition(key='law_firm_id', match=rest.MatchValue(value=firma))]), exact=True).count

    antes = D.query.filter_by(law_firm_id=1).count()
    comum = app.test_client()
    with comum.session_transaction() as sessao:
        sessao.update(user_id=3, law_firm_id=1, user_role='lawyer')
    comum.post('/process-panel/jurisprudencia/resetar', data={'confirmacao': 'RESETAR'})
    check('quem não é admin não reseta', D.query.filter_by(law_firm_id=1).count() == antes)

    admin = app.test_client()
    with admin.session_transaction() as sessao:
        sessao.update(user_id=1, law_firm_id=1, user_role='admin')
    check('a zona de perigo aparece para admin',
          'Resetar a base' in admin.get('/process-panel/jurisprudencia/').get_data(as_text=True))
    check('e não aparece para quem não é admin',
          'Resetar a base' not in comum.get('/process-panel/jurisprudencia/').get_data(as_text=True))
    admin.post('/process-panel/jurisprudencia/resetar', data={'confirmacao': 'apagar'})
    check('confirmação errada não apaga nada', D.query.filter_by(law_firm_id=1).count() == antes)

    fila = U(law_firm_id=1, original_filename='lendo.pdf', file_path='/x.pdf', status=U.STATUS_QUEUED)
    db.session.add(fila)
    db.session.commit()
    admin.post('/process-panel/jurisprudencia/resetar', data={'confirmacao': 'RESETAR'})
    check('com leitura em andamento, o reset é recusado', D.query.filter_by(law_firm_id=1).count() == antes)
    db.session.delete(fila)
    db.session.commit()

    import glob
    check('há o que apagar antes do reset', antes > 0 and pontos(1) > 0 and glob.glob(os.path.join(PASTA_TMP, '1', '*')),
          (antes, pontos(1)))
    resp = admin.post('/process-panel/jurisprudencia/resetar', data={'confirmacao': 'resetar'})
    check('reset aceita a palavra sem diferenciar maiúscula', resp.status_code == 302)
    db.session.expire_all()
    check('decisões, teses e fila do escritório apagadas',
          (D.query.filter_by(law_firm_id=1).count(), T.query.filter_by(law_firm_id=1).count(),
           U.query.filter_by(law_firm_id=1).count()) == (0, 0, 0))
    ligacoes = db.session.query(jurisprudence_decision_theses).count()
    catalogo = db.session.query(jurisprudence_thesis_catalog_links).join(
        T, T.id == jurisprudence_thesis_catalog_links.c.thesis_id).filter(T.law_firm_id == 1).count()
    check('nenhuma ligação órfã fica para trás', ligacoes == 1 and catalogo == 0, (ligacoes, catalogo))
    check('arquivos do escritório apagados', not os.path.exists(os.path.join(PASTA_TMP, '1')))
    check('pontos do escritório saem do Qdrant', pontos(1) == 0)
    if MEILI_NO_AR:
        check('e do Meilisearch', _indice.buscar_inteiro_teor(1, 'trajeto', indice=INDICE_TESTE) == [])
    check('o catálogo do painel não é tocado', JudicialLegalThesis.query.filter_by(law_firm_id=1).count() == 4)
    check('o outro escritório continua intacto',
          D.query.filter_by(law_firm_id=2).count() == 1 and pontos(2) == 1)
    doc = JudicialProcessGeneratedDocument.query.filter_by(law_firm_id=1).first()
    check('a peça gerada que citou decisões continua abrindo',
          admin.get(f'/process-panel/{doc.process_id}/documentos-gerados/{doc.id}').status_code == 200)


def test_planilha_real():
    print('\n11. Planilha real do escritório (se estiver no diretório)')
    if not os.path.exists(PLANILHA_REAL):
        check('planilha real ausente — pulado', True)
        return
    from app.models import LawFirm
    from app.services import jurisprudence_import_service as imp
    from app.services import jurisprudence_search_service as s
    db.session.add(LawFirm(id=3, name='Real', cnpj='00000000000353'))
    db.session.commit()
    c = imp.conferir(3, PLANILHA_REAL)
    check('515 lidas, 6 repetidas na própria planilha', (c['lidas'], c['repetidas_na_planilha']) == (515, 6),
          (c['lidas'], c['repetidas_na_planilha']))
    check('155 textos de tribunal → 8 siglas', (c['padronizacao']['tribunais_brutos'], len(c['padronizacao']['siglas'])) == (155, 8))
    check('251 grafias de tese → 219 teses', (c['padronizacao']['teses_brutas'], c['padronizacao']['teses']) == (251, 219))
    r = imp.importar(3, PLANILHA_REAL)
    check('importa 509', r['criadas'] == 509, r)
    from werkzeug.datastructures import MultiDict
    res = s.buscar(3, s.Filtros.do_request(MultiDict({'q': 'trajeto', 'tribunal': 'TRF4'})))
    check('trajeto no TRF4: 198 decisões', res['total'] == 198, res['total'])


def main():
    print('=' * 60)
    print('BASE DE JURISPRUDÊNCIA')
    print('=' * 60)
    test_normalizacao()
    with app.app_context():
        assert DB_FILE in str(db.engine.url), 'ABORTADO: fora do sandbox'
        _preparar_base()
        test_importacao()
        test_teses()
        test_busca()
        test_tese_original()
        test_correcao_manual()
        test_agente()
        test_fila()
        test_embargos()
        test_placar()
        test_indice()
        test_geracao()
    test_rotas_ctx()
    with app.app_context():
        test_geracao_no_painel()
        test_reset()
        test_planilha_real()
    print('\n' + '=' * 60)
    if FALHAS:
        print(f'❌ {len(FALHAS)} falha(s): {", ".join(FALHAS)}')
        return 1
    print('✅ Todos os testes passaram')
    return 0


def test_rotas_ctx():
    with app.app_context():
        test_rotas()


if __name__ == '__main__':
    try:
        sys.exit(main())
    finally:
        import shutil
        for sobra in (DB_FILE,):
            if os.path.exists(sobra):
                os.remove(sobra)
        shutil.rmtree(PASTA_TMP, ignore_errors=True)
        if MEILI_NO_AR:
            INDICE_TESTE.meili.delete_index_if_exists('jurisprudence_test')
