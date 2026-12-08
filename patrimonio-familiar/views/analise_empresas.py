"""Balanço, DRE (3 anos), balancete atual, projeção (3 anos) e DCF pelo método Damodaran."""
import json
from datetime import date, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import auth, db, financeiro, mercado, ui
from core.utils import brl, brl_mi, fmt_cnpj, fmt_data, num, pct
from core.valuation import (BP_CONTAS, BP_ENTRADAS, DRE_CONTAS, DRE_ENTRADAS, PROJ_CONTAS, PROJ_ENTRADAS,
                            ParametrosWACC, calc_bp, calc_dre, calc_proj, calcular_wacc, custo_divida_contratos,
                            custo_divida_ponderado, dcf, fcff_historico, projecao_automatica,
                            sensibilidade)

gid = ui.exigir_grupo()
ui.cabecalho("Balanço, DRE e valuation", f"{ui.nome_grupo(gid)} · demonstrações, projeções e DCF (método Damodaran)")
usuario = st.session_state["usuario"]["username"]
editor = auth.pode_editar()

pj = db.ler("pessoas_juridicas", {"grupo_id": gid}, ordem=["razao_social"], colunas=["cnpj", "razao_social"])
if pj.empty:
    st.info("Cadastre as empresas do grupo em **Empresas (CNPJ)**.")
    st.stop()
nomes = dict(zip(pj["cnpj"], pj["razao_social"]))

c1, c2, c3 = st.columns([2.2, 0.8, 0.8])
com_dados = set(db.ler("demonstrativos", {"cnpj": pj["cnpj"].tolist()}, colunas=["cnpj"])["cnpj"])
lista_pj = sorted(pj["cnpj"].tolist(), key=lambda c: (c not in com_dados, nomes[c]))
cnpj = c1.selectbox("Empresa", lista_pj, format_func=lambda c: f"{nomes[c]} — {fmt_cnpj(c)}"
                    + ("" if c in com_dados else " (sem demonstrações)"))
dados = financeiro.carregar(cnpj)
ano_padrao = max(dados["BALANCETE"]) if dados["BALANCETE"] else date.today().year
ano = int(c2.number_input("Ano corrente", 2000, 2100, ano_padrao, 1, key=f"ano_{cnpj}"))
meses = int(c3.number_input("Meses no balancete", 1, 12, int(dados["meses"].get(ano, max(date.today().month - 1, 1))),
                            1, key=f"meses_{cnpj}_{ano}",
                            help="Quantos meses do ano corrente o balancete acumula (ex.: até outubro = 10)."))
anos_real = [ano - 3, ano - 2, ano - 1]
anos_proj = [ano + 1, ano + 2, ano + 3]
fator = 12 / meses
COL_BAL = f"Balancete {ano} ({meses}m)"


def _grade(contas: list[tuple], entradas: list[str], fontes: list[tuple[str, dict]]) -> pd.DataFrame:
    linhas = []
    for c, rot, nat in contas:
        if c not in entradas:
            continue
        ln = {"conta": c, "Conta": rot}
        for col, d in fontes:
            v = d.get(c)
            ln[col] = None if v is None or (isinstance(v, float) and pd.isna(v)) else float(v)
        linhas.append(ln)
    df = pd.DataFrame(linhas)
    for col, _ in fontes:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")
    return df


def _cfg_grade(colunas: list[str]) -> dict:
    cfg = {"conta": None, "Conta": st.column_config.TextColumn("Conta", disabled=True, width="large")}
    for col in colunas:
        cfg[col] = st.column_config.NumberColumn(col, format="localized")
    return cfg


def _salvar_grade(df: pd.DataFrame, tipo_por_coluna: dict) -> None:
    for col, (tipo, ano_col, m) in tipo_por_coluna.items():
        valores = dict(zip(df["conta"], df[col]))
        # mantém contas já gravadas do mesmo período que não estão nesta grade (ex.: DRE x BP)
        atuais = dados[tipo].get(ano_col, {})
        combinado = {**atuais, **valores}
        financeiro.salvar_periodo(cnpj, tipo, ano_col, combinado, m)


def _tabela_calc(contas, calc: dict[str, dict], formato_neg=True) -> pd.DataFrame:
    linhas = []
    for c, rot, nat in contas:
        ln = {"Conta": rot}
        for col, d in calc.items():
            v = d.get(c)
            ln[col] = -v if (formato_neg and nat == "-" and v) else v
        linhas.append(ln)
    return pd.DataFrame(linhas)


