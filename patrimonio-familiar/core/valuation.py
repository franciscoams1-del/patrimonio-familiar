"""
Demonstrações financeiras, custo de capital e DCF (método Damodaran).

Convenções
- Valores de custos e despesas podem ser digitados positivos ou negativos:
  o cálculo usa o valor absoluto das contas marcadas como "(−)".
- O EBIT é calculado pela DRE "oficial" (custos e despesas já incluem a
  depreciação); EBITDA = EBIT + depreciação e amortização.
- Taxas em decimal (0,12 = 12%).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.utils import num

# (chave, rótulo, natureza) natureza: "+" entrada positiva, "-" entrada subtraída, "=" calculada
DRE_CONTAS = [
    ("receita_bruta", "Receita operacional bruta", "+"),
    ("deducoes", "(−) Deduções da receita (impostos, devoluções)", "-"),
    ("receita_liquida", "= Receita operacional líquida", "="),
    ("custos", "(−) Custos (CPV / CSP)", "-"),
    ("lucro_bruto", "= Lucro bruto", "="),
    ("despesas_vendas", "(−) Despesas com vendas", "-"),
    ("despesas_administrativas", "(−) Despesas gerais e administrativas", "-"),
    ("outras_receitas_despesas", "(±) Outras receitas/despesas operacionais", "+"),
    ("ebit", "= EBIT (resultado operacional)", "="),
    ("depreciacao_amortizacao", "Depreciação e amortização (já incluída nos custos/despesas)", "-"),
    ("ebitda", "= EBITDA", "="),
    ("receitas_financeiras", "(+) Receitas financeiras", "+"),
    ("despesas_financeiras", "(−) Despesas financeiras", "-"),
    ("lair", "= Lucro antes do IR e CSLL", "="),
    ("ir_csll", "(−) IR e CSLL", "-"),
    ("lucro_liquido", "= Lucro líquido", "="),
]

BP_CONTAS = [
    ("caixa", "Caixa e equivalentes", "+"),
    ("aplicacoes_financeiras", "Aplicações financeiras", "+"),
    ("contas_receber", "Contas a receber", "+"),
    ("estoques", "Estoques", "+"),
    ("outros_ativos_circulantes", "Outros ativos circulantes", "+"),
    ("ativo_circulante", "= Ativo circulante", "="),
    ("realizavel_lp", "Realizável a longo prazo", "+"),
    ("investimentos", "Investimentos (participações)", "+"),
    ("imobilizado", "Imobilizado", "+"),
    ("intangivel", "Intangível", "+"),
    ("ativo_nao_circulante", "= Ativo não circulante", "="),
    ("ativo_total", "= ATIVO TOTAL", "="),
    ("fornecedores", "Fornecedores", "+"),
    ("emprestimos_cp", "Empréstimos e financiamentos – curto prazo", "+"),
    ("obrigacoes_fiscais_trabalhistas", "Obrigações fiscais e trabalhistas", "+"),
    ("outros_passivos_circulantes", "Outros passivos circulantes", "+"),
    ("passivo_circulante", "= Passivo circulante", "="),
    ("emprestimos_lp", "Empréstimos e financiamentos – longo prazo", "+"),
    ("outros_passivos_nao_circulantes", "Outros passivos não circulantes", "+"),
    ("passivo_nao_circulante", "= Passivo não circulante", "="),
    ("patrimonio_liquido", "Patrimônio líquido", "+"),
    ("passivo_total_pl", "= PASSIVO + PL", "="),
    ("diferenca", "Diferença (Ativo − Passivo − PL)", "="),
]

PROJ_CONTAS = [
    ("receita_liquida", "Receita operacional líquida", "+"),
    ("custos", "(−) Custos (CPV / CSP)", "-"),
    ("despesas_operacionais", "(−) Despesas operacionais (vendas, adm., outras)", "-"),
    ("ebit", "= EBIT", "="),
    ("depreciacao_amortizacao", "Depreciação e amortização (incluída acima)", "-"),
    ("ebitda", "= EBITDA", "="),
    ("capex", "(−) Investimentos (capex)", "-"),
    ("variacao_capital_giro", "(−) Variação da necessidade de capital de giro", "+"),
]

DRE_ENTRADAS = [c for c, _, n in DRE_CONTAS if n != "="]
BP_ENTRADAS = [c for c, _, n in BP_CONTAS if n != "="]
PROJ_ENTRADAS = [c for c, _, n in PROJ_CONTAS if n != "="]
ROTULOS = {c: r for c, r, _ in DRE_CONTAS + BP_CONTAS + PROJ_CONTAS}


def _a(v) -> float:
    return abs(num(v))


# ---------------------------------------------------------------------------
# Demonstrações
# ---------------------------------------------------------------------------
def calc_dre(v: dict, fator: float = 1.0) -> dict:
    """Completa a DRE a partir das entradas. `fator` anualiza (12/meses)."""
    g = lambda k: num(v.get(k)) * fator  # noqa: E731
    a = lambda k: _a(v.get(k)) * fator   # noqa: E731
    d = {}
    d["receita_bruta"] = g("receita_bruta")
    d["deducoes"] = a("deducoes")
    d["receita_liquida"] = d["receita_bruta"] - d["deducoes"]
    d["custos"] = a("custos")
    d["lucro_bruto"] = d["receita_liquida"] - d["custos"]
    d["despesas_vendas"] = a("despesas_vendas")
    d["despesas_administrativas"] = a("despesas_administrativas")
    d["outras_receitas_despesas"] = g("outras_receitas_despesas")
    d["ebit"] = d["lucro_bruto"] - d["despesas_vendas"] - d["despesas_administrativas"] + d["outras_receitas_despesas"]
    d["depreciacao_amortizacao"] = a("depreciacao_amortizacao")
    d["ebitda"] = d["ebit"] + d["depreciacao_amortizacao"]
    d["receitas_financeiras"] = g("receitas_financeiras")
    d["despesas_financeiras"] = a("despesas_financeiras")
    d["lair"] = d["ebit"] + d["receitas_financeiras"] - d["despesas_financeiras"]
    d["ir_csll"] = a("ir_csll")
    d["lucro_liquido"] = d["lair"] - d["ir_csll"]
    return d


def calc_bp(v: dict) -> dict:
    g = lambda k: num(v.get(k))  # noqa: E731
    d = {k: g(k) for k in BP_ENTRADAS}
    d["ativo_circulante"] = sum(d[k] for k in ("caixa", "aplicacoes_financeiras", "contas_receber", "estoques",
                                               "outros_ativos_circulantes"))
    d["ativo_nao_circulante"] = sum(d[k] for k in ("realizavel_lp", "investimentos", "imobilizado", "intangivel"))
    d["ativo_total"] = d["ativo_circulante"] + d["ativo_nao_circulante"]
    d["passivo_circulante"] = sum(d[k] for k in ("fornecedores", "emprestimos_cp", "obrigacoes_fiscais_trabalhistas",
                                                 "outros_passivos_circulantes"))
    d["passivo_nao_circulante"] = d["emprestimos_lp"] + d["outros_passivos_nao_circulantes"]
    d["passivo_total_pl"] = d["passivo_circulante"] + d["passivo_nao_circulante"] + d["patrimonio_liquido"]
    d["diferenca"] = d["ativo_total"] - d["passivo_total_pl"]
    # indicadores auxiliares
    d["divida_bruta"] = d["emprestimos_cp"] + d["emprestimos_lp"]
    d["caixa_total"] = d["caixa"] + d["aplicacoes_financeiras"]
    d["divida_liquida"] = d["divida_bruta"] - d["caixa_total"]
    d["ncg"] = (d["contas_receber"] + d["estoques"] + d["outros_ativos_circulantes"]) - (
        d["fornecedores"] + d["obrigacoes_fiscais_trabalhistas"] + d["outros_passivos_circulantes"])
    d["ativo_fixo"] = d["imobilizado"] + d["intangivel"]
    return d


def calc_proj(v: dict, aliquota: float) -> dict:
    d = {}
    d["receita_liquida"] = num(v.get("receita_liquida"))
    d["custos"] = _a(v.get("custos"))
    d["despesas_operacionais"] = _a(v.get("despesas_operacionais"))
    d["ebit"] = d["receita_liquida"] - d["custos"] - d["despesas_operacionais"]
    d["depreciacao_amortizacao"] = _a(v.get("depreciacao_amortizacao"))
    d["ebitda"] = d["ebit"] + d["depreciacao_amortizacao"]
    d["capex"] = _a(v.get("capex"))
    d["variacao_capital_giro"] = num(v.get("variacao_capital_giro"))
    d["nopat"] = d["ebit"] * (1 - aliquota)
    d["fcff"] = d["nopat"] + d["depreciacao_amortizacao"] - d["capex"] - d["variacao_capital_giro"]
    return d


def fcff_historico(dre: dict, bp: dict, bp_anterior: dict | None, aliquota: float, fator: float = 1.0) -> dict:
    """FCFF de um período realizado. Capex e ΔNCG derivados do balanço
    (capex = Δ ativo fixo + D&A). `fator` anualiza fluxos de balancete."""
    da = dre["depreciacao_amortizacao"]
    if bp_anterior:
        capex = (bp["ativo_fixo"] - bp_anterior["ativo_fixo"]) * fator + da
        dncg = (bp["ncg"] - bp_anterior["ncg"]) * fator
    else:
        capex, dncg = None, None
    nopat = dre["ebit"] * (1 - aliquota)
    fcff = None if capex is None else nopat + da - capex - dncg
    return {"ebit": dre["ebit"], "nopat": nopat, "depreciacao_amortizacao": da,
            "capex": capex, "variacao_capital_giro": dncg, "fcff": fcff}


# ---------------------------------------------------------------------------
# Custo da dívida (despesa financeira / endividamento, ponderado no tempo)
# ---------------------------------------------------------------------------
def custo_divida_ponderado(periodos: list[dict]) -> tuple[pd.DataFrame, float | None]:
    """
    periodos: lista ordenada no tempo com
        {"periodo": "2023", "meses": 12, "despesa_financeira": x, "divida_final": y}
    Para cada período a dívida média = (dívida do fim do período anterior + dívida final)/2.
    "Dívida-ano" = dívida média × meses/12  (ponderação pelo tempo em que a dívida ficou em aberto).
    Kd = Σ despesas financeiras / Σ dívida-ano  → taxa anual implícita.
    """
    linhas = []
    anterior = None
    for p in periodos:
        dfim = num(p.get("divida_final"))
        dini = num(anterior) if anterior is not None else dfim
        media = (dini + dfim) / 2
        meses = int(p.get("meses") or 12)
        divida_ano = media * meses / 12
        desp = _a(p.get("despesa_financeira"))
        taxa = desp / divida_ano if divida_ano > 0 else None
        linhas.append({
            "Período": p["periodo"], "Meses": meses, "Dívida inicial": dini, "Dívida final": dfim,
            "Dívida média": media, "Despesa financeira": desp,
            "Desp. fin. / endividamento (% a.a.)": None if taxa is None else taxa * 100,
            "Peso no tempo (dívida-ano)": divida_ano,
        })
        anterior = dfim
    df = pd.DataFrame(linhas)
    if df.empty or df["Peso no tempo (dívida-ano)"].sum() <= 0:
        return df, None
    kd = df["Despesa financeira"].sum() / df["Peso no tempo (dívida-ano)"].sum()
    return df, kd


def custo_divida_contratos(dividas: pd.DataFrame, taxas_indexador: dict) -> float | None:
    """Taxa média ponderada pelo saldo devedor dos contratos (taxa total estimada a.a.)."""
    if dividas is None or dividas.empty:
        return None
    tot, soma = 0.0, 0.0
    for _, r in dividas.iterrows():
        saldo = num(r.get("saldo_devedor"))
        if saldo <= 0:
            continue
        idx = str(r.get("indexador") or "Pré").strip()
        spread = num(r.get("taxa_aa")) / 100
        base = taxas_indexador.get(idx, 0.0)
        if idx.upper() in ("% CDI", "%CDI"):
            taxa = base * spread  # ex.: 110% do CDI
        else:
            taxa = (1 + base) * (1 + spread) - 1 if base else spread
        soma += saldo * taxa
        tot += saldo
    return soma / tot if tot > 0 else None


# ---------------------------------------------------------------------------
# Custo de capital (Damodaran)
# ---------------------------------------------------------------------------
@dataclass
class ParametrosWACC:
    treasury_5y: float            # rendimento do Treasury de 5 anos (USD)
    ajuste_default_eua: float     # spread de default dos EUA subtraído (Damodaran pós-rebaixamento)
    beta_desalavancado: float
    de_alvo: float                # Dívida / Equity
    aliquota: float               # IR + CSLL
    erp_maduro: float             # prêmio de risco de mercado maduro
    spread_pais: float            # EMBI+, CDS ou spread de título soberano
    lambda_pais: float = 1.0      # σ ações / σ títulos (Damodaran); 1 = só o spread
    forma_crp: str = "somado"     # "somado" (λ=1 para a empresa) ou "beta" (β × CRP)
    inflacao_brasil: float = 0.04
    inflacao_eua: float = 0.025
    kd_pre_ir: float = 0.12       # custo da dívida em R$ antes de IR
    premio_porte: float = 0.0     # prêmio adicional opcional (empresa fechada/pequena)


@dataclass
class ResultadoWACC:
    rf_usd: float
    beta_alavancado: float
    crp: float
    ke_usd: float
    ke_brl: float
    kd_pre_ir: float
    kd_pos_ir: float
    peso_equity: float
    peso_divida: float
    wacc: float
    memoria: list = field(default_factory=list)


def beta_realavancado(beta_u: float, de: float, aliquota: float) -> float:
    """Hamada: βL = βU × [1 + (1 − t) × D/E]."""
    return beta_u * (1 + (1 - aliquota) * de)


def calcular_wacc(p: ParametrosWACC) -> ResultadoWACC:
    rf = p.treasury_5y - p.ajuste_default_eua
    bl = beta_realavancado(p.beta_desalavancado, p.de_alvo, p.aliquota)
    crp = p.spread_pais * p.lambda_pais
    if p.forma_crp == "beta":
        ke_usd = rf + bl * (p.erp_maduro + crp) + p.premio_porte
    else:
        ke_usd = rf + bl * p.erp_maduro + crp + p.premio_porte
    ke_brl = (1 + ke_usd) * (1 + p.inflacao_brasil) / (1 + p.inflacao_eua) - 1
    kd_pos = p.kd_pre_ir * (1 - p.aliquota)
    wd = p.de_alvo / (1 + p.de_alvo) if p.de_alvo > -1 else 0.0
    we = 1 - wd
    wacc = we * ke_brl + wd * kd_pos
    mem = [
        ("Rf (Treasury 5 anos − default EUA)", rf),
        ("Beta realavancado βL = βU×[1+(1−t)×D/E]", bl),
        ("Prêmio de risco-país (spread × λ)", crp),
        ("Ke em US$ = Rf + βL×ERP + CRP" + (" (CRP × β)" if p.forma_crp == "beta" else "") +
         (" + prêmio porte" if p.premio_porte else ""), ke_usd),
        ("Ke em R$ = (1+Ke US$)×(1+π BR)/(1+π EUA) − 1", ke_brl),
        ("Kd antes do IR (despesa financeira / dívida)", p.kd_pre_ir),
        ("Kd após IR = Kd × (1 − t)", kd_pos),
        ("Peso do capital próprio E/(D+E)", we),
        ("Peso da dívida D/(D+E)", wd),
        ("WACC", wacc),
    ]
    return ResultadoWACC(rf, bl, crp, ke_usd, ke_brl, p.kd_pre_ir, kd_pos, we, wd, wacc, mem)


# ---------------------------------------------------------------------------
# DCF
# ---------------------------------------------------------------------------
@dataclass
class ResultadoDCF:
    fluxos: pd.DataFrame
    valor_presente_fluxos: float
    valor_terminal: float
    vp_valor_terminal: float
    valor_firma: float
    divida_bruta: float
    caixa: float
    ajustes: float
    valor_equity: float
    pct_terminal: float


def dcf(fcff_base_anual: float, projecoes: list[dict], wacc: float, g: float,
        meses_base: int, aliquota: float, mid_year: bool = True, incluir_restante: bool = True,
        metodo_perpetuidade: str = "damodaran", roic_perpetuidade: float | None = None,
        divida_bruta: float = 0.0, caixa: float = 0.0, ajustes: float = 0.0,
        ano_base: int | None = None) -> ResultadoDCF:
    """
    Data-base = data do balancete mais recente (fim do mês `meses_base` do ano corrente).
    - Restante do ano corrente: FCFF anualizado × (12 − meses)/12.
    - Anos projetados: fluxos de `projecoes` (lista de dicts calc_proj), terminando
      em (12 − meses)/12 + k anos a partir da data-base.
    - Perpetuidade:
        "gordon":    VT = FCFF_n × (1+g) / (WACC − g)
        "damodaran": reinvestimento coerente com o crescimento:
                     FCFF_{n+1} = EBIT_n×(1+g)×(1−t)×(1 − g/ROIC);  VT = FCFF_{n+1}/(WACC − g)
                     (ROIC padrão = WACC, i.e., sem retorno excedente na perpetuidade)
    """
    if wacc <= g:
        raise ValueError("O WACC precisa ser maior que a taxa de crescimento na perpetuidade (g).")
    if not projecoes:
        raise ValueError("Informe a projeção dos próximos anos.")
    resto = max(0, 12 - int(meses_base)) / 12
    linhas = []
    if incluir_restante and resto > 0:
        f = fcff_base_anual * resto
        t = resto / 2 if mid_year else resto
        linhas.append({"Período": f"Restante de {ano_base}" if ano_base else "Restante do ano",
                       "FCFF": f, "Tempo (anos)": t})
    for k, p in enumerate(projecoes, start=1):
        t = resto + k - (0.5 if mid_year else 0.0)
        rot = str(ano_base + k) if ano_base else f"Ano {k}"
        linhas.append({"Período": rot, "FCFF": p["fcff"], "Tempo (anos)": t})
    df = pd.DataFrame(linhas)
    df["Fator de desconto"] = 1 / (1 + wacc) ** df["Tempo (anos)"]
    df["Valor presente"] = df["FCFF"] * df["Fator de desconto"]

    ult = projecoes[-1]
    if metodo_perpetuidade == "gordon":
        fcff_n1 = ult["fcff"] * (1 + g)
    else:
        roic = roic_perpetuidade if roic_perpetuidade else wacc
        reinvest = g / roic if roic > 0 else 0
        fcff_n1 = ult["ebit"] * (1 + g) * (1 - aliquota) * (1 - reinvest)
    vt = fcff_n1 / (wacc - g)
    t_vt = resto + len(projecoes)
    vp_vt = vt / (1 + wacc) ** t_vt
    vp_fluxos = float(df["Valor presente"].sum())
    ev = vp_fluxos + vp_vt
    equity = ev - divida_bruta + caixa + ajustes
    return ResultadoDCF(df, vp_fluxos, vt, vp_vt, ev, divida_bruta, caixa, ajustes, equity,
                        vp_vt / ev if ev else 0.0)


def sensibilidade(fn_equity, wacc: float, g: float, passos_wacc=(-0.02, -0.01, 0, 0.01, 0.02),
                  passos_g=(-0.01, -0.005, 0, 0.005, 0.01)) -> pd.DataFrame:
    """Tabela de valor do equity variando WACC (linhas) e g (colunas)."""
    dados = {}
    for dg in passos_g:
        col = f"g = {(g + dg) * 100:.1f}%".replace(".", ",")
        dados[col] = []
        for dw in passos_wacc:
            try:
                dados[col].append(fn_equity(wacc + dw, g + dg))
            except ValueError:
                dados[col].append(None)
    idx = [f"WACC = {(wacc + dw) * 100:.1f}%".replace(".", ",") for dw in passos_wacc]
    return pd.DataFrame(dados, index=idx)


def projecao_automatica(base: dict, crescimento: list[float], margem_ebitda: float, da_pct: float,
                        capex_pct: float, ncg_pct: float, custos_pct: float, ncg_base: float) -> list[dict]:
    """Gera rascunho de projeção a partir de premissas percentuais sobre a receita."""
    out = []
    receita = num(base.get("receita_liquida"))
    ncg_ant = ncg_base
    for gr in crescimento:
        receita = receita * (1 + gr)
        ebitda = receita * margem_ebitda
        da = receita * da_pct
        custos = receita * custos_pct
        desp = receita - custos - (ebitda - da)
        if desp < 0:  # custos informados maiores que o compatível com a margem
            custos, desp = receita - (ebitda - da), 0.0
        ncg = receita * ncg_pct
        out.append({"receita_liquida": receita, "custos": custos, "despesas_operacionais": desp,
                    "depreciacao_amortizacao": da, "capex": receita * capex_pct,
                    "variacao_capital_giro": ncg - ncg_ant})
        ncg_ant = ncg
    return out
