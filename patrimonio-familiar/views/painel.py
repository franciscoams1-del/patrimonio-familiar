"""Painel da família: membros, vínculos, empresas e visão geral do patrimônio."""
from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import db, familia, relatorio, ui
from core.utils import brl_mi, fim_mes_anterior, fmt_cnpj, fmt_doc, mes_ano, num

gid = ui.exigir_grupo()
ref = fim_mes_anterior(date.today())
ui.cabecalho(f"Painel da família — {ui.nome_grupo(gid)}",
             f"Membros, vínculos, empresas e posição consolidada de {mes_ano(ref)}")
c = relatorio.consolidar(gid, ref)
r = c["resumo"]
hist = db.ler("fechamentos", {"grupo_id": gid}, ordem=["data_ref"])

delta = None
if len(hist) >= 2:
    dif = hist["patrimonio_liquido"].iloc[-1] - hist["patrimonio_liquido"].iloc[-2]
    delta = f"{brl_mi(dif)} vs mês anterior"

k1, k2, k3, k4, k5 = st.columns(5)
ui.kpi(k1, "Patrimônio líquido", r["patrimonio_liquido"],
       "Soma das pessoas físicas: aplicações + imóveis + participações − dívidas − obrigações − contingências prováveis.",
       delta=delta)
ui.kpi(k2, "Aplicações financeiras", r["aplicacoes"])
ui.kpi(k3, "Imóveis", r["imoveis"])
ui.kpi(k4, "Participações societárias", r["participacoes"])
ui.kpi(k5, "Dívidas do grupo (PF + PJ)", r["dividas_grupo"])

alertas = []
if r["negativados"]:
    alertas.append(f"🔴 {r['negativados']} CPF/CNPJ negativado(s) na última consulta de crédito")
if r["processos_passivo_qtd"]:
    alertas.append(f"⚖️ {r['processos_passivo_qtd']} processo(s) no polo passivo — {brl_mi(r['processos_passivo_valor'])} em valor de causa")
if r["pendencias_conformidade"]:
    alertas.append(f"🏗️ {r['pendencias_conformidade']} pendência(s) de conformidade em imóveis")
if r["posicoes_defasadas"]:
    alertas.append("📅 Posição financeira desatualizada: " + ", ".join(r["posicoes_defasadas"]))
if alertas:
    with st.container(border=True):
        st.markdown("**Pontos de atenção**  \n" + "  \n".join(alertas))

st.markdown("### Membros da família")
membros = familia.tabela_membros(gid)
if membros.empty:
    st.info("Nenhum membro cadastrado. Use **Pessoas físicas (CPF)** para começar.")
else:
    col_arv, col_tab = st.columns([1.1, 1.4])
    with col_arv:
        dot = familia.arvore_dot(gid)
        if dot:
            st.graphviz_chart(dot, width="stretch")
    with col_tab:
        vis = membros[["Nome", "CPF", "Idade", "Profissão", "Estado civil", "Regime de bens", "Cônjuge",
                       "Filhos", "Nacionalidade"]]
        st.dataframe(vis, hide_index=True, width="stretch", height=min(420, 38 + 35 * len(vis)))
    pt = c["por_titular"]
    if not pt.empty:
        pfs = pt[pt["Tipo"] == "PF"][["Titular", "Aplicações", "Imóveis", "Participações", "Dívidas",
                                      "Patrimônio líquido"]]
        st.markdown("##### Patrimônio por membro")
        ui.tabela_brl(pfs, colunas_moeda=["Aplicações", "Imóveis", "Participações", "Dívidas", "Patrimônio líquido"])

st.markdown("### Empresas do grupo")
pj = db.ler("pessoas_juridicas", {"grupo_id": gid}, ordem=["razao_social"])
if pj.empty:
    st.caption("Nenhuma empresa cadastrada.")
else:
    pa = c["participacoes"]
    mapa = c["nomes"]
    linhas = []
    for _, e in pj.iterrows():
        socios = pa[pa["cnpj_investida"] == e["cnpj"]] if not pa.empty else pd.DataFrame()
        linhas.append({
            "Empresa": e["razao_social"], "CNPJ": fmt_cnpj(e["cnpj"]), "Situação": e["situacao"] or "—",
            "Atividade": e["cnae_descricao"] or "—",
            "Sócios da família": ", ".join(f"{mapa.get(s.titular_doc, fmt_doc(s.titular_doc))} {num(s.percentual):.1f}%"
                                           for s in socios.itertuples()) or "—",
            "Valor das participações": float(socios["valor"].sum()) if not socios.empty else None,
        })
    ui.tabela_brl(pd.DataFrame(linhas), colunas_moeda=["Valor das participações"])

st.markdown("### Composição e evolução")
g1, g2 = st.columns(2)
with g1:
    comp = pd.DataFrame({"Classe": ["Aplicações", "Imóveis", "Participações"],
                         "Valor": [r["aplicacoes"], r["imoveis"], r["participacoes"]]})
    comp = comp[comp["Valor"] > 0]
    if comp.empty:
        st.caption("Sem ativos lançados.")
    else:
        st.plotly_chart(ui.fig_rosca(comp["Classe"], comp["Valor"], "Ativos das pessoas físicas"), width="stretch")
with g2:
    if hist.empty:
        st.caption("A evolução aparece depois do primeiro fechamento mensal (Relatório mensal → Fechar mês).")
    else:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=hist["data_ref"].map(mes_ano), y=hist["patrimonio_liquido"], name="Patrimônio líquido",
                                 mode="lines+markers", line=dict(width=2, color=ui.PALETA[0]), marker=dict(size=8),
                                 hovertemplate="%{x}<br>R$ %{y:,.2f}<extra></extra>"))
        fig.add_trace(go.Scatter(x=hist["data_ref"].map(mes_ano), y=hist["dividas"], name="Dívidas (PF)",
                                 mode="lines+markers", line=dict(width=2, color=ui.PALETA[1]), marker=dict(size=8),
                                 hovertemplate="%{x}<br>R$ %{y:,.2f}<extra></extra>"))
        fig.update_layout(title="Evolução mensal", height=330, hovermode="x unified",
                          legend=dict(orientation="h", y=-0.15))
        st.plotly_chart(fig, width="stretch")