def _estilo(df: pd.DataFrame):
    cols = [c for c in df.columns if c != "Conta"]
    sty = df.style.format({c: lambda v: "" if v is None or pd.isna(v) else f"{v:,.0f}".replace(",", ".") for c in cols})
    return sty.apply(lambda r: ["font-weight:600; background-color:#f4f6f8" if str(r["Conta"]).startswith("=") else ""
                                for _ in r], axis=1)


fontes_real = [(str(a), dados["REALIZADO"].get(a, {})) for a in anos_real]
fonte_bal = (COL_BAL, dados["BALANCETE"].get(ano, {}))

aba_bp, aba_dre, aba_proj, aba_dcf, aba_ind = st.tabs(
    ["Balanço patrimonial", "DRE", "Projeção 3 anos", "Custo de capital e DCF", "Indicadores"])

# ---------------------------------------------------------------------------
with aba_bp:
    st.caption("Informe os saldos em R$. Os totais são calculados. O balancete é a posição mais recente do ano corrente.")
    grade = _grade(BP_CONTAS, BP_ENTRADAS, fontes_real + [fonte_bal])
    ed = ui.editor_salvar(grade, f"bp_{cnpj}_{ano}_{meses}", num_rows="fixed", height=38 + 35 * len(grade),
                          column_config=_cfg_grade([c for c, _ in fontes_real] + [COL_BAL]))
    if editor and st.button("💾 Salvar balanço", type="primary", key="salvar_bp"):
        mapa = {str(a): ("REALIZADO", a, 12) for a in anos_real}
        mapa[COL_BAL] = ("BALANCETE", ano, meses)
        _salvar_grade(ed, mapa)
        db.auditar(usuario, "salvar_balanco", fmt_cnpj(cnpj))
        ui.avisar("Balanço salvo.")
        st.rerun()
    calc = {col: calc_bp(dict(zip(ed["conta"], ed[col]))) for col in [c for c, _ in fontes_real] + [COL_BAL]}
    st.markdown("##### Balanço completo")
    st.dataframe(_estilo(_tabela_calc(BP_CONTAS, calc, formato_neg=False)), hide_index=True, width="stretch",
                 height=38 + 35 * len(BP_CONTAS))
    dif = {k: v["diferenca"] for k, v in calc.items() if abs(v["diferenca"]) > 1 and v["ativo_total"]}
    if dif:
        st.warning("Balanço não fecha (Ativo ≠ Passivo + PL) em: " + ", ".join(f"{k} ({brl(v)})" for k, v in dif.items()))
    ui.anexos(cnpj, "PJ", "EMPRESA", "DEMONSTRACOES", ["Balanço / DRE", "Balancete", "Relatório de auditoria",
                                                       "Projeção da administração", "Outros"], chave=f"anx_bp_{cnpj}")

# ---------------------------------------------------------------------------
with aba_dre:
    st.caption("Custos e despesas podem ser digitados positivos (o sistema subtrai). "
               "Depreciação/amortização: informe o valor já embutido nos custos e despesas (vem da DFC ou notas).")
    grade = _grade(DRE_CONTAS, DRE_ENTRADAS, fontes_real + [fonte_bal])
    ed_dre = ui.editor_salvar(grade, f"dre_{cnpj}_{ano}_{meses}", num_rows="fixed", height=38 + 35 * len(grade),
                              column_config=_cfg_grade([c for c, _ in fontes_real] + [COL_BAL]))
    if editor and st.button("💾 Salvar DRE", type="primary", key="salvar_dre"):
        mapa = {str(a): ("REALIZADO", a, 12) for a in anos_real}
        mapa[COL_BAL] = ("BALANCETE", ano, meses)
        _salvar_grade(ed_dre, mapa)
        db.auditar(usuario, "salvar_dre", fmt_cnpj(cnpj))
        ui.avisar("DRE salva.")
        st.rerun()
    calc_d = {col: calc_dre(dict(zip(ed_dre["conta"], ed_dre[col]))) for col in [c for c, _ in fontes_real] + [COL_BAL]}
    calc_d[f"{ano} anualizado"] = calc_dre(dict(zip(ed_dre["conta"], ed_dre[COL_BAL])), fator)
    st.markdown(f"##### DRE completa · ano corrente anualizado = balancete × 12/{meses}")
    st.dataframe(_estilo(_tabela_calc(DRE_CONTAS, calc_d)), hide_index=True, width="stretch",
                 height=38 + 35 * len(DRE_CONTAS))

