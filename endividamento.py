"""Endividamento do grupo: contratos por CPF e CNPJ, visão consolidada e outras obrigações."""
from datetime import date

import pandas as pd
import streamlit as st

from core import auth, db, mercado, ui
from core.utils import brl, fmt_doc, meses_entre, num, para_data, pct, vazio

gid = ui.exigir_grupo()
ui.cabecalho("Endividamento", f"{ui.nome_grupo(gid)} · contratos de dívida por CPF e CNPJ e demais obrigações")
usuario = st.session_state["usuario"]["username"]
editor = auth.pode_editar()

tit = db.titulares_do_grupo(gid)
if tit.empty:
    st.info("Cadastre pessoas e empresas do grupo.")
    st.stop()
docs = tit["doc"].tolist()
rotulo = dict(zip(tit["doc"], tit["rotulo"]))
doc_por_rotulo = {v: k for k, v in rotulo.items()}
nomes = dict(zip(tit["doc"], tit["nome"]))
tipos = dict(zip(tit["doc"], tit["tipo"]))

MODALIDADES = ["", "Capital de giro", "Financiamento imobiliário", "Financiamento de veículo", "Crédito rural",
               "BNDES / repasse", "Debêntures", "CCB", "Nota comercial", "Leasing", "Empréstimo pessoal",
               "Consignado", "Cheque especial / conta garantida", "Cartão de crédito", "ACC/ACE", "Mútuo",
               "Parcelamento tributário", "Fiança bancária", "Outro"]
INDEXADORES = ["", "Pré", "CDI", "% CDI", "IPCA", "Selic", "TR", "TJLP / TLP", "IGP-M", "USD", "EUR", "Outro"]
STATUS = ["", "Adimplente", "Em atraso", "Renegociado", "Em execução", "Liquidado"]
PERIODICIDADE = ["", "Mensal", "Trimestral", "Semestral", "Anual", "Bullet (no vencimento)"]
AMORTIZACAO = ["", "SAC", "Price", "Bullet", "Americano (juros periódicos)", "Livre"]

COLS = ["devedor", "credor", "modalidade", "numero_contrato", "data_contratacao", "vencimento_final", "valor_original",
        "saldo_devedor", "indexador", "taxa_aa", "periodicidade", "sistema_amortizacao", "carencia_meses",
        "parcelas_totais", "parcelas_restantes", "valor_parcela", "garantias", "avalistas", "covenants",
        "despesa_financeira_12m", "data_ref", "status", "observacoes"]
NUM = ["valor_original", "saldo_devedor", "taxa_aa", "carencia_meses", "parcelas_totais", "parcelas_restantes",
       "valor_parcela", "despesa_financeira_12m"]

dv = db.ler("dividas", {"devedor_doc": docs}, ordem=["devedor_doc", "vencimento_final"])
if dv.empty:
    base = pd.DataFrame({c: pd.Series(dtype="float64" if c in NUM else "object") for c in COLS})
else:
    base = dv.assign(devedor=dv["devedor_doc"].map(rotulo))[COLS]

aba_contr, aba_cons, aba_obr = st.tabs(["Contratos (linhas e colunas)", "Visão consolidada", "Outras obrigações"])

