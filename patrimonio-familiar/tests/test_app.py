"""Teste de fumaça: abre todas as telas com os 3 perfis usando dados fictícios.
Rodar com:  python -m pytest tests/test_app.py -q
"""
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
BANCO = Path(tempfile.gettempdir()) / "patrimonio_teste_app.db"
for suf in ("", "-wal", "-shm"):
    p = Path(str(BANCO) + suf)
    if p.exists():
        p.unlink()
# Para testar com PostgreSQL: TEST_DATABASE_URL=postgresql://... python -m pytest tests/test_app.py
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{BANCO}")
sys.path.insert(0, str(RAIZ))
os.chdir(RAIZ)
if os.environ.get("TEST_DATABASE_URL"):
    from sqlalchemy import create_engine
    from core.db import metadata
    metadata.drop_all(create_engine(os.environ["TEST_DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://")))

import pytest  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.dados_exemplo import carregar  # noqa: E402

carregar()

PAGINAS_TODAS = ["painel", "ativos", "aplicacoes", "imoveis", "analise_empresas", "endividamento",
                 "credito_processos", "relatorio_mensal", "minha_conta"]
PAGINAS_EDITOR = ["pessoas", "empresas"]


def abrir(usuario: str, senha: str) -> AppTest:
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=90)
    at.secrets["ADMIN_USER"] = "admin"
    at.secrets["ADMIN_PASSWORD"] = "AdminTeste123"
    at.run()
    assert not at.exception, at.exception
    at.text_input[0].input(usuario)
    at.text_input[1].input(senha)
    at.button[0].click()
    at.run()
    assert not at.exception, at.exception
    assert "usuario" in at.session_state, "login falhou"
    return at


def _erros(at: AppTest) -> list[str]:
    msgs = [e.value for e in at.exception]
    return msgs


@pytest.mark.parametrize("perfil,senha,paginas", [
    ("admin", "AdminTeste123", PAGINAS_TODAS + PAGINAS_EDITOR + ["admin"]),
    ("gestor1", "SenhaTeste123", PAGINAS_TODAS + PAGINAS_EDITOR),
    ("cliente1", "SenhaTeste123", PAGINAS_TODAS),
])
def test_paginas_abrem(perfil, senha, paginas):
    at = abrir(perfil, senha)
    for pg in paginas:
        at.switch_page(f"views/{pg}.py")
        at.run()
        assert not _erros(at), f"{perfil} / {pg}: {_erros(at)}"


def test_cliente_nao_ve_cadastro_nem_admin():
    at = abrir("cliente1", "SenhaTeste123")
    for pg in ("admin", "pessoas", "empresas"):
        try:
            at.switch_page(f"views/{pg}.py")
            at.run()
        except Exception:  # página fora da navegação do perfil
            continue
        assert ("Administração" not in [t.value for t in at.title]) and ("Pessoas físicas (CPF)" not in [t.value for t in at.title]), \
            f"cliente acessou {pg}"


def test_senha_errada_bloqueia_mensagem():
    at = AppTest.from_file(str(RAIZ / "app.py"), default_timeout=60)
    at.secrets["ADMIN_PASSWORD"] = "AdminTeste123"
    at.run()
    at.text_input[0].input("admin")
    at.text_input[1].input("errada")
    at.button[0].click()
    at.run()
    assert "usuario" not in at.session_state
    assert any("inválidos" in e.value for e in at.error)