# Dados consolidados para as demais abas (sempre do banco + edições não salvas da tela)
dre_hist = {a: calc_dre(dados["REALIZADO"].get(a, {})) for a in anos_real}
bp_hist = {a: calc_bp(dados["REALIZADO"].get(a, {})) for a in anos_real}
dre_bal_ytd = calc_dre(dados["BALANCETE"].get(ano, {}))
dre_bal = calc_dre(dados["BALANCETE"].get(ano, {}), fator)
bp_bal = calc_bp(dados["BALANCETE"].get(ano, {}))
tem_bal = bool(dados["BALANCETE"].get(ano))
ult_real = next((a for a in reversed(anos_real) if dados["REALIZADO"].get(a)), None)

# ---------------------------------------------------------------------------
with aba_proj:
    st.caption("Projeção dos próximos 3 anos em R$ nominais. Use o gerador para um rascunho e ajuste as células.")
    base_rl = dre_bal["receita_liquida"] if tem_bal else (dre_hist[ult_real]["receita_liquida"] if ult_real else 0)
    with st.expander("⚙️ Gerar rascunho a partir de premissas"):
        c1, c2, c3, c4 = st.columns(4)
        g1 = c1.number_input(f"Crescimento {anos_proj[0]} (%)", value=8.0, step=0.5)
        g2 = c2.number_input(f"Crescimento {anos_proj[1]} (%)", value=7.0, step=0.5)
        g3 = c3.number_input(f"Crescimento {anos_proj[2]} (%)", value=6.0, step=0.5)
        mg_hist = dre_bal["ebitda"] / dre_bal["receita_liquida"] * 100 if tem_bal and dre_bal["receita_liquida"] else 15.0
        mg = c4.number_input("Margem EBITDA (%)", value=round(mg_hist, 1), step=0.5)
        c1, c2, c3, c4 = st.columns(4)
        cpv_hist = dre_bal["custos"] / dre_bal["receita_liquida"] * 100 if tem_bal and dre_bal["receita_liquida"] else 55.0
        cpv = c1.number_input("Custos / receita (%)", value=round(cpv_hist, 1), step=0.5)
        da = c2.number_input("D&A / receita (%)", value=3.0, step=0.25)
        capex = c3.number_input("Capex / receita (%)", value=4.0, step=0.25)
        ncg_hist = bp_bal["ncg"] / dre_bal["receita_liquida"] * 100 if tem_bal and dre_bal["receita_liquida"] else 15.0
        ncg = c4.number_input("NCG / receita (%)", value=round(ncg_hist, 1), step=0.5)
        st.caption(f"Base: receita líquida de {ano} anualizada = {brl(base_rl)}")
        if editor and st.button("Gerar rascunho da projeção"):
            proj = projecao_automatica({"receita_liquida": base_rl}, [g1 / 100, g2 / 100, g3 / 100], mg / 100, da / 100,
                                       capex / 100, ncg / 100, cpv / 100, bp_bal["ncg"] if tem_bal else 0.0)
            for a, p in zip(anos_proj, proj):
                financeiro.salvar_periodo(cnpj, "PROJECAO", a, p, 12)
            db.auditar(usuario, "gerar_projecao", fmt_cnpj(cnpj))
            st.rerun()
    fontes_p = [(str(a), dados["PROJECAO"].get(a, {})) for a in anos_proj]
    grade = _grade(PROJ_CONTAS, PROJ_ENTRADAS, fontes_p)
    ed_p = ui.editor_salvar(grade, f"proj_{cnpj}_{ano}", num_rows="fixed",
                            column_config=_cfg_grade([str(a) for a in anos_proj]))
    if editor and st.button("💾 Salvar projeção", type="primary", key="salvar_proj"):
        _salvar_grade(ed_p, {str(a): ("PROJECAO", a, 12) for a in anos_proj})
        db.auditar(usuario, "salvar_projecao", fmt_cnpj(cnpj))
        ui.avisar("Projeção salva.")
        st.rerun()

