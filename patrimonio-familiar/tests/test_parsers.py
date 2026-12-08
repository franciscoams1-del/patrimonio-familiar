"""Testes dos leitores de fontes externas com respostas simuladas (sem internet)."""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import integracoes, mercado, receita  # noqa: E402
from core.importadores import ler_pdf  # noqa: E402


class Resp:
    def __init__(self, json=None, text="", content=b""):
        self._json, self.text, self.content = json, text, content

    def json(self):
        return self._json

    def raise_for_status(self):
        pass


def test_brasilapi(monkeypatch):
    amostra = {"cnpj": "11222333000181", "razao_social": "EMPRESA X LTDA", "nome_fantasia": "X",
               "descricao_situacao_cadastral": "ATIVA", "data_inicio_atividade": "2010-05-03",
               "cnae_fiscal": 6201501, "cnae_fiscal_descricao": "Desenvolvimento de software",
               "cnaes_secundarios": [{"codigo": 6202300, "descricao": "Customização"}],
               "natureza_juridica": "Sociedade Empresária Limitada", "porte": "DEMAIS", "capital_social": 100000.0,
               "descricao_tipo_de_logradouro": "RUA", "logradouro": "DAS FLORES", "numero": "10", "bairro": "CENTRO",
               "municipio": "SAO PAULO", "uf": "SP", "cep": "01001000", "ddd_telefone_1": "1133334444",
               "opcao_pelo_simples": False, "opcao_pelo_mei": False,
               "qsa": [{"nome_socio": "FULANO DE TAL", "cnpj_cpf_do_socio": "***123456**",
                        "qualificacao_socio": "Sócio-Administrador", "data_entrada_sociedade": "2010-05-03"}]}
    monkeypatch.setattr(receita.requests, "get", lambda *a, **k: Resp(json=amostra))
    d, erros = receita.consultar_cnpj("11.222.333/0001-81")
    assert d["razao_social"] == "EMPRESA X LTDA" and d["logradouro"] == "RUA DAS FLORES"
    assert d["qsa"][0]["documento"] == "***123456**" and d["opcao_simples"] == "Não"
    reg = receita.para_registro("11222333000181", d)
    assert reg["cnpj"] == "11222333000181" and "FULANO" in reg["qsa_json"]


def test_fred(monkeypatch):
    csv = "observation_date,DGS5\n2026-12-03,4.05\n2026-12-04,.\n2026-12-05,4.10\n"
    monkeypatch.setattr(mercado.requests, "get", lambda *a, **k: Resp(text=csv))
    v, d = mercado._fred("DGS5")
    assert v == pytest.approx(0.041) and d == "2026-12-05"


def test_damodaran_betas(monkeypatch):
    linhas = [["Date updated:", None, None, None, None, None, None, None]] * 6 + [
        ["Industry Name", "Number of firms", "Beta ", "D/E Ratio", "Effective Tax rate", "Unlevered beta",
         "Cash/Firm value", "Unlevered beta corrected for cash"],
        ["Packaging & Container", 120, 0.95, 0.45, 0.2, 0.72, 0.05, 0.76],
        ["Software (System & Application)", 300, 1.2, 0.05, 0.1, 1.15, 0.08, 1.25],
        ["Total Market", 9000, 1.0, 0.4, 0.2, 0.8, 0.1, 0.9],
    ]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(linhas).to_excel(w, sheet_name="Industry Averages", header=False, index=False)
    mercado.betas_damodaran.clear()
    monkeypatch.setattr(mercado, "_baixar_excel", lambda arq: buf.getvalue())
    df = mercado.betas_damodaran("Global")
    assert list(df["Setor (Damodaran)"]) == ["Packaging & Container", "Software (System & Application)"]
    assert df.loc[0, "Beta desalavancado"] == pytest.approx(0.72)
    assert df.loc[0, "Beta desalavancado ajustado p/ caixa"] == pytest.approx(0.76)
    assert df.loc[0, "D/E"] == pytest.approx(0.45)


def test_processos_generico(monkeypatch):
    monkeypatch.setattr(integracoes, "config_api", lambda n: {"url": "https://x/{doc}", "token": "t", "fonte": "Teste"})
    resposta = {"data": {"lawsuits": [
        {"code": "0001234-56.2024.8.26.0100", "court": "TJSP", "amount": 50000, "status": "Ativo",
         "parties": [{"main_document": "11222333000181", "side": "Passive"}],
         "last_step": {"content": "Concluso para despacho", "step_date": "2026-11-20"}},
    ]}}
    monkeypatch.setattr(integracoes, "_chamar", lambda cfg, doc: resposta)
    ps = integracoes.consultar_processos("11222333000181")
    assert ps[0]["numero"] == "0001234-56.2024.8.26.0100" and ps[0]["polo"] == "PASSIVO"
    assert ps[0]["valor_causa"] == 50000 and ps[0]["tribunal"] == "TJSP"
    assert "Concluso" in ps[0]["ultima_movimentacao"]


def test_pdf_corretora(tmp_path):
    pytest.importorskip("reportlab")
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table
    arq = tmp_path / "rel.pdf"
    SimpleDocTemplate(str(arq), pagesize=A4).build([Table([
        ["Produto", "Quantidade", "Preço", "Saldo Bruto", "Vencimento"],
        ["CDB BANCO X", "1", "1.050,00", "1.050,00", "10/03/2028"],
        ["LCI BANCO Y", "1", "2.000,00", "2.000,00", "01/02/2027"],
    ])])
    df, brutas = ler_pdf(arq.read_bytes())
    assert len(df) == 2 and df["valor_bruto"].sum() == pytest.approx(3050)
    assert df.loc[0, "classe"] == "Renda fixa"
