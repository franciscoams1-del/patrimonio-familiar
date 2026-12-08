"""Scores e pendências de crédito (Serasa) e processos judiciais (JusBrasil ou outro provedor) por CPF/CNPJ."""
import io
from datetime import date, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import auth, db, integracoes, ui
from core.utils import brl_mi, fmt_doc, num, so_digitos, vazio

gid = ui.exigir_grupo()
ui.cabecalho("Crédito e processos", f"{ui.nome_grupo(gid)} · score, negativações e processos judiciais de todos os CPFs e CNPJs")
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
api_proc = integracoes.config_api("processos_api")
api_cred = integracoes.config_api("credito_api")

aba_sc, aba_pr, aba_int = st.tabs(["Scores e pendências", "Processos judiciais", "Integrações"])

# ---------------------------------------------------------------------------
with aba_sc:
    sc = db.ler("scores", {"doc": docs}, ordem=["data_consulta", "id"])
    if not sc.empty:
        ult = sc.groupby("doc").tail(1)
        tab = pd.DataFrame({
            "Nome": ult["doc"].map(nomes), "CPF/CNPJ": ult["doc"].map(fmt_doc), "Score": ult["score"],
            "Faixa de risco": ult["faixa_risco"],
            "Negativado": ult["negativado"].map(lambda v: "🔴 Sim" if v else "🟢 Não"),
            "Pendências (qtd)": ult["qtd_pendencias"], "Pendências (R$)": ult["valor_pendencias"],
            "Protestos (qtd)": ult["protestos_qtd"], "Protestos (R$)": ult["protestos_valor"],
            "Consulta": ult["data_consulta"], "Fonte": ult["fonte"]})
        sem = [d for d in docs if d not in set(ult["doc"])]
        k1, k2, k3 = st.columns(3)
        k1.metric("CPFs/CNPJs negativados", int(ult["negativado"].fillna(False).astype(bool).sum()), border=True)
        ui.kpi(k2, "Pendências financeiras", ult["valor_pendencias"].fillna(0).sum())
        ui.kpi(k3, "Protestos", ult["protestos_valor"].fillna(0).sum())
        ui.tabela_brl(tab, colunas_moeda=["Pendências (R$)", "Protestos (R$)"], colunas_data=["Consulta"])
        if sem:
            st.caption("Sem consulta registrada: " + ", ".join(nomes[d] for d in sem))
        velhas = ult[ult["data_consulta"].map(lambda d: d is not None and (date.today() - d).days > 35)]
        if not velhas.empty:
            st.warning("Consultas com mais de 35 dias: " + ", ".join(velhas["doc"].map(nomes)))
        if len(sc) > len(ult):
            fig = go.Figure()
            for i, (d, g) in enumerate(sc.dropna(subset=["score"]).groupby("doc")):
                fig.add_trace(go.Scatter(x=g["data_consulta"], y=g["score"], name=nomes.get(d, d), mode="lines+markers",
                                         line=dict(width=2, color=ui.PALETA[i % 8]), marker=dict(size=8)))
            fig.update_layout(title="Evolução do score", height=320, hovermode="x unified",
                              legend=dict(orientation="h", y=-0.2))
            st.plotly_chart(fig, width="stretch")
    else:
        st.info("Nenhuma consulta de crédito registrada.")

    if editor:
        c1, c2 = st.columns([1, 2])
        if c1.button("🔄 Consultar todos via API de crédito", disabled=api_cred is None):
            prog = st.progress(0.0)
            falhas = []
            for i, d in enumerate(docs, 1):
                try:
                    r = integracoes.consultar_credito(d)
                    r.update({"tipo_doc": tipos[d], "consultado_por": usuario})
                    db.inserir("scores", r)
                except Exception as e:  # noqa: BLE001
                    falhas.append(f"{nomes[d]}: {type(e).__name__}")
                prog.progress(i / len(docs))
            db.auditar(usuario, "consulta_credito_api", f"{len(docs)} documentos, {len(falhas)} falhas")
            ui.avisar("Consulta concluída." + (" Falhas: " + "; ".join(falhas) if falhas else ""))
            st.rerun()
        if api_cred is None:
            c2.caption("API de crédito não configurada — registre manualmente a partir do relatório Serasa (abaixo).")

        with st.expander("➕ Registrar consulta manualmente (relatório Serasa, Boa Vista, Quod, SPC)", expanded=sc.empty):
            with st.form("form_score", clear_on_submit=True):
                c1, c2, c3 = st.columns([2.5, 1, 1.2])
                d = c1.selectbox("CPF/CNPJ", docs, format_func=lambda x: rotulo[x])
                data_c = c2.date_input("Data da consulta", date.today(), format="DD/MM/YYYY")
                fonte = c3.selectbox("Fonte", ["Serasa Experian", "Boa Vista (SCPC)", "Quod", "SPC Brasil", "Outra"])
                c1, c2, c3, c4 = st.columns(4)
                score = c1.number_input("Score", 0.0, 1000.0, step=1.0)
                faixa = c2.selectbox("Faixa de risco", ["", "Muito baixo", "Baixo", "Médio", "Alto", "Muito alto"])
                neg = c3.checkbox("Negativado")
                cheques = c4.number_input("Cheques sem fundo", 0, step=1)
                c1, c2, c3, c4 = st.columns(4)
                qtd = c1.number_input("Pendências (qtd)", 0, step=1)
                val = c2.number_input("Pendências (R$)", 0.0, step=100.0)
                pq = c3.number_input("Protestos (qtd)", 0, step=1)
                pv = c4.number_input("Protestos (R$)", 0.0, step=100.0)
                det = st.text_area("Detalhes (credores, datas, natureza das pendências)")
                arq = st.file_uploader("Relatório da consulta (PDF)", type=["pdf", "xlsx", "png", "jpg"])
                if st.form_submit_button("Salvar consulta", type="primary"):
                    db.inserir("scores", {"doc": d, "tipo_doc": tipos[d], "data_consulta": data_c, "fonte": fonte,
                                          "score": score or None, "faixa_risco": faixa or None, "negativado": neg,
                                          "qtd_pendencias": qtd, "valor_pendencias": val, "protestos_qtd": pq,
                                          "protestos_valor": pv, "cheques_sem_fundo": cheques, "detalhes": det,
                                          "consultado_por": usuario})
                    if arq is not None:
                        db.inserir("documentos", {"titular_doc": d, "titular_tipo": tipos[d], "entidade": "CREDITO",
                                                  "referencia": str(data_c), "categoria": f"Relatório {fonte}",
                                                  "nome_arquivo": arq.name, "mime": arq.type, "tamanho": arq.size,
                                                  "arquivo": arq.getvalue(), "enviado_em": datetime.now(),
                                                  "enviado_por": usuario})
                    db.auditar(usuario, "registrar_score", f"{fmt_doc(d)} {fonte}")
                    ui.avisar("Consulta registrada.")
                    st.rerun()
    c1, _ = st.columns([2, 1])
    d_doc = c1.selectbox("Relatórios de crédito anexados de", docs, format_func=lambda x: rotulo[x], key="cred_docs")
    ui.anexos(d_doc, tipos[d_doc], "CREDITO", None, ["Relatório Serasa Experian", "Relatório Boa Vista (SCPC)",
                                                     "Relatório Quod", "Certidão de protesto", "Outros"],
              chave=f"anx_cred_{d_doc}")

