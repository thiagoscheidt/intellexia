#!/usr/bin/env python3
"""
Skills do escritório sincronizadas com o GitHub: formato, git, sincronização.

    uv run python tests/test_skills_github.py
"""

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import skills_github_formato as fmt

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


def main():
    test_formato()
    if _falhas:
        print(f'\n{len(_falhas)} falha(s): ' + '; '.join(_falhas))
        sys.exit(1)
    print('\nTudo certo.')


if __name__ == '__main__':
    main()
