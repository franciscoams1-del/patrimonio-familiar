"""Acompanhamento das aplicações financeiras (renda fixa, renda variável e demais ativos líquidos)."""
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import db, ui
from core.utils import brl, brl_mi, fmt_doc, mes_ano

gid = ui.exigir_grupo()
ui.cabecalho("Aplicações financeiras", f"{ui.nome_grupo(gid)} · renda fixa, renda variável e outros ativos líquidos por CPF e CNPJ")

tit = db.titulares_do_grupo(gid)
if tit.empty:
    st.info("Cadastre pessoas e empresas do grupo.")
    st.stop()
nomes = dict(zip(tit["doc"], tit["nome"]))
tipos = dict(zip(tit["doc"], tit["tipo"]))
todas = db.ler("posicoes", {"titular_doc": tit["doc"].tolist()})
if todas.empty:
    st.info("Nenhuma posição lançada. Use **Ativos e participações → Posições mensais** ou importe o relatório da corretora.")
    st.stop()
todas["data_ref"] = pd.to_datetime(todas["data_ref"]).dt.date
todas["valor"] = todas["valor_liquido"].fillna(todas["valor_bruto"]).fillna(0.0)
todas["Titular"] = todas["titular_doc"].map(nomes)
todas["Tipo"] = todas["titular_doc"].map(tipos)

meses = sorted(todas["data_ref"].unique(), reverse=True)
c1, c2, c3 = st.columns([1, 2, 1.2])
ref = c1.selectbox("Fechamento", meses, format_func=mes_ano)
filtro_tit = c2.multiselect("Titulares", tit["doc"].tolist(), format_func=lambda d: f"{nomes[d]} ({fmt_doc(d)})",
                            placeholder="Todos")
filtro_tipo = c3.segmented_control("Visão", ["Todos", "PF", "PJ"], default="Todos")

pos = todas[todas["data_ref"] == ref].copy()
if filtro_tit:
    pos = pos[pos["titular_doc"].isin(filtro_tit)]
if filtro_tipo in ("PF", "PJ"):
    pos = pos[pos["Tipo"] == filtro_tipo]

if pos.empty:
    st.warning("Sem posições para os filtros escolhidos neste mês.")
    st.stop()

# mês anterior para variação
anteriores = [m for m in meses if m < ref]
ant = todas[todas["data_ref"] == anteriores[0]] if anteriores else pd.DataFrame()
if not ant.empty:
    if filtro_tit:
        ant = ant[ant["titular_doc"].isin(filtro_tit)]
    if filtro_tipo in ("PF", "PJ"):
        ant = ant[ant["Tipo"] == filtro_tipo]

total = pos["valor"].sum()
total_ant = ant["valor"].sum() if not ant.empty else None
rf = pos.loc[pos["classe"] == "Renda fixa", "valor"].sum()
rv = pos.loc[pos["classe"] == "Renda variável", "valor"].sum()
liq_d1 = pos.loc[pos["liquidez_dias"].fillna(9999) <= 1, "valor"].sum()

k1, k2, k3, k4 = st.columns(4)
ui.kpi(k1, "Total aplicado (líquido)", total,
       delta=f"{brl_mi(total - total_ant)} vs {mes_ano(anteriores[0])}" if total_ant is not None else None)
ui.kpi(k2, "Renda fixa", rf, delta=f"{rf/total*100:.1f}% do total".replace(".", ",") if total else None, )
ui.kpi(k3, "Renda variável", rv, delta=f"{rv/total*100:.1f}% do total".replace(".", ",") if total else None)
ui.kpi(k4, "Liquidez até D+1", liq_d1, ajuda="Ativos com liquidez em até 1 dia útil (campo Liquidez D+).")

g1, g2 = st.columns(2)
cl = pos.groupby("classe")["valor"].sum().sort_values(ascending=False).reset_index()
g1.plotly_chart(ui.fig_rosca(cl["classe"], cl["valor"], "Por classe"), width="stretch")
inst = pos.groupby(pos["instituicao"].fillna("Não informada"))["valor"].sum().sort_values(ascending=False).reset_index()
inst.columns = ["Instituição", "valor"]
g2.plotly_chart(ui.fig_barras(inst.head(10), "Instituição", "valor", "Por instituição (concentração)", horizontal=True),
                width="stretch")