with aba_contr:
    st.caption("Uma linha por contrato. Taxa: para Pré, a taxa total a.a.; para CDI/IPCA, o spread a.a. "
               "(ex.: CDI + 2,5 → 2,5); para % CDI, o percentual (ex.: 115).")
    cfg = {
        "devedor": st.column_config.SelectboxColumn("Devedor (CPF/CNPJ)", options=list(rotulo.values()), required=True,
                                                    width="large"),
        "credor": st.column_config.TextColumn("Credor", required=True),
        "modalidade": st.column_config.SelectboxColumn("Modalidade", options=MODALIDADES),
        "numero_contrato": st.column_config.TextColumn("Nº contrato"),
        "data_contratacao": st.column_config.DateColumn("Contratação", format="DD/MM/YYYY"),
        "vencimento_final": st.column_config.DateColumn("Vencimento final", format="DD/MM/YYYY"),
        "valor_original": st.column_config.NumberColumn("Valor original", format="localized"),
        "saldo_devedor": st.column_config.NumberColumn("Saldo devedor", format="localized"),
        "indexador": st.column_config.SelectboxColumn("Indexador", options=INDEXADORES),
        "taxa_aa": st.column_config.NumberColumn("Taxa/spread % a.a.", format="%.2f"),
        "periodicidade": st.column_config.SelectboxColumn("Pagamento", options=PERIODICIDADE),
        "sistema_amortizacao": st.column_config.SelectboxColumn("Amortização", options=AMORTIZACAO),
        "carencia_meses": st.column_config.NumberColumn("Carência (meses)", format="%d"),
        "parcelas_totais": st.column_config.NumberColumn("Parcelas totais", format="%d"),
        "parcelas_restantes": st.column_config.NumberColumn("Parcelas restantes", format="%d"),
        "valor_parcela": st.column_config.NumberColumn("Valor da parcela", format="localized"),
        "garantias": st.column_config.TextColumn("Garantias"),
        "avalistas": st.column_config.TextColumn("Avalistas / fiadores"),
        "covenants": st.column_config.TextColumn("Covenants"),
        "despesa_financeira_12m": st.column_config.NumberColumn("Juros pagos 12m", format="localized"),
        "data_ref": st.column_config.DateColumn("Data do saldo", format="DD/MM/YYYY"),
        "status": st.column_config.SelectboxColumn("Status", options=STATUS),
        "observacoes": st.column_config.TextColumn("Observações"),
    }
    ed = ui.editor_salvar(base, "ed_dividas", num_rows="dynamic", column_config=cfg, column_order=COLS)
    if editor and st.button("💾 Salvar contratos", type="primary"):
        linhas, erros = [], []
        for ln in ed.to_dict("records"):
            if vazio(ln.get("devedor")) and vazio(ln.get("credor")):
                continue
            d = doc_por_rotulo.get(ln.get("devedor"))
            if not d:
                erros.append(f"Escolha o devedor do contrato com {ln.get('credor')}.")
                continue
            ln["devedor_doc"], ln["devedor_tipo"] = d, tipos[d]
            if vazio(ln.get("data_ref")):
                ln["data_ref"] = date.today()
            linhas.append(ln)
        if erros:
            st.error(" ".join(erros))
        else:
            n = db.substituir_escopo("dividas", {"devedor_doc": docs}, linhas)
            db.auditar(usuario, "salvar_dividas", f"grupo {gid}: {n} contratos")
            ui.avisar(f"{n} contrato(s) salvos.")
            st.rerun()
    if not dv.empty:
        st.markdown("##### Contratos (documentos)")
        c1, _ = st.columns([2, 1])
        doc_sel = c1.selectbox("Anexar contrato de", sorted(set(dv["devedor_doc"])), format_func=lambda d: rotulo.get(d, d))
        ui.anexos(doc_sel, tipos[doc_sel], "DIVIDA", None, ["Contrato / CCB", "Aditivo", "Extrato de saldo devedor",
                                                             "Garantia", "Outros"], chave=f"anx_div_{doc_sel}")

