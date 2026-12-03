#!/usr/bin/env python3
"""
Sincronização das skills do escritório com o GitHub — script para rodar via cron.

Uma rodada = ``skills_github_service.rodada_completa``: trava + ``trazer()``
(GitHub → Biblioteca) + ``enviar_pendentes()`` (reenvia o que ficou pendente;
só com ``SKILLS_GIT_ENVIAR=true``, ou seja, só produção). Toda a regra mora em
``app/services/skills_github_service.py``.

Variáveis de ambiente (.env): SKILLS_GIT_REMOTE, SKILLS_GIT_BRANCH,
SKILLS_GIT_PATH, SKILLS_GIT_LAW_FIRM_ID, SKILLS_GIT_ENVIAR, SKILLS_GIT_DIR.

A trava (``flock``) é da instalação: fica em ``SKILLS_GIT_DIR`` (padrão
``instance/skills_github/.skills_github.lock``) e é a mesma do "Sincronizar
agora" da tela. Não use ``flock`` de fora em ``/tmp``: produção e homologação
dividem o servidor, e uma trava comum faria uma pular a rodada da outra.

Execução manual:
  uv run python scripts/sincronizar_skills_github.py
  uv run python scripts/sincronizar_skills_github.py --so-trazer

Códigos de saída: 0 ok (ou outra sincronização em andamento), 1 configuração
ausente, 3 rodada com erros.

Cron sugerido (a cada 5 minutos), com ``cd`` na pasta da instalação (produção:
``/sites/intellexia``; homologação, ``/sites/intellexia_hml`` com ``--so-trazer``):
  */5 * * * * cd /sites/intellexia && uv run python scripts/sincronizar_skills_github.py \
      >> /var/log/intellexia/sincronizar_skills_github.log 2>&1
"""

from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))


def main() -> int:
    parser = argparse.ArgumentParser(description='Sincroniza as skills da Biblioteca de IA com o GitHub.')
    parser.add_argument('--so-trazer', action='store_true',
                        help='só GitHub → Biblioteca; não reenvia os pendentes')
    parser.add_argument('--timeout', type=int, default=60, help='tempo-limite de cada chamada ao git (s)')
    args = parser.parse_args()

    from main import app
    from app.services import skills_github_service as sg

    stamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    with app.app_context():
        cfg = sg.configuracao()
        if cfg is None:
            print(f'[{stamp}] ERRO: sincronização desligada — defina SKILLS_GIT_REMOTE e '
                  'SKILLS_GIT_LAW_FIRM_ID no .env.')
            return 1
        try:
            resumo = sg.rodada_completa(cfg, esperar=False, timeout=args.timeout, so_trazer=args.so_trazer)
        except sg.TravaOcupada:
            print(f'[{stamp}] AVISO: outra sincronização está em andamento; nada a fazer.')
            return 0
        except Exception as exc:  # git fora do ar, autenticação, rede, banco
            print(f'[{stamp}] ERRO: {exc}')
            traceback.print_exc()
            return 3

    print(f'[{stamp}] head={resumo.get("head", "")[:10]} novas={resumo["novas"]} '
          f'atualizadas={resumo["atualizadas"]} arquivadas={resumo["arquivadas"]} '
          f'enviadas={resumo.get("enviadas", 0)} falhas={resumo.get("falhas", 0)} '
          f'enviar={"sim" if cfg.enviar else "não"}')
    for erro in resumo['erros']:
        print(f'  erro: {erro}')
    return 3 if resumo['erros'] or resumo.get('falhas') else 0


if __name__ == '__main__':
    sys.exit(main())