# ---------------------------------------------------------------------------
with aba_dcf:
    st.markdown("##### 1. Dados de mercado")
    c1, c2 = st.columns([1, 3])
    if c1.button("🔄 Capturar dados de mercado agora"):
        with st.spinner("Consultando FRED, Ipeadata, Banco Central e Damodaran..."):
            res = mercado.capturar_tudo()
        ok = [k for k, v in res.items() if v == "ok"]
        falhas = {k: v for k, v in res.items() if v != "ok"}
        if ok:
            st.success("Atualizados: " + ", ".join(ok))
        if falhas:
            st.warning("Não capturados (use o valor salvo ou digite): " + ", ".join(f"{k} {v}" for k, v in falhas.items()))
    linhas_m = []
    for chave, rot in [("treasury_5y", "Treasury 5 anos (EUA)"), ("embi_brasil", "EMBI+ Risco-Brasil"),
                       ("crp_damodaran", "Prêmio de risco-país Brasil (Damodaran)"),
                       ("inflacao_eua", "Inflação esperada EUA (5 anos)"), ("inflacao_brasil", "IPCA esperado (Focus)"),
                       ("cdi", "CDI"), ("erp_maduro", "ERP de mercado maduro (Damodaran)"),
                       ("ajuste_default_eua", "Default spread dos EUA (Damodaran)")]:
        m = mercado.obter(chave)
        linhas_m.append({"Indicador": rot, "Valor": pct(m["valor"]) if m else "—",
                         "Data": m["data_ref"] if m else "—", "Fonte": m["fonte"] if m else "não capturado"})
    c2.dataframe(pd.DataFrame(linhas_m), hide_index=True, width="stretch")

    st.markdown("##### 2. Custo do capital próprio (Ke)")
    c1, c2, c3 = st.columns(3)
    with c1:
        rf = st.number_input("Treasury 5 anos (%)", value=round(mercado.valor("treasury_5y", 0.04) * 100, 3), step=0.05,
                             format="%.3f") / 100
        aj_eua = st.number_input("(−) Default spread dos EUA (%)", value=round(mercado.valor("ajuste_default_eua") * 100, 3),
                                 step=0.01, format="%.3f",
                                 help="Damodaran passou a descontar o risco de default dos EUA do Treasury após o "
                                      "rebaixamento da Moody's. Use 0 para não ajustar.") / 100
        erp = st.number_input("ERP de mercado maduro (%)", value=round(mercado.valor("erp_maduro") * 100, 2), step=0.05,
                              format="%.2f") / 100
    with c2:
        regiao = st.selectbox("Tabela de betas Damodaran", list(mercado.DAMODARAN_BETAS))
        try:
            betas = mercado.betas_damodaran(regiao)
            setor = st.selectbox("Setor", betas["Setor (Damodaran)"].tolist())
            linha_b = betas[betas["Setor (Damodaran)"] == setor].iloc[0]
            usar_cash = st.checkbox("Usar beta ajustado para caixa", value=True)
            bu_dam = linha_b["Beta desalavancado ajustado p/ caixa"] if usar_cash and pd.notna(
                linha_b["Beta desalavancado ajustado p/ caixa"]) else linha_b["Beta desalavancado"]
            de_setor = num(linha_b["D/E"])
            st.caption(f"βU = {bu_dam:.2f} · D/E do setor = {de_setor*100:.1f}% · {int(num(linha_b['Nº empresas']))} empresas")
        except Exception as e:  # noqa: BLE001
            st.warning(f"Não foi possível baixar a tabela do Damodaran agora ({type(e).__name__}). Informe o beta.")
            bu_dam, de_setor, setor = 1.0, 0.3, "Manual"
        bu = st.number_input("Beta desalavancado (βU)", value=round(float(bu_dam), 3), step=0.01, format="%.3f",
                             key=f"bu_{cnpj}_{regiao}_{setor}")
    with c3:
        aliq = st.number_input("Alíquota IR + CSLL (%)", value=34.0, step=0.5) / 100
        divida_bal = bp_bal["divida_bruta"] if tem_bal else (bp_hist[ult_real]["divida_bruta"] if ult_real else 0.0)
        pl_bal = bp_bal["patrimonio_liquido"] if tem_bal else (bp_hist[ult_real]["patrimonio_liquido"] if ult_real else 0.0)
        de_empresa = divida_bal / pl_bal if pl_bal > 0 else 0.0
        fonte_de = st.radio("Estrutura de capital (D/E)", ["Empresa (dívida / PL contábil)", "Setor (Damodaran)", "Manual"])
        de_ini = de_empresa if fonte_de.startswith("Empresa") else de_setor if fonte_de.startswith("Setor") else 0.3
        de = st.number_input("D/E (%)", value=round(de_ini * 100, 2), step=1.0, key=f"de_{cnpj}_{ano}_{meses}_{fonte_de}") / 100

    c1, c2, c3 = st.columns(3)
    with c1:
        fonte_rp = st.selectbox("Risco-país", ["EMBI+ Brasil (Ipeadata)", "CDS 5 anos Brasil (informar)",
                                               "Spread de título soberano (informar)",
                                               "Prêmio de risco-país Damodaran (CRP)"])
        if fonte_rp.startswith("EMBI"):
            sp_ini = mercado.valor("embi_brasil", 0.02)
        elif fonte_rp.startswith("Prêmio"):
            sp_ini = mercado.valor("crp_damodaran", 0.03)
        else:
            sp_ini = mercado.valor("cds_brasil", 0.015)
        spread = st.number_input("Spread / prêmio (pontos-base)", value=float(round(sp_ini * 10000)), step=5.0,
                                 key=f"sp_{cnpj}_{fonte_rp}") / 10000
        if fonte_rp.startswith("CDS") and editor:
            if st.button("Salvar CDS informado"):
                mercado.salvar("cds_brasil", spread, date.today().isoformat(), "CDS 5 anos Brasil – informado pela equipe")
    with c2:
        lam = st.number_input("Multiplicador λ (σ ações / σ títulos)", value=1.0 if fonte_rp.startswith("Prêmio")
                              else float(mercado.valor("lambda_pais", 1.0)), step=0.05,
                              disabled=fonte_rp.startswith("Prêmio"),
                              help="Damodaran multiplica o spread soberano pela volatilidade relativa do mercado de "
                                   "ações. 1,0 = somar só o spread. O CRP do Damodaran já vem ajustado.")
        forma = st.radio("Aplicação do risco-país", ["Somado ao Ke", "Proporcional ao beta (β × CRP)"])
        premio = st.number_input("Prêmio adicional (porte/iliquidez, %)", value=0.0, step=0.25) / 100
    with c3:
        pi_br = st.number_input("Inflação esperada Brasil (%)", value=round(mercado.valor("inflacao_brasil") * 100, 2),
                                step=0.1) / 100
        pi_us = st.number_input("Inflação esperada EUA (%)", value=round(mercado.valor("inflacao_eua") * 100, 2),
                                step=0.1) / 100
        st.caption("Ke é calculado em US$ e convertido para R$ pelo diferencial de inflação (Damodaran).")

    st.markdown("##### 3. Custo da dívida (Kd)")
    periodos = []
    for a in anos_real:
        if dados["REALIZADO"].get(a):
            periodos.append({"periodo": str(a), "meses": 12, "despesa_financeira": dre_hist[a]["despesas_financeiras"],
                             "divida_final": bp_hist[a]["divida_bruta"]})
    if tem_bal:
        periodos.append({"periodo": f"{ano} ({meses}m)", "meses": meses,
                         "despesa_financeira": dre_bal_ytd["despesas_financeiras"], "divida_final": bp_bal["divida_bruta"]})
    tab_kd, kd_hist = custo_divida_ponderado(periodos)
    contratos = db.ler("dividas", {"devedor_doc": cnpj})
    taxas_idx = {"CDI": mercado.valor("cdi", 0.11), "% CDI": mercado.valor("cdi", 0.11),
                 "Selic": mercado.valor("cdi", 0.11), "IPCA": pi_br, "Pré": 0.0, "TR": 0.0, "IGP-M": pi_br}
    kd_contr = custo_divida_contratos(contratos, taxas_idx)
    c1, c2 = st.columns([2.2, 1])
    with c1:
        if tab_kd.empty:
            st.caption("Lance DRE e balanço para calcular o Kd pela despesa financeira.")
        else:
            ui.tabela_brl(tab_kd, colunas_moeda=["Dívida inicial", "Dívida final", "Dívida média", "Despesa financeira",
                                                 "Peso no tempo (dívida-ano)"],
                          colunas_pct=["Desp. fin. / endividamento (% a.a.)"])
            st.caption("Kd ponderado no tempo = Σ despesas financeiras ÷ Σ (dívida média × meses/12). Atenção: a "
                       "despesa financeira contábil pode incluir variação cambial, multas e juros de tributos.")
    with c2:
        opcoes_kd = []
        if kd_hist is not None:
            opcoes_kd.append(f"Despesa financeira / dívida: {pct(kd_hist)}")
        if kd_contr is not None:
            opcoes_kd.append(f"Contratos cadastrados: {pct(kd_contr)}")
        opcoes_kd.append("Manual")
        esc_kd = st.radio("Kd a usar", opcoes_kd)
        kd_ini = kd_hist if esc_kd.startswith("Despesa") else kd_contr if esc_kd.startswith("Contratos") else 0.13
        kd = st.number_input("Kd antes do IR (%)", value=round((kd_ini or 0.13) * 100, 2), step=0.1,
                             key=f"kd_{cnpj}_{ano}_{meses}_{esc_kd}") / 100

    p = ParametrosWACC(treasury_5y=rf, ajuste_default_eua=aj_eua, beta_desalavancado=bu, de_alvo=de, aliquota=aliq,
                       erp_maduro=erp, spread_pais=spread, lambda_pais=lam if not fonte_rp.startswith("Prêmio") else 1.0,
                       forma_crp="beta" if forma.startswith("Proporcional") else "somado", inflacao_brasil=pi_br,
                       inflacao_eua=pi_us, kd_pre_ir=kd, premio_porte=premio)
    w = calcular_wacc(p)
    st.markdown("##### 4. WACC")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Ke (R$)", pct(w.ke_brl), border=True)
    k2.metric("Kd após IR", pct(w.kd_pos_ir), border=True)
    k3.metric("βL", f"{w.beta_alavancado:.2f}".replace(".", ","), border=True)
    k4.metric("WACC", pct(w.wacc), border=True)
    with st.expander("Memória de cálculo do WACC"):
        st.dataframe(pd.DataFrame([(a, f"{b:.4f}" if "Beta" in a else pct(b)) for a, b in w.memoria],
                                  columns=["Etapa", "Valor"]), hide_index=True, width="stretch")

    st.markdown("##### 5. Fluxo de caixa livre e DCF")
    proj_calc = [calc_proj(dados["PROJECAO"].get(a, {}), aliq) for a in anos_proj]
    tem_proj = any(dados["PROJECAO"].get(a) for a in anos_proj)
    bp_ant_bal = bp_hist.get(ano - 1) if dados["REALIZADO"].get(ano - 1) else None
    # capex e ΔNCG do balancete são acumulados desde o último balanço anual: anualiza com 12/meses
    fc_base = fcff_historico(dre_bal, bp_bal, bp_ant_bal, aliq, fator) if tem_bal else None
    if not tem_bal or not tem_proj:
        st.info("Para o DCF são necessários: balancete do ano corrente (aba Balanço e DRE) e a projeção de 3 anos.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        g = c1.number_input("Crescimento na perpetuidade g (%)", value=round(pi_br * 100, 2), step=0.1,
                            help="Nominal em R$. Padrão = inflação esperada (crescimento real zero).") / 100
        metodo_vt = c2.radio("Perpetuidade", ["Damodaran (reinvestimento = g/ROIC)", "Gordon (FCFF × (1+g))"])
        roic_igual = c3.checkbox("ROIC na perpetuidade = WACC", value=True, disabled=metodo_vt.startswith("Gordon"),
                                 help="Padrão Damodaran: sem retorno excedente na perpetuidade.")
        roic = None if roic_igual else c3.number_input("ROIC na perpetuidade (%)", value=round(w.wacc * 100 + 2, 2),
                                                       step=0.25, disabled=metodo_vt.startswith("Gordon")) / 100
        mid = c4.checkbox("Convenção de meio de período", value=True)
        incl = c4.checkbox(f"Incluir restante de {ano} ({12 - meses} meses)", value=meses < 12)
        c1, c2, c3 = st.columns(3)
        div_b = c1.number_input("Dívida bruta (balancete)", value=float(bp_bal["divida_bruta"]), step=1000.0)
        caixa = c2.number_input("Caixa e aplicações (balancete)", value=float(bp_bal["caixa_total"]), step=1000.0)
        ajustes = c3.number_input("Outros ajustes (+ ativos não operacionais, − contingências)", value=0.0, step=1000.0)

        fcff_base = fc_base["fcff"] if fc_base and fc_base["fcff"] is not None else \
            dre_bal["ebit"] * (1 - aliq)
        if not fc_base or fc_base["fcff"] is None:
            st.caption(f"Sem balanço de {ano - 1}: FCFF do ano corrente estimado como NOPAT (capex = D&A e ΔNCG = 0).")

        fluxo = pd.DataFrame({
            f"{ano} anualizado": [dre_bal["receita_liquida"], dre_bal["ebitda"], dre_bal["ebit"], dre_bal["ebit"] * (1 - aliq),
                                  dre_bal["depreciacao_amortizacao"], fc_base["capex"] if fc_base else None,
                                  fc_base["variacao_capital_giro"] if fc_base else None, fcff_base],
            **{str(a): [pp["receita_liquida"], pp["ebitda"], pp["ebit"], pp["nopat"], pp["depreciacao_amortizacao"],
                        pp["capex"], pp["variacao_capital_giro"], pp["fcff"]] for a, pp in zip(anos_proj, proj_calc)},
        }, index=["Receita líquida", "EBITDA", "EBIT", "NOPAT = EBIT × (1 − t)", "(+) D&A", "(−) Capex",
                  "(−) Δ capital de giro", "FCFF"])
        st.dataframe(fluxo.style.format(lambda v: "" if v is None or pd.isna(v) else f"{v:,.0f}".replace(",", ".")),
                     width="stretch")

        kw = dict(meses_base=meses, aliquota=aliq, mid_year=mid, incluir_restante=incl,
                  metodo_perpetuidade="gordon" if metodo_vt.startswith("Gordon") else "damodaran",
                  divida_bruta=div_b, caixa=caixa, ajustes=ajustes, ano_base=ano)
        try:
            res = dcf(fcff_base, proj_calc, w.wacc, g, roic_perpetuidade=roic, **kw)
        except ValueError as e:
            st.error(str(e))
            st.stop()
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Valor da firma (EV)", brl_mi(res.valor_firma), border=True)
        k2.metric("(−) Dívida líquida", brl_mi(div_b - caixa), border=True)
        k3.metric("Valor do equity", brl_mi(res.valor_equity), border=True)
        k4.metric("Perpetuidade no EV", f"{res.pct_terminal*100:.1f}%".replace(".", ","), border=True)
        if res.pct_terminal > 0.85:
            st.warning("Mais de 85% do valor vem da perpetuidade: revise g, ROIC e a projeção.")
        rf_brl = (1 + w.rf_usd) * (1 + pi_br) / (1 + pi_us) - 1
        if g > rf_brl:
            st.warning(f"g acima da taxa livre de risco nominal em R$ ({pct(rf_brl)}): Damodaran recomenda g ≤ Rf.")

        c1, c2 = st.columns([1.3, 1])
        with c1:
            d = res.fluxos.copy()
            d.loc[len(d)] = {"Período": "Valor terminal", "FCFF": res.valor_terminal,
                             "Tempo (anos)": d["Tempo (anos)"].max() + (0.5 if mid else 0),
                             "Fator de desconto": res.vp_valor_terminal / res.valor_terminal if res.valor_terminal else None,
                             "Valor presente": res.vp_valor_terminal}
            st.dataframe(d.style.format({"FCFF": lambda v: f"{v:,.0f}".replace(",", "."),
                                         "Valor presente": lambda v: f"{v:,.0f}".replace(",", "."),
                                         "Tempo (anos)": "{:.2f}", "Fator de desconto": "{:.4f}"}),
                         hide_index=True, width="stretch")
        with c2:
            fig = go.Figure(go.Waterfall(
                x=["VP dos fluxos", "VP perpetuidade", "(−) Dívida", "(+) Caixa", "Ajustes", "Equity"],
                measure=["relative", "relative", "relative", "relative", "relative", "total"],
                y=[res.valor_presente_fluxos, res.vp_valor_terminal, -div_b, caixa, ajustes, 0],
                connector=dict(line=dict(color="#cccccc")),
                increasing=dict(marker=dict(color=ui.PALETA[0])), decreasing=dict(marker=dict(color=ui.PALETA[1])),
                totals=dict(marker=dict(color=ui.PALETA[2])),
                hovertemplate="%{x}<br>R$ %{y:,.0f}<extra></extra>"))
            fig.update_layout(height=320, title="Da firma ao equity", showlegend=False)
            st.plotly_chart(fig, width="stretch")

        st.markdown("**Sensibilidade do valor do equity (R$ mi)**")
        sens = sensibilidade(lambda ww, gg: dcf(fcff_base, proj_calc, ww, gg, roic_perpetuidade=roic,
                                                **kw).valor_equity, w.wacc, g)
        st.dataframe((sens / 1e6).style.format(lambda v: "—" if v is None or pd.isna(v) else f"{v:,.1f}".replace(".", ",")),
                     width="stretch")

        if editor:
            c1, c2, _ = st.columns([1, 1.4, 2])
            if c1.button("💾 Salvar valuation", type="primary"):
                params = {**p.__dict__, "g": g, "metodo_perpetuidade": kw["metodo_perpetuidade"], "roic": roic,
                          "mid_year": mid, "incluir_restante": incl, "meses_base": meses, "ano_base": ano,
                          "setor_damodaran": setor, "regiao_beta": regiao, "fonte_risco_pais": fonte_rp}
                resultado = {"valor_presente_fluxos": res.valor_presente_fluxos, "valor_terminal": res.valor_terminal,
                             "vp_valor_terminal": res.vp_valor_terminal, "divida_bruta": div_b, "caixa": caixa,
                             "ajustes": ajustes, "fluxos": res.fluxos.to_dict("records"),
                             "memoria_wacc": [(a, b) for a, b in w.memoria]}
                db.inserir("valuations", {"cnpj": cnpj, "data": datetime.now(), "usuario": usuario,
                                          "parametros": json.dumps(params, default=str, ensure_ascii=False),
                                          "resultado": json.dumps(resultado, default=str, ensure_ascii=False),
                                          "wacc": w.wacc, "valor_firma": res.valor_firma, "valor_equity": res.valor_equity})
                db.auditar(usuario, "salvar_valuation", f"{fmt_cnpj(cnpj)} equity {res.valor_equity:,.0f}")
                st.success("Valuation salvo.")
            socios = db.ler("participacoes", {"cnpj_investida": cnpj})
            if not socios.empty and c2.button("Aplicar às participações da família"):
                for s in socios.itertuples():
                    v = res.valor_equity * num(s.percentual) / 100
                    db.atualizar("participacoes", {"id": int(s.id)}, {
                        "valor_mercado": v, "metodo_valor": "DCF (Damodaran)", "data_ref": date.today(),
                        "observacoes": f"DCF {fmt_data(date.today())}: equity {brl(res.valor_equity)} × {num(s.percentual):.4f}% "
                                       f"(WACC {pct(w.wacc)}, g {pct(g)})"})
                db.auditar(usuario, "aplicar_dcf_participacoes", fmt_cnpj(cnpj))
                st.success(f"Valor aplicado a {len(socios)} participação(ões).")

        hist_v = db.ler("valuations", {"cnpj": cnpj}, ordem=["data"], colunas=["data", "usuario", "wacc", "valor_firma",
                                                                               "valor_equity"])
        if not hist_v.empty:
            with st.expander(f"Valuations salvos ({len(hist_v)})"):
                hv = hist_v.iloc[::-1].copy()
                hv["wacc"] = hv["wacc"] * 100
                ui.tabela_brl(hv.rename(columns={"data": "Data", "usuario": "Usuário", "wacc": "WACC",
                                                 "valor_firma": "Valor da firma", "valor_equity": "Valor do equity"}),
                              colunas_moeda=["Valor da firma", "Valor do equity"], colunas_pct=["WACC"])