with aba_cons:
    ativos = dv[~dv["status"].fillna("").isin(["Liquidado"])].copy() if not dv.empty else dv
    if ativos.empty:
        st.info("Sem contratos ativos.")
    else:
        cdi = mercado.valor("cdi", 0.11)
        ipca = mercado.valor("inflacao_brasil", 0.04)
        bases = {"CDI": cdi, "% CDI": cdi, "Selic": cdi, "IPCA": ipca, "IGP-M": ipca, "Pré": 0.0, "TR": 0.0}
        hoje = date.today()

        def taxa_total(r):
            idx = r["indexador"] or "Pré"
            s = num(r["taxa_aa"]) / 100
            if idx == "% CDI":
                return cdi * s
            b = bases.get(idx)
            if b is None:
                return None
            return (1 + b) * (1 + s) - 1 if b else s

        ativos["Taxa efetiva estimada"] = ativos.apply(taxa_total, axis=1)
        ativos["Prazo remanescente (meses)"] = ativos["vencimento_final"].map(
            lambda d: meses_entre(hoje, para_data(d)) if para_data(d) else None)
        ativos["Custo anual estimado"] = ativos["saldo_devedor"].fillna(0) * ativos["Taxa efetiva estimada"].fillna(0)
        total = ativos["saldo_devedor"].fillna(0).sum()
        pesos = ativos["saldo_devedor"].fillna(0)
        tx_media = (ativos["Taxa efetiva estimada"].fillna(0) * pesos).sum() / total if total else None
        prazo_medio = (ativos["Prazo remanescente (meses)"].fillna(0) * pesos).sum() / total if total else None
        cp = ativos[ativos["vencimento_final"].map(lambda d: para_data(d) is not None and meses_entre(hoje, para_data(d)) <= 12)]
        k1, k2, k3, k4, k5 = st.columns(5)
        ui.kpi(k1, "Dívida total do grupo", total)
        ui.kpi(k2, "Vencendo em até 12 meses", cp["saldo_devedor"].fillna(0).sum(), "Contratos com vencimento final em até 12 meses")
        k3.metric("Taxa média ponderada", pct(tx_media), border=True,
                  help=f"Estimada com CDI {pct(cdi)} e IPCA {pct(ipca)} (dados de mercado capturados).")
        k4.metric("Prazo médio remanescente", f"{prazo_medio:.0f} meses" if prazo_medio else "—", border=True)
        ui.kpi(k5, "Custo anual estimado", ativos["Custo anual estimado"].sum())
        atraso = ativos[ativos["status"].isin(["Em atraso", "Em execução"])]
        if not atraso.empty:
            st.error(f"⚠️ {len(atraso)} contrato(s) em atraso/execução: {brl(atraso['saldo_devedor'].sum())}")

        g1, g2 = st.columns(2)
        por_dev = ativos.groupby("devedor_doc")["saldo_devedor"].sum().reset_index()
        por_dev["Devedor"] = por_dev["devedor_doc"].map(nomes)
        g1.plotly_chart(ui.fig_barras(por_dev.sort_values("saldo_devedor", ascending=False), "Devedor", "saldo_devedor",
                                      "Por devedor (CPF/CNPJ)", horizontal=True), width="stretch")
        por_idx = ativos.groupby(ativos["indexador"].fillna("Não informado"))["saldo_devedor"].sum().reset_index()
        g2.plotly_chart(ui.fig_rosca(por_idx["indexador"], por_idx["saldo_devedor"], "Por indexador"), width="stretch")
        g3, g4 = st.columns(2)
        por_cred = ativos.groupby(ativos["credor"].fillna("Não informado"))["saldo_devedor"].sum().reset_index()
        g3.plotly_chart(ui.fig_barras(por_cred.sort_values("saldo_devedor", ascending=False).head(10), "credor",
                                      "saldo_devedor", "Por credor", horizontal=True, cor=ui.PALETA[1]), width="stretch")
        venc = ativos.copy()
        venc["Ano"] = venc["vencimento_final"].map(lambda d: str(para_data(d).year) if para_data(d) else "Sem data")
        por_ano = venc.groupby("Ano")["saldo_devedor"].sum().reset_index().sort_values("Ano")
        g4.plotly_chart(ui.fig_barras(por_ano, "Ano", "saldo_devedor", "Saldo por ano de vencimento final",
                                      cor=ui.PALETA[2]), width="stretch")

        st.markdown("##### Por CPF e por CNPJ")
        resumo = ativos.groupby("devedor_doc").agg(
            Contratos=("credor", "count"), Saldo=("saldo_devedor", "sum"),
            Parcelas_mes=("valor_parcela", "sum"), Custo_anual=("Custo anual estimado", "sum")).reset_index()
        resumo.insert(0, "Devedor", resumo["devedor_doc"].map(nomes))
        resumo["CPF/CNPJ"] = resumo["devedor_doc"].map(fmt_doc)
        resumo["% do total"] = resumo["Saldo"] / total * 100 if total else 0
        resumo = resumo.drop(columns="devedor_doc").rename(columns={"Parcelas_mes": "Parcelas (soma)",
                                                                    "Custo_anual": "Custo anual estimado"})
        ui.tabela_brl(resumo, colunas_moeda=["Saldo", "Parcelas (soma)", "Custo anual estimado"], colunas_pct=["% do total"])

        st.markdown("##### Detalhamento dos contratos")
        det = ativos.assign(Devedor=ativos["devedor_doc"].map(nomes), **{"CPF/CNPJ": ativos["devedor_doc"].map(fmt_doc)})
        det["Taxa efetiva estimada"] = det["Taxa efetiva estimada"] * 100
        det = det[["Devedor", "CPF/CNPJ", "credor", "modalidade", "numero_contrato", "data_contratacao", "vencimento_final",
                   "Prazo remanescente (meses)", "valor_original", "saldo_devedor", "indexador", "taxa_aa",
                   "Taxa efetiva estimada", "sistema_amortizacao", "parcelas_restantes", "valor_parcela", "garantias",
                   "avalistas", "covenants", "status"]].rename(columns={
            "credor": "Credor", "modalidade": "Modalidade", "numero_contrato": "Contrato", "data_contratacao": "Contratação",
            "vencimento_final": "Vencimento", "valor_original": "Valor original", "saldo_devedor": "Saldo devedor",
            "indexador": "Indexador", "taxa_aa": "Taxa/spread % a.a.", "sistema_amortizacao": "Amortização",
            "parcelas_restantes": "Parcelas restantes", "valor_parcela": "Parcela", "garantias": "Garantias",
            "avalistas": "Avalistas", "covenants": "Covenants", "status": "Status"})
        ui.tabela_brl(det, colunas_moeda=["Valor original", "Saldo devedor", "Parcela"],
                      colunas_pct=["Taxa efetiva estimada"], colunas_data=["Contratação", "Vencimento"])
        st.download_button("Baixar contratos (CSV)", det.to_csv(index=False, sep=";").encode("utf-8-sig"),
                           file_name="endividamento.csv", mime="text/csv")

