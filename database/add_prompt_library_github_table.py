"""
Sincronização das skills do escritório com o GitHub (Biblioteca de IA):
- cria prompt_library_github e prompt_library_github_controle;
- adiciona github_commit_sha e nota em prompt_library_versions;
- amplia descricao (items e versions) para VARCHAR(1024) — só MySQL.

Idempotente: só faz o que ainda não foi feito.

Uso:
    uv run python database/add_prompt_library_github_table.py
"""

import sys
from pathlib import Path

root_dir = Path(__file__).parent.parent
sys.path.insert(0, str(root_dir))

from app.models import (db, PromptLibraryGithub, PromptLibraryGithubControle)
from main import app

NOVAS_COLUNAS = [
    ('prompt_library_versions', 'github_commit_sha', 'VARCHAR(40)'),
    ('prompt_library_versions', 'nota', 'VARCHAR(200)'),
]


def _colunas(connection, tabela: str, is_mysql: bool) -> set[str]:
    if is_mysql:
        return {r[0] for r in connection.execute(db.text(f"SHOW COLUMNS FROM {tabela}")).fetchall()}
    return {r[1] for r in connection.execute(db.text(f"PRAGMA table_info({tabela})")).fetchall()}


def migrar():
    with app.app_context():
        is_mysql = 'mysql' in app.config.get('SQLALCHEMY_DATABASE_URI', '')
        try:
            existentes = set(db.inspect(db.engine).get_table_names())
            for modelo in (PromptLibraryGithub, PromptLibraryGithubControle):
                nome = modelo.__tablename__
                if nome in existentes:
                    print(f'- tabela já existe: {nome}')
                else:
                    print(f'+ criando tabela: {nome}')
                    modelo.__table__.create(db.engine)

            with db.engine.begin() as conn:
                for tabela, coluna, tipo in NOVAS_COLUNAS:
                    if coluna in _colunas(conn, tabela, is_mysql):
                        print(f'- coluna já existe: {tabela}.{coluna}')
                    else:
                        print(f'+ adicionando coluna: {tabela}.{coluna}')
                        conn.execute(db.text(f'ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo} NULL'))

                for tabela in ('prompt_library_items', 'prompt_library_versions'):
                    if not is_mysql:
                        print(f'- {tabela}.descricao: SQLite não limita VARCHAR, nada a fazer')
                        continue
                    tamanho = conn.execute(db.text(
                        "SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :t AND COLUMN_NAME = 'descricao'"
                    ), {'t': tabela}).scalar()
                    if tamanho is not None and tamanho >= 1024:
                        print(f'- {tabela}.descricao já tem {tamanho} caracteres')
                    else:
                        print(f'+ ampliando {tabela}.descricao ({tamanho} -> 1024)')
                        conn.execute(db.text(f'ALTER TABLE {tabela} MODIFY descricao VARCHAR(1024) NULL'))
            print('Migração concluída com sucesso.')
        except Exception as exc:
            print(f'Erro durante a migração: {exc}')
            raise


if __name__ == '__main__':
    migrar()