g3, g4 = st.columns(2)
with g3:
    rfd = pos[(pos["classe"] == "Renda fixa") & pos["vencimento"].notna()].copy()
    if rfd.empty:
        st.caption("Sem vencimentos de renda fixa informados.")
    else:
        rfd["Ano"] = pd.to_datetime(rfd["vencimento"]).dt.year.astype(str)
        esc = rfd.groupby("Ano")["valor"].sum().reset_index()
        st.plotly_chart(ui.fig_barras(esc, "Ano", "valor", "Renda fixa – escada de vencimentos", cor=ui.PALETA[2]),
                        width="stretch")
with g4:
    idx = pos[pos["classe"] == "Renda fixa"].groupby(pos["indexador"].fillna("Não informado"))["valor"].sum().reset_index()
    idx.columns = ["Indexador", "valor"]
    if idx.empty:
        st.caption("Sem renda fixa no mês.")
    else:
        st.plotly_chart(ui.fig_rosca(idx["Indexador"], idx["valor"], "Renda fixa por indexador"), width="stretch")

st.markdown("##### Evolução mensal por classe")
evo = todas.copy()
if filtro_tit:
    evo = evo[evo["titular_doc"].isin(filtro_tit)]
if filtro_tipo in ("PF", "PJ"):
    evo = evo[evo["Tipo"] == filtro_tipo]
piv = evo.pivot_table(index="data_ref", columns="classe", values="valor", aggfunc="sum").fillna(0).sort_index()
if len(piv) >= 2:
    fig = go.Figure()
    for i, col in enumerate(piv.columns):
        fig.add_trace(go.Bar(x=[mes_ano(d) for d in piv.index], y=piv[col], name=col,
                             marker=dict(color=ui.PALETA[i % len(ui.PALETA)], line=dict(color="white", width=1)),
                             hovertemplate=f"{col}<br>%{{x}}<br>R$ %{{y:,.2f}}<extra></extra>"))
    fig.update_layout(barmode="stack", height=360, legend=dict(orientation="h", y=-0.15), bargap=0.35)
    st.plotly_chart(fig, width="stretch")
else:
    st.caption("A evolução aparece quando houver pelo menos dois fechamentos mensais.")

st.markdown("##### Posições detalhadas")
tab = pos[["Titular", "classe", "subclasse", "ativo", "codigo", "emissor", "instituicao", "indexador", "taxa",
           "quantidade", "preco_unitario", "valor_bruto", "ir_previsto", "valor_liquido", "vencimento",
           "liquidez_dias"]].rename(columns={
    "classe": "Classe", "subclasse": "Subclasse", "ativo": "Ativo", "codigo": "Código", "emissor": "Emissor",
    "instituicao": "Instituição", "indexador": "Indexador", "taxa": "Taxa", "quantidade": "Quantidade",
    "preco_unitario": "Preço", "valor_bruto": "Valor bruto", "ir_previsto": "IR previsto",
    "valor_liquido": "Valor líquido", "vencimento": "Vencimento", "liquidez_dias": "Liquidez (D+)"})
ui.tabela_brl(tab.sort_values(["Titular", "Classe", "Valor bruto"], ascending=[True, True, False]),
              colunas_moeda=["Valor bruto", "IR previsto", "Valor líquido"], colunas_data=["Vencimento"])

hoje = date.today()
proximos = pos[pos["vencimento"].notna()].copy()
proximos = proximos[pd.to_datetime(proximos["vencimento"]).dt.date.between(hoje, hoje + timedelta(days=90))]
if not proximos.empty:
    st.info("Vencimentos nos próximos 90 dias: " + "; ".join(
        f"{r.ativo} ({r.Titular}) {brl(r.valor)}" for r in proximos.itertuples()))
st.download_button("Baixar posições (CSV)", tab.to_csv(index=False, sep=";").encode("utf-8-sig"),
                   file_name=f"aplicacoes_{ref}.csv", mime="text/csv")