# ---------------------------------------------------------------------------
with aba_pr:
    pr = db.ler("processos", {"doc": docs}, ordem=["doc", "data_distribuicao"])
    if not pr.empty:
        ativos_ = pr[~pr["status"].fillna("").str.lower().str.contains("arquiv|baixad|extint|encerr", regex=True)]
        pas = ativos_[ativos_["polo"] == "PASSIVO"]
        atv = ativos_[ativos_["polo"] == "ATIVO"]
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Polo passivo (ativos)", f"{len(pas)} · {brl_mi(pas['valor_causa'].fillna(0).sum())}", border=True)
        k2.metric("Polo ativo (ativos)", f"{len(atv)} · {brl_mi(atv['valor_causa'].fillna(0).sum())}", border=True)
        prov = pas[pas["prob_perda"] == "Provável"]["valor_causa"].fillna(0).sum()
        poss = pas[pas["prob_perda"] == "Possível"]["valor_causa"].fillna(0).sum()
        ui.kpi(k3, "Perda provável (valor da causa)", prov)
        ui.kpi(k4, "Perda possível (valor da causa)", poss)
        resumo = ativos_.groupby(["doc", "polo"]).agg(qtd=("numero", "count"), valor=("valor_causa", "sum")).reset_index()
        if not resumo.empty:
            piv = resumo.pivot_table(index="doc", columns="polo", values=["qtd", "valor"], aggfunc="sum").fillna(0)
            piv.columns = [f"{'Qtd' if a == 'qtd' else 'Valor'} – polo {b.lower()}" for a, b in piv.columns]
            piv.insert(0, "Parte", [nomes.get(i, i) for i in piv.index])
            ui.tabela_brl(piv.reset_index(drop=True),
                          colunas_moeda=[c for c in piv.columns if c.startswith("Valor")])
    else:
        st.info("Nenhum processo registrado.")

    if editor:
        c1, c2 = st.columns([1, 2])
        if c1.button("🔄 Atualizar processos agora (API)", disabled=api_proc is None, type="primary"):
            prog = st.progress(0.0)
            novos, falhas = 0, []
            for i, d in enumerate(docs, 1):
                try:
                    for p in integracoes.consultar_processos(d):
                        existe = db.um("processos", {"doc": d, "numero": p["numero"]})
                        p.update({"doc": d, "tipo_doc": tipos[d]})
                        if existe is None:
                            p.setdefault("prob_perda", "Não avaliado")
                            novos += 1
                        db.upsert("processos", p, chaves=["doc", "numero"])
                except Exception as e:  # noqa: BLE001
                    falhas.append(f"{nomes[d]}: {type(e).__name__} {str(e)[:80]}")
                prog.progress(i / len(docs))
            db.auditar(usuario, "atualizar_processos_api", f"{novos} novos, {len(falhas)} falhas")
            ui.avisar(f"Atualização concluída: {novos} processo(s) novo(s)." + (" Falhas: " + "; ".join(falhas) if falhas else ""))
            st.rerun()
        if api_proc is None:
            c2.caption("API de processos não configurada (veja a aba Integrações). Enquanto isso, registre os processos "
                       "abaixo ou importe uma planilha.")

    st.markdown("##### Processos (todos os CPFs e CNPJs do grupo)")
    COLS = ["parte", "numero", "tribunal", "orgao_julgador", "classe", "assunto", "polo", "parte_contraria", "valor_causa",
            "status", "data_distribuicao", "ultima_movimentacao", "data_ultima_mov", "prob_perda", "provisao", "fonte",
            "observacoes"]
    if pr.empty:
        base = pd.DataFrame({c: pd.Series(dtype="float64" if c in ("valor_causa", "provisao") else "object") for c in COLS})
    else:
        base = pr.assign(parte=pr["doc"].map(rotulo))[COLS]
    ed = ui.editor_salvar(base, "ed_proc", num_rows="dynamic", column_order=COLS, column_config={
        "parte": st.column_config.SelectboxColumn("Parte (CPF/CNPJ)", options=list(rotulo.values()), required=True,
                                                  width="medium"),
        "numero": st.column_config.TextColumn("Nº processo (CNJ)", required=True),
        "tribunal": st.column_config.TextColumn("Tribunal"),
        "orgao_julgador": st.column_config.TextColumn("Vara / órgão"),
        "classe": st.column_config.TextColumn("Classe"),
        "assunto": st.column_config.TextColumn("Assunto"),
        "polo": st.column_config.SelectboxColumn("Polo", options=["ATIVO", "PASSIVO", "OUTRO"], required=True),
        "parte_contraria": st.column_config.TextColumn("Parte contrária"),
        "valor_causa": st.column_config.NumberColumn("Valor da causa", format="localized"),
        "status": st.column_config.TextColumn("Status"),
        "data_distribuicao": st.column_config.DateColumn("Distribuição", format="DD/MM/YYYY"),
        "ultima_movimentacao": st.column_config.TextColumn("Última movimentação", width="large"),
        "data_ultima_mov": st.column_config.DateColumn("Data últ. mov.", format="DD/MM/YYYY"),
        "prob_perda": st.column_config.SelectboxColumn("Prob. de perda", options=["Provável", "Possível", "Remota",
                                                                                   "Não avaliado"]),
        "provisao": st.column_config.NumberColumn("Provisão", format="localized"),
        "fonte": st.column_config.TextColumn("Fonte"),
        "observacoes": st.column_config.TextColumn("Observações"),
    })
    if editor and st.button("💾 Salvar processos"):
        linhas, erros = [], []
        for ln in ed.to_dict("records"):
            if vazio(ln.get("numero")):
                continue
            d = doc_por_rotulo.get(ln.get("parte"))
            if not d:
                erros.append(f"Escolha a parte do processo {ln.get('numero')}.")
                continue
            ln.update({"doc": d, "tipo_doc": tipos[d], "atualizado_em": datetime.now()})
            ln["fonte"] = ln.get("fonte") or "Manual"
            linhas.append(ln)
        chaves = [(x["doc"], x["numero"]) for x in linhas]
        if len(chaves) != len(set(chaves)):
            erros.append("Há processos repetidos para a mesma parte.")
        if erros:
            st.error(" ".join(erros))
        else:
            n = db.substituir_escopo("processos", {"doc": docs}, linhas)
            db.auditar(usuario, "salvar_processos", f"grupo {gid}: {n}")
            ui.avisar(f"{n} processo(s) salvos.")
            st.rerun()

    if editor:
        with st.expander("📥 Importar planilha de processos (CSV/Excel exportado do JusBrasil ou outro sistema)"):
            st.caption("Colunas reconhecidas: documento (CPF/CNPJ da parte), numero, tribunal, classe, assunto, polo, "
                       "parte_contraria, valor_causa, status, data_distribuicao.")
            arq = st.file_uploader("Arquivo", type=["csv", "xlsx"], key="imp_proc")
            if arq is not None:
                if arq.name.endswith(".csv"):
                    texto = arq.getvalue().decode("utf-8", errors="ignore")
                    imp = pd.read_csv(io.StringIO(texto), sep=";" if texto.count(";") > texto.count(",") else ",",
                                      dtype=str)
                else:
                    imp = pd.read_excel(arq, dtype=str)
                imp.columns = [c.strip().lower() for c in imp.columns]
                st.dataframe(imp.head(20), hide_index=True)
                if st.button("Importar"):
                    n = 0
                    for r in imp.to_dict("records"):
                        d = so_digitos(r.get("documento") or r.get("cpf_cnpj") or "")
                        if d not in docs or vazio(r.get("numero")):
                            continue
                        db.upsert("processos", {
                            "doc": d, "tipo_doc": tipos[d], "numero": r.get("numero"), "tribunal": r.get("tribunal"),
                            "classe": r.get("classe"), "assunto": r.get("assunto"),
                            "polo": (r.get("polo") or "OUTRO").upper(), "parte_contraria": r.get("parte_contraria"),
                            "valor_causa": num(r.get("valor_causa"), None), "status": r.get("status"),
                            "data_distribuicao": r.get("data_distribuicao"), "fonte": "Importação",
                            "atualizado_em": datetime.now()}, chaves=["doc", "numero"])
                        n += 1
                    db.auditar(usuario, "importar_processos", f"{n}")
                    ui.avisar(f"{n} processo(s) importados/atualizados.")
                    st.rerun()

