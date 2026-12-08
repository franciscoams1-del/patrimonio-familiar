"""Testes dos cálculos (rodar com:  python -m pytest tests)."""
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.depreciacao import depreciacao_imovel  # noqa: E402
from core.importadores import ler_planilha, modelo_xlsx, inferir_classe  # noqa: E402
from core.utils import cnpj_valido, cpf_valido, meses_entre, idade, fmt_cpf, cpf_mascarado_confere  # noqa: E402
from core.valuation import (ParametrosWACC, calc_bp, calc_dre, calc_proj, calcular_wacc, custo_divida_ponderado,  # noqa: E402
                            custo_divida_contratos, dcf, beta_realavancado, projecao_automatica)


def test_documentos():
    assert cpf_valido("529.982.247-25")
    assert not cpf_valido("529.982.247-24")
    assert not cpf_valido("111.111.111-11")
    assert cnpj_valido("11.222.333/0001-81")
    assert not cnpj_valido("11.222.333/0001-80")
    assert fmt_cpf("52998224725") == "529.982.247-25"
    assert cpf_mascarado_confere("52998224725", "***982247**")


def test_datas():
    assert meses_entre(date(2020, 1, 15), date(2021, 1, 15)) == 12
    assert meses_entre(date(2020, 1, 31), date(2020, 2, 29)) == 1
    assert idade(date(1980, 12, 31), date(2026, 12, 8)) == 45


def test_dre_e_balanco():
    d = calc_dre({"receita_bruta": 1000, "deducoes": -100, "custos": 500, "despesas_vendas": 50,
                  "despesas_administrativas": 100, "outras_receitas_despesas": 10, "depreciacao_amortizacao": 30,
                  "receitas_financeiras": 5, "despesas_financeiras": 40, "ir_csll": 50})
    assert d["receita_liquida"] == 900
    assert d["ebit"] == 900 - 500 - 50 - 100 + 10 == 260
    assert d["ebitda"] == 290
    assert d["lucro_liquido"] == 260 + 5 - 40 - 50
    anual = calc_dre({"receita_bruta": 600}, 12 / 6)
    assert anual["receita_bruta"] == 1200
    b = calc_bp({"caixa": 10, "contas_receber": 50, "imobilizado": 100, "fornecedores": 20, "emprestimos_cp": 30,
                 "emprestimos_lp": 40, "patrimonio_liquido": 70})
    assert b["ativo_total"] == 160 and b["passivo_total_pl"] == 160 and b["diferenca"] == 0
    assert b["divida_bruta"] == 70 and b["divida_liquida"] == 60 and b["ncg"] == 30


def test_kd_ponderado_no_tempo():
    tab, kd = custo_divida_ponderado([
        {"periodo": "2023", "meses": 12, "despesa_financeira": 120, "divida_final": 1000},
        {"periodo": "2024", "meses": 12, "despesa_financeira": 165, "divida_final": 1200},
        {"periodo": "2025 (6m)", "meses": 6, "despesa_financeira": 70, "divida_final": 1000},
    ])
    # dívida-ano: 1000 + 1100 + 1100*0.5 = 2650 ; despesas = 355
    assert kd == pytest.approx(355 / 2650)
    assert tab.iloc[2]["Desp. fin. / endividamento (% a.a.)"] == pytest.approx(70 / 550 * 100)


def test_kd_contratos():
    df = pd.DataFrame([{"saldo_devedor": 100, "indexador": "Pré", "taxa_aa": 12},
                       {"saldo_devedor": 100, "indexador": "% CDI", "taxa_aa": 120},
                       {"saldo_devedor": 200, "indexador": "CDI", "taxa_aa": 2}])
    r = custo_divida_contratos(df, {"CDI": 0.10, "% CDI": 0.10})
    esperado = (100 * 0.12 + 100 * 0.12 + 200 * (1.10 * 1.02 - 1)) / 400
    assert r == pytest.approx(esperado)


def test_wacc_damodaran():
    p = ParametrosWACC(treasury_5y=0.04, ajuste_default_eua=0.0, beta_desalavancado=0.8, de_alvo=0.5, aliquota=0.34,
                       erp_maduro=0.042, spread_pais=0.02, lambda_pais=1.0, inflacao_brasil=0.04, inflacao_eua=0.025,
                       kd_pre_ir=0.14)
    w = calcular_wacc(p)
    bl = 0.8 * (1 + 0.66 * 0.5)
    assert w.beta_alavancado == pytest.approx(bl)
    ke_usd = 0.04 + bl * 0.042 + 0.02
    assert w.ke_usd == pytest.approx(ke_usd)
    ke_brl = (1 + ke_usd) * 1.04 / 1.025 - 1
    assert w.ke_brl == pytest.approx(ke_brl)
    assert w.wacc == pytest.approx(ke_brl * (2 / 3) + 0.14 * 0.66 * (1 / 3))
    assert beta_realavancado(1.0, 0, 0.34) == 1.0


