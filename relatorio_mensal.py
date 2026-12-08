"""Relatório mensal de valor patrimonial, riscos e passivos do grupo econômico."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import auth, db, relatorio, ui
from core.utils import brl, brl_mi, fmt_doc, mes_ano, num, ultimos_fechamentos

gid = ui.exigir_grupo()
nome_g = ui.nome_grupo(gid)
ui.cabecalho("Relatório mensal", f"{nome_g} · patrimônio, riscos e passivos mês a mês")
usuario = st.session_state["usuario"]["username"]

hist = db.ler("fechamentos", {"grupo_id": gid}, ordem=["data_ref"])
meses = ultimos_fechamentos(24)
fechados = set(hist["data_ref"]) if not hist.empty else set()
c1, c2 = st.columns([1, 3])
ref = c1.selectbox("Mês de referência", meses, format_func=lambda d: f"{mes_ano(d)}{' ✓ fechado' if d in fechados else ''}")

c = relatorio.consolidar(gid, ref)
r = c["resumo"]
anterior = hist[hist["data_ref"] < ref].tail(1) if not hist.empty else pd.DataFrame()


def delta(campo):
    if anterior.empty:
        return None
    dif = r[campo] - num(anterior[campo].iloc[0])
    return f"{brl_mi(dif)} vs {mes_ano(anterior['data_ref'].iloc[0])}"


st.markdown("### Patrimônio da família")
k1, k2, k3, k4 = st.columns(4)
ui.kpi(k1, "Patrimônio líquido", r["patrimonio_liquido"], delta=delta("patrimonio_liquido"),
       ajuda="Pessoas físicas: aplicações + imóveis + participações − dívidas − obrigações − contingências prováveis")
ui.kpi(k2, "Total de ativos", r["total_ativos"], delta=delta("total_ativos"))
ui.kpi(k3, "Dívidas e obrigações (PF)", r["dividas"] + r["obrigacoes"])
ui.kpi(k4, "Contingências prováveis (PF)", r["contingencias"])

graficos = []
g1, g2 = st.columns(2)
comp = pd.DataFrame({"Classe": ["Aplicações financeiras", "Imóveis", "Participações societárias"],
                     "Valor": [r["aplicacoes"], r["imoveis"], r["participacoes"]]})
comp = comp[comp["Valor"] > 0]
if not comp.empty:
    f1 = ui.fig_rosca(comp["Classe"], comp["Valor"], "Composição dos ativos")
    g1.plotly_chart(f1, width="stretch")
    graficos.append("<h2>Composição dos ativos</h2>" + f1.to_html(include_plotlyjs="cdn", full_html=False))
if not hist.empty:
    h = hist.copy()
    if ref not in fechados:
        h = pd.concat([h, pd.DataFrame([{"data_ref": ref, "patrimonio_liquido": r["patrimonio_liquido"],
                                         "total_ativos": r["total_ativos"], "dividas": r["dividas"]}])])
    h = h.sort_values("data_ref")
    f2 = go.Figure()
    for i, (col, nome) in enumerate([("total_ativos", "Ativos"), ("patrimonio_liquido", "Patrimônio líquido"),
                                     ("dividas", "Dívidas")]):
        f2.add_trace(go.Scatter(x=h["data_ref"].map(mes_ano), y=h[col], name=nome, mode="lines+markers",
                                line=dict(width=2, color=ui.PALETA[i]), marker=dict(size=8),
                                hovertemplate=f"{nome}<br>%{{x}}<br>R$ %{{y:,.2f}}<extra></extra>"))
    f2.update_layout(title="Evolução mês a mês", height=330, hovermode="x unified", legend=dict(orientation="h", y=-0.2))
    g2.plotly_chart(f2, width="stretch")
    graficos.append("<h2>Evolução mês a mês</h2>" + f2.to_html(include_plotlyjs=False, full_html=False))
else:
    g2.info("Feche o mês para começar o histórico mês a mês.")

st.markdown("##### Por titular")
pt = c["por_titular"]
if not pt.empty:
    mostra = pt.assign(**{"CPF/CNPJ": pt["doc"].map(fmt_doc)}).drop(columns="doc")
    ui.tabela_brl(mostra[["Titular", "CPF/CNPJ", "Tipo", "Aplicações", "Imóveis", "Participações", "Total de ativos",
                          "Dívidas", "Obrigações", "Contingências prováveis", "Patrimônio líquido"]],
                  colunas_moeda=["Aplicações", "Imóveis", "Participações", "Total de ativos", "Dívidas", "Obrigações",
                                 "Contingências prováveis", "Patrimônio líquido"])
    st.caption("O patrimônio líquido da família soma as pessoas físicas. As linhas de empresas mostram os ativos e "
               "dívidas delas, que já estão refletidos no valor das participações.")

st.markdown("### Riscos e passivos do grupo econômico (PF + PJ)")
k1, k2, k3, k4, k5 = st.columns(5)
ui.kpi(k1, "Dívidas do grupo", r["dividas_grupo"])
ui.kpi(k2, "Obrigações em aberto", r["obrigacoes_grupo"])
k3.metric("Processos – polo passivo", f"{r['processos_passivo_qtd']} · {brl_mi(r['processos_passivo_valor'])}", border=True)
k4.metric("CPFs/CNPJs negativados", r["negativados"], border=True)
k5.metric("Pendências de conformidade", r["pendencias_conformidade"], border=True)

alertas = []
if r["negativados"]:
    alertas.append(f"🔴 {r['negativados']} CPF/CNPJ com negativação na última consulta.")
dv = c["dividas"]
if not dv.empty:
    atr = dv[dv["status"].isin(["Em atraso", "Em execução"])]
    if not atr.empty:
        alertas.append(f"🔴 {len(atr)} contrato(s) de dívida em atraso/execução: {brl(atr['saldo_devedor'].sum())}.")
pr = c["processos"]
if not pr.empty:
    nao_av = pr[(pr["polo"] == "PASSIVO") & (pr["prob_perda"].fillna("Não avaliado") == "Não avaliado")]
    if not nao_av.empty:
        alertas.append(f"⚖️ {len(nao_av)} processo(s) no polo passivo sem avaliação de probabilidade de perda.")
if r["pendencias_conformidade"]:
    alertas.append(f"🏗️ {r['pendencias_conformidade']} pendência(s)/vencimento(s) de conformidade em imóveis.")
if r["posicoes_defasadas"]:
    alertas.append("📅 Sem posição financeira do mês para: " + ", ".join(r["posicoes_defasadas"]) + ".")
if r["participacoes_sem_valor"]:
    alertas.append(f"🏢 {r['participacoes_sem_valor']} participação(ões) sem valor atribuído.")
im = c["imoveis"]
if not im.empty:
    sem_laudo = im[im["valor_laudo"].isna()]
    if not sem_laudo.empty:
        alertas.append(f"🏘️ {len(sem_laudo)} imóvel(is) sem laudo de mercado (usado valor contábil).")
with st.container(border=True):
    st.markdown("**Alertas do mês**  \n" + ("  \n".join(alertas) if alertas else "Nenhum alerta."))

t1, t2, t3 = st.tabs(["Endividamento", "Processos", "Crédito e conformidade"])
with t1:
    if dv.empty:
        st.caption("Sem dívidas ativas.")
    else:
        ui.tabela_brl(pd.DataFrame({"Devedor": dv["devedor_doc"].map(c["nomes"]), "Credor": dv["credor"],
                                    "Modalidade": dv["modalidade"], "Indexador": dv["indexador"],
                                    "Taxa % a.a.": dv["taxa_aa"], "Vencimento": dv["vencimento_final"],
                                    "Saldo devedor": dv["saldo_devedor"], "Status": dv["status"]}),
                      colunas_moeda=["Saldo devedor"], colunas_data=["Vencimento"])
with t2:
    if pr.empty:
        st.caption("Sem processos ativos.")
    else:
        ui.tabela_brl(pd.DataFrame({"Parte": pr["doc"].map(c["nomes"]), "Processo": pr["numero"],
                                    "Tribunal": pr["tribunal"], "Polo": pr["polo"], "Prob. de perda": pr["prob_perda"],
                                    "Valor da causa": pr["valor_causa"], "Contingência": pr["contingencia"],
                                    "Última movimentação": pr["data_ultima_mov"]}),
                      colunas_moeda=["Valor da causa", "Contingência"], colunas_data=["Última movimentação"])
with t3:
    sc = c["scores"]
    if not sc.empty:
        ui.tabela_brl(pd.DataFrame({"Nome": sc["doc"].map(c["nomes"]), "Score": sc["score"],
                                    "Negativado": sc["negativado"].map(lambda v: "Sim" if v else "Não"),
                                    "Pendências (R$)": sc["valor_pendencias"], "Consulta": sc["data_consulta"],
                                    "Fonte": sc["fonte"]}), colunas_moeda=["Pendências (R$)"], colunas_data=["Consulta"])
    cf = c["conformidade"]
    if not cf.empty:
        ui.tabela_brl(pd.DataFrame({"Proprietário": cf["titular_doc"].map(c["nomes"]), "Matrícula": cf["matricula"],
                                    "Órgão": cf["orgao"], "Status": cf["status"], "Validade": cf["validade"]}),
                      colunas_data=["Validade"])
    if sc.empty and cf.empty:
        st.caption("Sem registros.")

st.divider()
b1, b2, b3, _ = st.columns([1.2, 1.2, 1.2, 2])
if auth.pode_editar():
    if b1.button("🔒 Fechar mês (salvar posição)", type="primary",
                 help="Grava a fotografia do mês para o histórico. Pode ser refeito se os dados mudarem."):
        relatorio.fechar_mes(gid, ref, usuario)
        ui.avisar(f"{mes_ano(ref)} fechado.")
        st.rerun()
hist_atual = db.ler("fechamentos", {"grupo_id": gid}, ordem=["data_ref"])
hist_atual = hist_atual[hist_atual["data_ref"] <= ref] if not hist_atual.empty else hist_atual
html = relatorio.html_relatorio(c, nome_g, hist_atual, graficos)
b2.download_button("⬇️ Relatório (HTML para imprimir/PDF)", html.encode("utf-8"),
                   file_name=f"relatorio_patrimonial_{ref:%Y_%m}.html", mime="text/html")
b3.download_button("⬇️ Relatório (Excel)", relatorio.excel_relatorio(c, hist_atual),
                   file_name=f"relatorio_patrimonial_{ref:%Y_%m}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
st.caption("Para PDF: abra o HTML no navegador e use Imprimir → Salvar como PDF.")