with aba_obr:
    st.caption("Tributos, parcelamentos, obrigações trabalhistas, condominiais e outras, por CPF/CNPJ.")
    ob = db.ler("obrigacoes", {"doc": docs}, ordem=["vencimento"])
    COLS_O = ["titular", "tipo", "descricao", "credor", "valor", "vencimento", "recorrencia", "status", "observacoes"]
    if ob.empty:
        base_o = pd.DataFrame({c: pd.Series(dtype="float64" if c == "valor" else "object") for c in COLS_O})
    else:
        base_o = ob.assign(titular=ob["doc"].map(rotulo))[COLS_O]
    ed_o = ui.editor_salvar(base_o, "ed_obrig", num_rows="dynamic", column_order=COLS_O, column_config={
        "titular": st.column_config.SelectboxColumn("CPF/CNPJ", options=list(rotulo.values()), required=True, width="large"),
        "tipo": st.column_config.SelectboxColumn("Tipo", options=["Tributária", "Parcelamento fiscal", "Trabalhista",
                                                                  "Previdenciária", "Condominial", "Societária",
                                                                  "Contratual", "Outra"]),
        "descricao": st.column_config.TextColumn("Descrição", width="large"),
        "credor": st.column_config.TextColumn("Credor / órgão"),
        "valor": st.column_config.NumberColumn("Valor", format="localized"),
        "vencimento": st.column_config.DateColumn("Vencimento", format="DD/MM/YYYY"),
        "recorrencia": st.column_config.SelectboxColumn("Recorrência", options=["Única", "Mensal", "Trimestral", "Anual"]),
        "status": st.column_config.SelectboxColumn("Status", options=["Em aberto", "Em atraso", "Parcelado", "Pago",
                                                                      "Contestado"]),
        "observacoes": st.column_config.TextColumn("Observações"),
    })
    if editor and st.button("💾 Salvar obrigações", type="primary"):
        linhas = []
        for ln in ed_o.to_dict("records"):
            d = doc_por_rotulo.get(ln.get("titular"))
            if not d:
                continue
            ln["doc"], ln["tipo_doc"] = d, tipos[d]
            linhas.append(ln)
        n = db.substituir_escopo("obrigacoes", {"doc": docs}, linhas)
        db.auditar(usuario, "salvar_obrigacoes", f"grupo {gid}: {n}")
        ui.avisar(f"{n} obrigação(ões) salvas.")
        st.rerun()
    if not ob.empty:
        abertas = ob[~ob["status"].fillna("").isin(["Pago"])]
        st.metric("Obrigações em aberto", brl(abertas["valor"].sum()), border=True)