# ---------------------------------------------------------------------------
with aba_ind:
    cols = {str(a): (dre_hist[a], bp_hist[a]) for a in anos_real if dados["REALIZADO"].get(a)}
    if tem_bal:
        cols[f"{ano} anualizado"] = (dre_bal, bp_bal)
    if not cols:
        st.info("Lance as demonstrações para ver os indicadores.")
    else:
        def r(a, b):
            return a / b if b else None
        ind = {
            "Crescimento da receita": [], "Margem bruta": [], "Margem EBITDA": [], "Margem EBIT": [],
            "Margem líquida": [], "Dívida líquida / EBITDA (x)": [], "Cobertura de juros EBIT/desp. fin. (x)": [],
            "Despesa financeira / dívida bruta": [], "ROE": [], "Liquidez corrente (x)": [], "Dívida bruta / PL (x)": [],
        }
        ant = None
        for nome_col, (dd, bb) in cols.items():
            rl = dd["receita_liquida"]
            ind["Crescimento da receita"].append(r(rl, ant) - 1 if ant else None)
            ind["Margem bruta"].append(r(dd["lucro_bruto"], rl))
            ind["Margem EBITDA"].append(r(dd["ebitda"], rl))
            ind["Margem EBIT"].append(r(dd["ebit"], rl))
            ind["Margem líquida"].append(r(dd["lucro_liquido"], rl))
            ind["Dívida líquida / EBITDA (x)"].append(r(bb["divida_liquida"], dd["ebitda"]))
            ind["Cobertura de juros EBIT/desp. fin. (x)"].append(r(dd["ebit"], dd["despesas_financeiras"]))
            ind["Despesa financeira / dívida bruta"].append(r(dd["despesas_financeiras"], bb["divida_bruta"]))
            ind["ROE"].append(r(dd["lucro_liquido"], bb["patrimonio_liquido"]))
            ind["Liquidez corrente (x)"].append(r(bb["ativo_circulante"], bb["passivo_circulante"]))
            ind["Dívida bruta / PL (x)"].append(r(bb["divida_bruta"], bb["patrimonio_liquido"]))
            ant = rl
        tab = pd.DataFrame(ind, index=list(cols)).T
        sty = tab.style.format(lambda v: "—" if v is None or pd.isna(v) else f"{v*100:.1f}%".replace(".", ","))
        sty = sty.format(lambda v: "—" if v is None or pd.isna(v) else f"{v:.2f}x".replace(".", ","),
                         subset=pd.IndexSlice[[i for i in tab.index if "(x)" in i], :])
        st.dataframe(sty, width="stretch")
        st.caption("Ano corrente anualizado: fluxos do balancete × 12/meses; saldos de balanço na data do balancete.")