def test_dcf_gordon_sem_restante():
    proj = [{"fcff": 100, "ebit": 150}, {"fcff": 100, "ebit": 150}, {"fcff": 100, "ebit": 150}]
    r = dcf(0, proj, 0.10, 0.0, meses_base=12, aliquota=0.34, mid_year=False, incluir_restante=False,
            metodo_perpetuidade="gordon")
    # perpetuidade sem crescimento de 100 a 10% => EV = 1000
    assert r.valor_firma == pytest.approx(1000)
    r2 = dcf(0, proj, 0.10, 0.0, meses_base=12, aliquota=0.34, mid_year=False, incluir_restante=False,
             metodo_perpetuidade="gordon", divida_bruta=300, caixa=50)
    assert r2.valor_equity == pytest.approx(750)


def test_dcf_damodaran_roic_igual_wacc():
    proj = [{"fcff": 80, "ebit": 150}] * 3
    r = dcf(0, proj, 0.12, 0.04, meses_base=12, aliquota=0.34, mid_year=False, incluir_restante=False)
    nopat_n1 = 150 * 1.04 * 0.66
    vt = nopat_n1 * (1 - 0.04 / 0.12) / (0.12 - 0.04)
    assert r.valor_terminal == pytest.approx(vt)
    assert r.valor_terminal == pytest.approx(nopat_n1 / 0.12)  # ROIC = WACC => VT = NOPAT/WACC


def test_dcf_periodo_restante():
    proj = [{"fcff": 100, "ebit": 150}] * 3
    r = dcf(120, proj, 0.10, 0.0, meses_base=9, aliquota=0.34, mid_year=False, incluir_restante=True,
            metodo_perpetuidade="gordon")
    f = r.fluxos
    assert f.iloc[0]["FCFF"] == pytest.approx(30)          # 120 × 3/12
    assert f.iloc[0]["Tempo (anos)"] == pytest.approx(0.25)
    assert f.iloc[1]["Tempo (anos)"] == pytest.approx(1.25)


def test_dcf_erro_g_maior_que_wacc():
    with pytest.raises(ValueError):
        dcf(0, [{"fcff": 1, "ebit": 1}], 0.05, 0.06, meses_base=12, aliquota=0.34)


def test_projecao_automatica():
    p = projecao_automatica({"receita_liquida": 1000}, [0.1, 0.1, 0.1], 0.2, 0.03, 0.04, 0.1, 0.6, 100)
    c = calc_proj(p[0], 0.34)
    assert c["receita_liquida"] == pytest.approx(1100)
    assert c["ebitda"] == pytest.approx(220)
    assert p[0]["variacao_capital_giro"] == pytest.approx(10)


def test_depreciacao_cpc27():
    r = depreciacao_imovel(1_000_000, 400_000, 25, 0, date(2020, 1, 1), date(2025, 1, 1),
                           "Imobilizado – custo (CPC 27)", 1_500_000)
    assert r["depreciacao_mensal"] == pytest.approx(600_000 / 300)
    assert r["meses_depreciados"] == 60
    assert r["depreciacao_acumulada"] == pytest.approx(120_000)
    assert r["valor_contabil"] == pytest.approx(880_000)
    assert r["mais_valia"] == pytest.approx(620_000)
    vj = depreciacao_imovel(1_000_000, 400_000, 25, 0, date(2020, 1, 1), date(2025, 1, 1),
                            "Propriedade para investimento – valor justo (CPC 28)", 1_500_000)
    assert vj["depreciacao_acumulada"] == 0 and vj["valor_contabil"] == 1_500_000
    imp = depreciacao_imovel(1_000_000, 0, 25, 10, date(2020, 1, 1), date(2025, 1, 1), None, 500_000)
    assert imp["indicativo_impairment"] == pytest.approx(imp["valor_contabil"] - 500_000)
    # não deprecia além da vida útil
    fim = depreciacao_imovel(100, 0, 1, 0, date(2000, 1, 1), date(2025, 1, 1), None)
    assert fim["depreciacao_acumulada"] == pytest.approx(100) and fim["meses_restantes"] == 0


def test_importador_modelo_e_classes():
    df = ler_planilha("modelo.xlsx", modelo_xlsx())
    assert len(df) == 2
    assert df.loc[0, "classe"] == "Renda fixa" and df.loc[0, "valor_bruto"] == 105000
    assert inferir_classe("Tesouro IPCA+ 2035") == "Renda fixa"
    assert inferir_classe("FII HGLG11") == "Renda variável"
    assert inferir_classe("VGBL Previdência") == "Previdência"


def test_importador_cabecalhos_de_corretora(tmp_path):
    bruto = pd.DataFrame([
        ["Posição consolidada", None, None, None],
        [None, None, None, None],
        ["Produto", "Qtd.", "Preço", "Saldo Bruto"],
        ["CDB BANCO X", "1", "1.050,00", "1.050,00"],
        ["PETR4", "100", "38,50", "3.850,00"],
        ["Total", None, None, "4.900,00"],
    ])
    csv = bruto.to_csv(index=False, header=False, sep=";")
    df = ler_planilha("pos.csv", csv.encode())
    assert list(df["ativo"]) == ["CDB BANCO X", "PETR4"]
    assert df["valor_bruto"].sum() == pytest.approx(4900)