# ---------------------------------------------------------------------------
with aba_int:
    st.markdown("##### Situação das integrações")
    st.markdown(f"- **Processos judiciais** ({(api_proc or {}).get('fonte', 'JusBrasil')}): "
                f"{'✅ configurada' if api_proc else '⚪ não configurada'}")
    st.markdown(f"- **Crédito / score** ({(api_cred or {}).get('fonte', 'Serasa Experian')}): "
                f"{'✅ configurada' if api_cred else '⚪ não configurada'}")
    st.markdown("""
O JusBrasil e a Serasa Experian fornecem API mediante **contrato comercial**; a documentação técnica (endereço, forma de
autenticação e formato da resposta) é entregue ao contratante. Com ela em mãos, o administrador inclui os dados nos
*secrets* do Streamlit — sem alterar o código:

```toml
[processos_api]
fonte     = "JusBrasil"
url       = "https://ENDERECO-DA-API/consulta?documento={doc}"
token     = "SEU_TOKEN"
cabecalho = "Authorization"
prefixo   = "Bearer "
metodo    = "GET"

[credito_api]
fonte     = "Serasa Experian"
url       = "https://ENDERECO-DA-API/score?documento={doc}"
token     = "SEU_TOKEN"
```

O conector também funciona com outros provedores de dados jurídicos que consultam por CPF/CNPJ (por exemplo, Escavador
ou Judit), bastando trocar endereço e token. Se o formato da resposta do provedor for muito diferente, o ajuste fica no
arquivo `core/integracoes.py`.
""")
    st.link_button("Consulta processual pública no JusBrasil", "https://www.jusbrasil.com.br/consulta-processual/")
