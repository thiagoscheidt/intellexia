#!/usr/bin/env python3
"""
Testes do saneador de achados do Revisor FAP
(app/agents/fap_review/finding_sanitizer.py).

Função pura: não precisa de rede, banco, LLM nem contexto Flask.

    uv run python tests/test_fap_review_finding_sanitizer.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.fap_review.finding_sanitizer import (
    sanear, fingerprint_achado, dias_entre_beneficios)

_falhas = []


def check(nome: str, condicao: bool, detalhe: str = '') -> None:
    if condicao:
        print(f'  ✅ {nome}')
    else:
        print(f'  ❌ {nome}{" — " + detalhe if detalhe else ""}')
        _falhas.append(nome)


def achado(**kwargs) -> dict:
    """Achado mínimo válido, com os campos que o saneador lê."""
    base = {
        'category': 'CAT-1',
        'severity': 'CRÍTICO',
        'description': 'Descrição do achado',
        'location': 'Qualificação, parágrafo 1',
        'location_excerpt': None,
        'correction': None,
        'manual_reference': '1.1',
    }
    base.update(kwargs)
    return base


# Trecho real da inicial que gerou os relatos de RPI-12 no documento de feedbacks.
PETICAO = (
    'SENDAS DISTRIBUIDORA S.A., pessoa jurídica de direito privado, inscrita no '
    'CNPJ sob o nº 06.057.223/0001-71, com endereço Avenida Ayrton Senna, nº 06000, '
    'Lot 2 Pal 48959 Anexo A, Jacarepaguá, Rio de Janeiro/RJ, CEP 22.775-005 e suas '
    'filiais, vem, perante Vossa Excelência,'
)


# ── R1 — RPI-12: sugestão idêntica ao que já está no documento ──────────

def test_r1_descarta_sugestao_ja_presente_no_documento():
    print('\n1. R1 — sugestão que o documento já atende')

    # Caso literal do feedback: o CEP está correto e a IA manda "corrigir" para
    # exatamente o que está escrito.
    cep = achado(
        description="CEP '22.775-005' grafado incorretamente, sem ponto separador após o segundo dígito.",
        correction="Corrigir para 'CEP 22.775-005'",
    )
    mantidos, descartes = sanear([cep], PETICAO)

    check('achado do CEP é descartado', mantidos == [], f'sobraram {len(mantidos)}')
    check('registra exatamente 1 descarte', len(descartes) == 1, str(descartes))
    if descartes:
        check('descarte diz a regra', descartes[0].get('regra') == 'R1', str(descartes[0]))
        check('descarte guarda o achado', descartes[0].get('achado') == cep)
        check('descarte tem motivo legível',
              'já' in (descartes[0].get('motivo') or '').lower(),
              repr(descartes[0].get('motivo')))


def test_r1_descarta_razao_social_identica():
    print('\n2. R1 — razão social sugerida igual à do documento')

    sendas = achado(
        description="Razão social 'SENDAS DISTRIBUIDORA S.A.' grafada como "
                    "'SENDAS DISTRIBUIDORA S.A.' (sem ponto) na qualificação.",
        correction="Corrigir para 'SENDAS DISTRIBUIDORA S.A.'",
    )
    mantidos, _ = sanear([sendas], PETICAO)

    check('achado da razão social é descartado', mantidos == [], f'sobraram {len(mantidos)}')


def test_r1_preserva_correcao_real():
    print('\n3. R1 — correção legítima sobrevive')

    real = achado(
        description="CNPJ da autora diverge do que consta no cartão CNPJ.",
        correction="Corrigir para '06.057.223/0001-72'",
    )
    mantidos, descartes = sanear([real], PETICAO)

    check('achado legítimo é mantido', mantidos == [real], f'mantidos={len(mantidos)}')
    check('nada foi descartado', descartes == [], str(descartes))


def test_r1_preserva_correcao_so_de_caixa():
    print('\n4. R1 — correção que muda só a caixa é achado de verdade')

    # "Sendas Distribuidora S.A." não está no documento; lá está em caixa alta.
    # Comparar sem diferenciar maiúsculas descartaria um achado legítimo.
    caixa = achado(
        description='Razão social grafada em caixa alta, fora do padrão do manual.',
        correction="Corrigir para 'Sendas Distribuidora S.A.'",
    )
    mantidos, _ = sanear([caixa], PETICAO)

    check('correção de caixa é mantida', len(mantidos) == 1, f'mantidos={len(mantidos)}')


def test_r1_ignora_achado_sem_correcao():
    print('\n5. R1 — achado sem sugestão não é tocado')

    sem = achado(description='Falta a data do acidente no tópico 4.', correction=None)
    mantidos, descartes = sanear([sem], PETICAO)

    check('achado sem correção é mantido', mantidos == [sem])
    check('nada descartado', descartes == [])


def test_r1_sem_documento_nao_descarta():
    print('\n6. R1 — sem texto do documento, não há o que comparar')

    cep = achado(
        description="CEP '22.775-005' grafado incorretamente.",
        correction="Corrigir para 'CEP 22.775-005'",
    )
    mantidos, descartes = sanear([cep], '')

    check('mantém o achado quando não há documento', mantidos == [cep])
    check('nada descartado', descartes == [])


# ── R2 — RPI-13: o mesmo achado apontado mais de uma vez ────────────────

def test_r2_deduplica_achado_repetido():
    print('\n7. R2 — achado repetido aparece uma vez só')

    # Caso literal do feedback: o mesmo B91 apontado nos pontos 15 e 21.
    texto = ('Benefício B91 nº 6214157201 já foi tratado no tópico 11 da petição '
             'inicial, mas não foi incluído na tabela de pedidos.')
    ponto15 = achado(description=texto, location='Tabela de pedidos',
                     correction='Incluir o benefício na tabela de pedidos.')
    ponto21 = achado(description=texto, location='Tabela de pedidos',
                     correction='Incluir o benefício na tabela de pedidos.')

    mantidos, descartes = sanear([ponto15, ponto21], PETICAO)

    check('sobra um único achado', len(mantidos) == 1, f'sobraram {len(mantidos)}')
    check('registra 1 descarte', len(descartes) == 1, str(len(descartes)))
    if descartes:
        check('descarte diz a regra', descartes[0].get('regra') == 'R2', str(descartes[0].get('regra')))
        check('motivo fala de repetição',
              'repet' in (descartes[0].get('motivo') or '').lower()
              or 'duplic' in (descartes[0].get('motivo') or '').lower(),
              repr(descartes[0].get('motivo')))


def test_r2_mantem_a_primeira_ocorrencia():
    print('\n8. R2 — quem fica é a primeira ocorrência')

    primeiro = achado(description='Mesmo texto', location='Tópico 4', location_excerpt='trecho A')
    segundo = achado(description='Mesmo texto', location='Tópico 4', location_excerpt='trecho B')

    mantidos, _ = sanear([primeiro, segundo], PETICAO)

    check('mantém o primeiro', mantidos == [primeiro], str(mantidos))


def test_r2_achados_diferentes_sobrevivem():
    print('\n9. R2 — achados distintos não se anulam')

    a = achado(description='Falta a CAT do benefício 6214157201.')
    b = achado(description='Falta a CAT do benefício 6408721579.')

    mantidos, descartes = sanear([a, b], PETICAO)

    check('os dois são mantidos', len(mantidos) == 2, f'mantidos={len(mantidos)}')
    check('nada descartado', descartes == [], str(descartes))


def test_fingerprint_ignora_o_trecho_citado():
    print('\n10. Fingerprint — trecho citado não entra na identidade')

    # Deliberado: no caso real os dois apontamentos citavam trechos diferentes
    # do mesmo problema. Entrando na identidade, a duplicata escaparia.
    a = achado(description='Mesmo problema', location_excerpt='um trecho')
    b = achado(description='Mesmo problema', location_excerpt='outro trecho')

    check('mesmo fingerprint', fingerprint_achado(a) == fingerprint_achado(b))


def test_fingerprint_acompanha_o_do_servico():
    print('\n11. Fingerprint — mesmo valor do usado para achado descartado')

    # Se divergirem, um achado marcado "não pertinente" numa revisão deixaria de
    # ser reconhecido na seguinte.
    from app.services.fap_review_service import build_finding_fingerprint

    exemplo = achado(description='Divergência de NIT', correction='Conferir no CNIS')
    check('sanitizer e serviço concordam',
          fingerprint_achado(exemplo) == build_finding_fingerprint(exemplo))


# ── R6 — falso positivo de razão social (regra que já existia no agente) ─

def test_r6_descarta_achado_que_diz_nao_haver_divergencia():
    print('\n12. R6 — achado sobre razão social que ele mesmo diz estar certa')

    auto = achado(
        description='Razão social da autora grafada de forma consistente em todo o documento, '
                    'sem divergências detectadas.',
    )
    mantidos, descartes = sanear([auto], PETICAO)

    check('achado é descartado', mantidos == [], f'sobraram {len(mantidos)}')
    check('regra é R6', descartes and descartes[0].get('regra') == 'R6',
          str(descartes[0].get('regra')) if descartes else 'sem descarte')


def test_r6_preserva_divergencia_real_de_razao_social():
    print('\n13. R6 — divergência real de razão social sobrevive')

    real = achado(
        description="Razão social da autora diverge entre a qualificação e a procuração.",
        correction="Uniformizar para 'MUNDIAL MIX COMERCIO DE ALIMENTOS LTDA'",
    )
    mantidos, _ = sanear([real], PETICAO)

    check('achado é mantido', mantidos == [real], f'mantidos={len(mantidos)}')


def test_r6_nao_toca_achado_de_outro_assunto():
    print('\n14. R6 — "sem divergência" fora de razão social não é descartado')

    outro = achado(description='Sem divergência nas datas, mas falta a CAT do benefício.')
    mantidos, _ = sanear([outro], PETICAO)

    check('achado é mantido', mantidos == [outro], f'mantidos={len(mantidos)}')



# ── R3 — RPI-07: achado dentro de citação direta ────────────────────────

# Petição com dois blocos de citação direta — uma transcrição de sentença e um
# artigo de lei — e texto próprio do advogado em volta. Os relatos do RPI-07
# são exatamente estes: o agente mandou uniformizar expressão dentro da
# transcrição e atualizar terminologia dentro da citação literal da lei.
PECA_COM_CITACAO = (
    'Como se depreende da r. sentença proferida nos autos, "o auxílio-doença '
    'acidentário concedido ao obreiro não guarda nexo com as atividades '
    'desenvolvidas na empresa reclamada", razão pela qual a autora requer a '
    'exclusão do benefício. Dispõe o artigo 22 da Lei nº 8.213/91 que "a empresa '
    'deverá comunicar o acidente do trabalho à Previdência Social até o primeiro '
    'dia útil seguinte ao da ocorrência". A autora comunicou o acidente do '
    'trabalho fora do prazo legal, o que não afasta o direito à revisão.'
)


def test_r3_descarta_achado_dentro_da_transcricao():
    print('\n15. R3 — achado dentro de citação direta')

    dentro = achado(
        category='CAT-3',
        description='Uniformizar a expressão "obreiro" para "trabalhador".',
        location='Fundamentação',
        location_excerpt='concedido ao obreiro não guarda nexo com as atividades',
    )
    mantidos, descartes = sanear([dentro], PECA_COM_CITACAO)
    check('achado é descartado', len(mantidos) == 0 and len(descartes) == 1)
    check('regra é R3', descartes and descartes[0]['regra'] == 'R3',
          descartes[0]['regra'] if descartes else 'nenhum descarte')


def test_r3_descarta_achado_dentro_da_citacao_de_lei():
    print('\n16. R3 — achado dentro de citação literal de lei')

    dentro = achado(
        category='CAT-6',
        description='Atualizar a terminologia: "Previdência Social" hoje é INSS.',
        location='Fundamentação',
        location_excerpt='comunicar o acidente do trabalho à Previdência Social',
    )
    mantidos, descartes = sanear([dentro], PECA_COM_CITACAO)
    check('achado é descartado', len(mantidos) == 0 and len(descartes) == 1)
    check('regra é R3', descartes and descartes[0]['regra'] == 'R3')


def test_r3_preserva_achado_no_texto_do_advogado():
    print('\n17. R3 — texto próprio da peça continua auditado')

    # Mesmo assunto, mas fora das aspas: é texto do advogado e tem de ser
    # corrigido. Descartar aqui seria o oposto do pedido.
    fora = achado(
        category='CAT-6',
        description='Terminologia desatualizada no texto da peça.',
        location='Fundamentação',
        location_excerpt='A autora comunicou o acidente do trabalho fora do prazo legal',
    )
    mantidos, descartes = sanear([fora], PECA_COM_CITACAO)
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)


def test_r3_trecho_dentro_e_fora_das_aspas_sobrevive():
    print('\n18. R3 — na dúvida, mantém')

    # "acidente do trabalho" aparece dentro da citação de lei e também no texto
    # do advogado. Não dá para saber a qual o achado se refere; descartar
    # engoliria um apontamento legítimo.
    doc = 'Dispõe a lei que "a empresa deve comunicar o acidente do trabalho". ' \
          'A autora não comunicou o acidente do trabalho.'
    ambiguo = achado(location_excerpt='o acidente do trabalho')
    mantidos, descartes = sanear([ambiguo], doc)
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)


def test_r3_aspas_tipograficas():
    print('\n19. R3 — aspas tipográficas do Word')

    doc = 'Conforme a sentença, \u201co obreiro laborava em condi\u00e7\u00f5es insalubres\u201d, ' \
          'o que a autora contesta.'
    dentro = achado(location_excerpt='o obreiro laborava em condi\u00e7\u00f5es insalubres')
    mantidos, descartes = sanear([dentro], doc)
    check('achado é descartado', len(mantidos) == 0 and len(descartes) == 1)
    check('regra é R3', descartes and descartes[0]['regra'] == 'R3')


def test_r3_aspa_sem_par_nao_engole_o_documento():
    print('\n20. R3 — aspa solta não vira citação até o fim da peça')

    # Uma aspa de abertura sem fechamento é erro de digitação, não citação.
    # Se ela abrisse um span, todo o resto da peça deixaria de ser auditado.
    doc = 'A autora afirma que "houve erro de estabelecimento. ' \
          'O benefício foi vinculado ao CNPJ incorreto pela autarquia.'
    depois = achado(location_excerpt='vinculado ao CNPJ incorreto pela autarquia')
    mantidos, descartes = sanear([depois], doc)
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)


def test_r3_apostrofo_nao_delimita_citacao():
    print('\n21. R3 — apóstrofo não abre citação')

    # Aspas simples marcam valor proposto na R1, não citação. Tratá-las como
    # delimitador faria qualquer apóstrofo silenciar o texto em volta.
    doc = "A empresa d'Água Ltda. informou o CNPJ 19.630.496/0001-05 na inicial."
    a = achado(location_excerpt='informou o CNPJ 19.630.496/0001-05 na inicial')
    mantidos, descartes = sanear([a], doc)
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)


def test_r3_sem_documento_nao_descarta():
    print('\n22. R3 — sem o texto do documento, a regra não roda')

    a = achado(location_excerpt='concedido ao obreiro não guarda nexo')
    mantidos, descartes = sanear([a], '')
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)


def test_r3_achado_sem_trecho_nao_descarta():
    print('\n23. R3 — achado sem trecho literal não tem como ser localizado')

    a = achado(location_excerpt=None,
               description='Falta o pedido de tutela de urgência.')
    mantidos, descartes = sanear([a], PECA_COM_CITACAO)
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)


def test_r3_descarte_traz_motivo_legivel():
    print('\n24. R3 — o descarte diz por que descartou')

    dentro = achado(location_excerpt='concedido ao obreiro não guarda nexo com as atividades')
    _, descartes = sanear([dentro], PECA_COM_CITACAO)
    motivo = descartes[0]['motivo'] if descartes else ''
    check('motivo menciona a citação', 'citação' in motivo, motivo)



# ── R4 — RPI-10: intervalo entre DCB e DIB ──────────────────────────────

def test_dias_entre_beneficios_confere_os_exemplos_do_aceite():
    print('\n25. RPI-10 — os dois exemplos do aceite')

    # São estes os números do briefing. A frase do documento de feedbacks
    # ("não contar o primeiro dia e contar o último") daria 31 no primeiro
    # caso, contradizendo o próprio exemplo — vale o exemplo.
    check('22/12/2017 → 22/01/2018 dá 30',
          dias_entre_beneficios('22/12/2017', '22/01/2018') == 30,
          str(dias_entre_beneficios('22/12/2017', '22/01/2018')))
    check('01/01/2020 → 02/01/2020 dá 0',
          dias_entre_beneficios('01/01/2020', '02/01/2020') == 0,
          str(dias_entre_beneficios('01/01/2020', '02/01/2020')))


def test_dias_entre_beneficios_bordas():
    print('\n26. RPI-10 — bordas do cálculo')

    check('mesmo dia dá 0', dias_entre_beneficios('01/01/2020', '01/01/2020') == 0)
    check('DIB antes da DCB não é calculável',
          dias_entre_beneficios('10/01/2020', '01/01/2020') is None)
    check('data inválida não é calculável',
          dias_entre_beneficios('31/02/2020', '01/03/2020') is None)
    check('texto que não é data não é calculável',
          dias_entre_beneficios('sem data', '01/03/2020') is None)
    # 60 exato não é "inferior a 60": a fronteira da tese tem de ser exata.
    check('01/01/2020 → 02/03/2020 dá 60',
          dias_entre_beneficios('01/01/2020', '02/03/2020') == 60,
          str(dias_entre_beneficios('01/01/2020', '02/03/2020')))


def test_r4_corrige_o_numero_de_dias():
    print('\n27. R4 — número errado é corrigido, não descartado')

    errado = achado(
        category='CAT-2',
        description='Restabelecimento: entre a DCB de 22/12/2017 e a DIB de '
                    '22/01/2018 decorreram 31 dias, intervalo inferior a 60 dias.',
        correction='Ajustar para 31 dias.',
    )
    mantidos, descartes = sanear([errado], '')
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)
    if mantidos:
        check('descrição passa a dizer 30 dias', '30 dias' in mantidos[0]['description'],
              mantidos[0]['description'])
        check('31 dias sai da descrição', '31 dias' not in mantidos[0]['description'])
        check('a correção também é ajustada', '30 dias' in (mantidos[0].get('correction') or ''),
              mantidos[0].get('correction'))
        fix = mantidos[0].get('sanitizer_fix')
        check('a correção fica registrada no achado', isinstance(fix, dict))
        check('registro diz a regra', fix and fix.get('regra') == 'R4')
        check('registro diz de quanto para quanto',
              fix and fix.get('de') == 31 and fix.get('para') == 30,
              str(fix))


def test_r4_nao_mexe_quando_o_numero_ja_esta_certo():
    print('\n28. R4 — número certo passa intacto')

    certo = achado(
        description='Restabelecimento: DCB 22/12/2017 e DIB 22/01/2018, 30 dias '
                    'de intervalo, inferior a 60 dias.',
    )
    original = certo['description']
    mantidos, descartes = sanear([certo], '')
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)
    check('descrição não muda', mantidos and mantidos[0]['description'] == original)
    check('não há registro de correção',
          mantidos and mantidos[0].get('sanitizer_fix') is None)


def test_r4_acima_de_60_vira_conferencia():
    print('\n29. R4 — acima de 60 dias: conferência, nunca erro (RPI-36)')

    # 01/01/2020 → 01/06/2020 são 151 dias: não é restabelecimento, mas desde a
    # RPI-36 o par fica para a equipe conferir em vez de sumir.
    acima = achado(
        description='Restabelecimento: DCB 01/01/2020 e DIB 01/06/2020, '
                    'intervalo inferior a 60 dias.',
    )
    mantidos, descartes = sanear([acima], '')
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)
    contagem = mantidos[0].get('contagem_dias') if mantidos else {}
    check('marcado como conferência', contagem.get('conferencia') is True, str(contagem))
    check('gravidade cai para FORMAL', mantidos and mantidos[0]['severity'] == 'FORMAL')
    check('motivo traz o intervalo real', '151 dias' in contagem.get('motivo', ''),
          contagem.get('motivo'))
    check('motivo explica o acima de 60', 'acima de 60' in contagem.get('motivo', ''))


def test_r4_so_atua_em_achado_da_tese_dos_60_dias():
    print('\n30. R4 — duas datas fora da tese não são recalculadas')

    # Datas de vigência e de protocolo não têm nada a ver com DCB/DIB.
    outro = achado(
        category='CAT-1',
        description='A vigência de 01/01/2020 foi protocolada em 01/06/2020, '
                    'fora do prazo de 30 dias previsto.',
    )
    original = outro['description']
    mantidos, descartes = sanear([outro], '')
    check('achado é mantido', len(mantidos) == 1 and len(descartes) == 0)
    check('descrição não muda', mantidos and mantidos[0]['description'] == original)


def test_r4_precisa_de_exatamente_duas_datas():
    print('\n31. R4 — sem par de datas, não há o que recalcular')

    uma_data = achado(description='Restabelecimento com DCB 22/12/2017, 31 dias depois.')
    original = uma_data['description']
    mantidos, _ = sanear([uma_data], '')
    check('uma data só: intacto', mantidos and mantidos[0]['description'] == original)

    tres = achado(description='Restabelecimento: DCB 22/12/2017, DIB 22/01/2018, '
                              'contestada em 05/05/2018, 31 dias.')
    original3 = tres['description']
    mantidos3, _ = sanear([tres], '')
    check('três datas: intacto (ambíguo)',
          mantidos3 and mantidos3[0]['description'] == original3)


# ── R4 — RPI-36: a conta no achado, 1 dia de tolerância, 58+ para conferência ──

def _par(descricao, documento='', **kw):
    mantidos, descartes = sanear([achado(category='CAT-2', description=descricao, **kw)], documento)
    return (mantidos[0] if mantidos else None), descartes


def test_r4_mostra_a_conta():
    print('\n41. RPI-36 — a conta do par vai no achado')
    a, _ = _par('Restabelecimento: DCB 22/12/2017 e DIB 22/01/2018, 30 dias de intervalo.')
    contagem = (a or {}).get('contagem_dias') or {}
    check('conta no formato DIB − DCB − 1',
          contagem.get('conta') == '22/01/2018 − 22/12/2017 − 1 = 30 dias', contagem.get('conta'))
    check('não é conferência', not contagem.get('conferencia'))
    check('gravidade mantida', a and a['severity'] == 'CRÍTICO')
    check('dias e datas registrados',
          contagem.get('dias') == 30 and contagem.get('dcb') == '22/12/2017'
          and contagem.get('dib') == '22/01/2018', str(contagem))

    um, _ = _par('Restabelecimento: DCB 01/01/2020 e DIB 03/01/2020.')
    check('singular em 1 dia',
          ((um or {}).get('contagem_dias') or {}).get('conta') == '03/01/2020 − 01/01/2020 − 1 = 1 dia')


def test_r4_caso_giassi_peticao_certa():
    print('\n42. RPI-36 — caso GIASSI: a petição segue a regra, o achado sai')
    doc = 'Joelson: DCB em 31/01/2022 e DIB em 10/03/2022, intervalo de 37 dias.'
    a, descartes = _par('Restabelecimento (Joelson): entre a DCB de 31/01/2022 e a DIB de '
                        '10/03/2022 há 38 dias, e não 37 dias como consta na petição.', doc)
    check('achado descartado', a is None and len(descartes) == 1)
    check('regra R4', descartes and descartes[0]['regra'] == 'R4')
    check('motivo traz a conta', descartes and '10/03/2022 − 31/01/2022 − 1 = 37 dias'
          in descartes[0]['motivo'], descartes[0]['motivo'] if descartes else '')

    extenso = 'Joelson: DCB 31/01/2022, DIB 10/03/2022, intervalo de 37 (trinta e sete) dias.'
    a, descartes = _par('Restabelecimento: DCB 31/01/2022 e DIB 10/03/2022 — são 38 dias, '
                        'não 37 dias.', extenso)
    check('número por extenso na petição também conta', a is None and len(descartes) == 1)


def test_r4_um_dia_de_diferenca_e_conferencia():
    print('\n43. RPI-36 — 1 dia de diferença: mostra a conta, não aponta erro')
    doc = 'Joelson: DCB em 31/01/2022 e DIB em 10/03/2022, intervalo de 36 dias.'
    a, descartes = _par('Restabelecimento: entre a DCB de 31/01/2022 e a DIB de 10/03/2022 '
                        'há 37 dias, e não 36 dias como consta.', doc)
    contagem = (a or {}).get('contagem_dias') or {}
    check('mantido', a is not None and not descartes)
    check('vira conferência', contagem.get('conferencia') is True, str(contagem))
    check('gravidade FORMAL', a and a['severity'] == 'FORMAL')
    check('motivo fala em proposital', 'proposital' in contagem.get('motivo', ''))

    # Um número só, e ele é o da petição: não pode ser "corrigido" no texto.
    a, _ = _par('Restabelecimento: a petição informa 36 dias entre a DCB de 31/01/2022 '
                'e a DIB de 10/03/2022.', doc)
    check('número da petição não é reescrito', a and '36 dias' in a['description'],
          a and a['description'])
    check('e também vira conferência',
          ((a or {}).get('contagem_dias') or {}).get('conferencia') is True)

    # Sem a petição para conferir, 1 dia de diferença entre os números citados
    # continua sendo conferência — quem quer que esteja certo, não é erro.
    a, _ = _par('Restabelecimento: DCB 31/01/2022 e DIB 10/03/2022, 36 dias; o correto é 37 dias.')
    check('sem documento também é conferência',
          ((a or {}).get('contagem_dias') or {}).get('conferencia') is True)


def test_r4_dois_dias_de_diferenca_e_erro():
    print('\n44. RPI-36 — 2 dias ou mais de diferença continua erro')
    doc = 'Joelson: DCB em 31/01/2022 e DIB em 10/03/2022, intervalo de 35 dias.'
    a, descartes = _par('Restabelecimento: entre a DCB de 31/01/2022 e a DIB de 10/03/2022 '
                        'há 37 dias, e não 35 dias como consta.', doc)
    contagem = (a or {}).get('contagem_dias') or {}
    check('mantido', a is not None and not descartes)
    check('não é conferência', not contagem.get('conferencia'))
    check('gravidade mantida', a and a['severity'] == 'CRÍTICO')
    check('com a conta', contagem.get('conta') == '10/03/2022 − 31/01/2022 − 1 = 37 dias')


def test_r4_58_a_60_dias_conferencia():
    print('\n45. RPI-36 — 58, 59 e 60 dias: conferência; 60 é restabelecimento')
    for dib, dias in (('30/04/2023', 59), ('01/05/2023', 60), ('29/04/2023', 58)):
        a, descartes = _par(f'Restabelecimento: DCB 01/03/2023 e DIB {dib}, fora do prazo.')
        contagem = (a or {}).get('contagem_dias') or {}
        check(f'{dias} dias: mantido como conferência',
              a is not None and not descartes and contagem.get('conferencia') is True
              and contagem.get('dias') == dias, str(contagem))
        check(f'{dias} dias: não diz que passou do limite',
              'acima de 60' not in contagem.get('motivo', ''))

    a, _ = _par('Restabelecimento: DCB 01/03/2023 e DIB 25/04/2023, 54 dias.')
    check('57 dias ou menos não é conferência',
          not ((a or {}).get('contagem_dias') or {}).get('conferencia'))


def test_r4_so_o_par_dcb_dib():
    print('\n46. RPI-36 (25/11) — a conta só vale para DCB do 1º → DIB do 2º')
    # O caso da Daniella: duas DCBs do mesmo benefício, em tópicos diferentes.
    duas_dcbs = ('DCB divergente entre tópicos: no tópico 2 a DCB do NB 6123456789 é '
                 '31/12/2022 e no tópico 5 consta 15/01/2025.')
    a, descartes = _par(duas_dcbs)
    check('duas DCBs: não vira conferência', a is not None and not descartes
          and not a.get('contagem_dias'), str((a or {}).get('contagem_dias')))
    check('duas DCBs: gravidade mantida', a and a['severity'] == 'CRÍTICO')
    check('duas DCBs: texto intacto', a and a['description'] == duas_dcbs)

    a, _ = _par('DCB divergente: DCB 31/12/2022 no tópico 2 e DCB 15/01/2025 no tópico 5.')
    check('DCB e DCB rotuladas: intacto', a and not a.get('contagem_dias') and a['severity'] == 'CRÍTICO')

    a, _ = _par('DIB divergente: a petição traz DIB 01/02/2020 e o INFBEN, DIB 01/02/2021.')
    check('duas DIBs: intacto', a and not a.get('contagem_dias') and a['severity'] == 'CRÍTICO')

    a, _ = _par('DIB 01/02/2020 anterior à DCB 01/08/2020 do mesmo benefício: datas trocadas.')
    check('DIB antes da DCB: intacto', a and not a.get('contagem_dias') and a['severity'] == 'CRÍTICO')

    a, _ = _par('Restabelecimento: datas 31/01/2022 (DCB) e 10/03/2022 (DIB), 37 dias.')
    check('rótulo depois da data também vale',
          ((a or {}).get('contagem_dias') or {}).get('dias') == 37, str((a or {}).get('contagem_dias')))

    a, _ = _par('Restabelecimento entre os benefícios de 31/01/2022 e 10/03/2022: 37 dias.')
    check('sem rótulo, mas com o assunto do intervalo: conta',
          ((a or {}).get('contagem_dias') or {}).get('dias') == 37)


def test_r4_58_ou_mais_com_numero_errado_continua_erro():
    print('\n47. RPI-36 (25/11) — 58+ com número errado na petição: erro e aviso')
    doc = 'Maria: DCB em 01/03/2023 e DIB em 02/05/2023, intervalo de 40 dias.'
    a, descartes = _par('Restabelecimento: entre a DCB de 01/03/2023 e a DIB de 02/05/2023 '
                        'há 61 dias, e não 40 dias como consta na petição.', doc)
    contagem = (a or {}).get('contagem_dias') or {}
    check('mantido', a is not None and not descartes)
    check('não é conferência', not contagem.get('conferencia'), str(contagem))
    check('gravidade mantida', a and a['severity'] == 'CRÍTICO')
    check('leva o aviso dos 58+', 'equipe confere' in (contagem.get('aviso') or '')
          and 'acima de 60' in (contagem.get('aviso') or ''), contagem.get('aviso'))

    a, _ = _par('Restabelecimento: a petição informa 40 dias entre a DCB de 01/03/2023 e a '
                'DIB de 29/04/2023.', 'DCB 01/03/2023, DIB 29/04/2023, intervalo de 40 dias.')
    contagem = (a or {}).get('contagem_dias') or {}
    check('58 dias e um número só, o da petição, errado: erro', not contagem.get('conferencia')
          and a and a['severity'] == 'CRÍTICO' and contagem.get('aviso'), str(contagem))

    doc_certo = 'DCB 01/03/2023, DIB 29/04/2023, intervalo de 58 dias.'
    a, descartes = _par('Restabelecimento: DCB 01/03/2023 e DIB 29/04/2023, 58 dias, mas o '
                        'correto seria 59 dias.', doc_certo)
    contagem = (a or {}).get('contagem_dias') or {}
    check('58 dias com a petição certa: conferência', a is not None and not descartes
          and contagem.get('conferencia') is True and a['severity'] == 'FORMAL', str(contagem))

    a, _ = _par('Restabelecimento: DCB 01/03/2023 e DIB 29/04/2023, 59 dias.',
                'DCB 01/03/2023, DIB 29/04/2023, intervalo de 59 dias.')
    check('58 dias e 1 dia de diferença: conferência',
          ((a or {}).get('contagem_dias') or {}).get('conferencia') is True)


def test_r4_conta_escrita_como_o_manual():
    print('\n48. RPI-36 (27/11) — a conta no formato do manual, sem as palavras DCB e DIB')
    for dib, dias in (('30/04/2023', 59), ('29/04/2023', 58)):
        a, descartes = _par(f'NB 6123456789 e NB 6234567890: {dib} − 01/03/2023 − 1 = {dias} dias; '
                            f'a partir de 58 dias a equipe confere.')
        contagem = (a or {}).get('contagem_dias') or {}
        check(f'{dias} dias: conferência com a conta', a is not None and not descartes
              and contagem.get('conferencia') is True and contagem.get('dias') == dias, str(contagem))

    doc = 'Maria: benefícios de 01/03/2023 e 02/05/2023, intervalo de 40 dias.'
    a, descartes = _par('A petição informa 40 dias, mas 02/05/2023 − 01/03/2023 − 1 = 61 dias.', doc)
    contagem = (a or {}).get('contagem_dias') or {}
    check('par com o número errado: erro com a conta', a is not None and not descartes
          and contagem.get('dias') == 61 and not contagem.get('conferencia')
          and a['severity'] == 'CRÍTICO', str(contagem))

    a, _ = _par('Hífen comum: 30/04/2023 - 01/03/2023 - 1 = 59 dias.')
    check('hífen comum também vale', ((a or {}).get('contagem_dias') or {}).get('dias') == 59)

    a, _ = _par('Dois pares: 30/04/2023 − 01/03/2023 − 1 = 59 dias e 10/03/2022 − 31/01/2022 − 1 = 37 dias.')
    check('duas contas de pares diferentes: intacto', a and not a.get('contagem_dias'))


def test_r4_limite_citado_nao_e_o_numero_do_achado():
    print('\n49. RPI-36 (27/11) — "a partir de 58 dias" não vira "60 dias"')
    texto = ('Restabelecimento: entre a DCB de 01/03/2023 e a DIB de 01/05/2023 há 60 dias; '
             'a partir de 58 dias a equipe confere o par.')
    a, _ = _par(texto)
    check('texto intacto', a and a['description'] == texto, a and a['description'])
    check('sem correção de número', a and not a.get('sanitizer_fix'), str((a or {}).get('sanitizer_fix')))

    a, _ = _par('Restabelecimento: DCB 31/01/2022 e DIB 10/03/2022 — são 40 dias, dentro do prazo de até 60 dias.')
    check('número errado do modelo é corrigido', a and '37 dias' in a['description'], a and a['description'])
    check('o limite fica como estava', a and 'até 60 dias' in a['description'], a and a['description'])


# ── R7 — FB-02: petição x anexo/planilha divergindo só na formatação ─────

def _regras(achados, documento=PETICAO):
    mantidos, descartes = sanear(achados, documento)
    return len(mantidos), [d['regra'] for d in descartes]


def test_r7_razao_social_so_pontuacao_contra_anexo():
    print('\n32. R7 — razão social que difere do anexo só na pontuação')
    a = achado(description='A razão social "SENDAS DISTRIBUIDORA S.A" diverge da CAT_joao.pdf, '
                           'que traz "SENDAS DISTRIBUIDORA S.A."',
               correction='Conferir a grafia com o documento auxiliar.')
    mantidos, regras = _regras([a])
    check('descartado pela R7', mantidos == 0 and regras == ['R7'], f'{mantidos} {regras}')

    b = achado(description='Razão social na petição: "SENDAS DISTRIBUIDORA S/A"; na planilha: '
                           '"SENDAS DISTRIBUIDORA S.A."')
    mantidos, regras = _regras([b])
    check('S/A contra S.A. da planilha também sai', mantidos == 0 and regras == ['R7'], f'{mantidos} {regras}')


def test_r7_nit_formatado_contra_digitos():
    print('\n33. R7 — NIT igual, escrito com e sem pontuação')
    a = achado(description='O NIT "123.45678.90-1" não corresponde ao da planilha, "12345678901".')
    mantidos, regras = _regras([a])
    check('NIT com os mesmos dígitos sai', mantidos == 0 and regras == ['R7'], f'{mantidos} {regras}')


def test_r7_preserva_divergencia_dentro_da_peticao():
    print('\n34. R7 — dentro da própria petição o rigor do manual continua')
    # Revisão 62: tabela de anexos da petição com "S.A" e qualificação com "S.A.".
    a = achado(description='A razão social aparece como "SENDAS DISTRIBUIDORA S.A" na tabela de '
                           'documentos anexos e "SENDAS DISTRIBUIDORA S.A." na qualificação.')
    mantidos, regras = _regras([a])
    check('achado interno mantido', mantidos == 1 and regras == [], f'{mantidos} {regras}')


def test_r7_preserva_divergencia_real():
    print('\n35. R7 — divergência de verdade contra o anexo continua')
    casos = {
        'forma societária diferente': 'A petição traz "SENDAS DISTRIBUIDORA S.A." e a CAT_x.pdf "SENDAS DISTRIBUIDORA LTDA".',
        'NIT com outro dígito': 'O NIT "123.45678.90-1" diverge da planilha, que traz "12345678902".',
        'valor com vírgula em outro lugar': 'O valor "1.000,00" diverge da planilha, que traz "10.000,0".',
        'data com dígitos trocados': 'A data "1/12/2020" diverge da CAT_x.pdf, que traz "11/2/2020".',
        'um valor só entre aspas': 'A razão social diverge da planilha: "SENDAS DISTRIBUIDORA S.A".',
    }
    for nome, descricao in casos.items():
        mantidos, regras = _regras([achado(description=descricao)])
        check(nome, mantidos == 1 and 'R7' not in regras, f'{mantidos} {regras}')


def main() -> int:
    print('=' * 62)
    print('SANEADOR DE ACHADOS — Revisor FAP')
    print('=' * 62)

    test_r1_descarta_sugestao_ja_presente_no_documento()
    test_r1_descarta_razao_social_identica()
    test_r1_preserva_correcao_real()
    test_r1_preserva_correcao_so_de_caixa()
    test_r1_ignora_achado_sem_correcao()
    test_r1_sem_documento_nao_descarta()
    test_r2_deduplica_achado_repetido()
    test_r2_mantem_a_primeira_ocorrencia()
    test_r2_achados_diferentes_sobrevivem()
    test_fingerprint_ignora_o_trecho_citado()
    test_fingerprint_acompanha_o_do_servico()
    test_r6_descarta_achado_que_diz_nao_haver_divergencia()
    test_r6_preserva_divergencia_real_de_razao_social()
    test_r6_nao_toca_achado_de_outro_assunto()
    test_r3_descarta_achado_dentro_da_transcricao()
    test_r3_descarta_achado_dentro_da_citacao_de_lei()
    test_r3_preserva_achado_no_texto_do_advogado()
    test_r3_trecho_dentro_e_fora_das_aspas_sobrevive()
    test_r3_aspas_tipograficas()
    test_r3_aspa_sem_par_nao_engole_o_documento()
    test_r3_apostrofo_nao_delimita_citacao()
    test_r3_sem_documento_nao_descarta()
    test_r3_achado_sem_trecho_nao_descarta()
    test_r3_descarte_traz_motivo_legivel()
    test_dias_entre_beneficios_confere_os_exemplos_do_aceite()
    test_dias_entre_beneficios_bordas()
    test_r4_corrige_o_numero_de_dias()
    test_r4_nao_mexe_quando_o_numero_ja_esta_certo()
    test_r4_acima_de_60_vira_conferencia()
    test_r4_so_atua_em_achado_da_tese_dos_60_dias()
    test_r4_precisa_de_exatamente_duas_datas()
    test_r4_mostra_a_conta()
    test_r4_caso_giassi_peticao_certa()
    test_r4_um_dia_de_diferenca_e_conferencia()
    test_r4_dois_dias_de_diferenca_e_erro()
    test_r4_58_a_60_dias_conferencia()
    test_r4_so_o_par_dcb_dib()
    test_r4_58_ou_mais_com_numero_errado_continua_erro()
    test_r4_conta_escrita_como_o_manual()
    test_r4_limite_citado_nao_e_o_numero_do_achado()

    test_r7_razao_social_so_pontuacao_contra_anexo()
    test_r7_nit_formatado_contra_digitos()
    test_r7_preserva_divergencia_dentro_da_peticao()
    test_r7_preserva_divergencia_real()

    print('\n' + '=' * 62)
    if _falhas:
        print(f'❌ {len(_falhas)} verificação(ões) falharam:')
        for nome in _falhas:
            print(f'   - {nome}')
        return 1
    print('✅ Tudo verde')
    return 0


if __name__ == '__main__':
    sys.exit(main())
