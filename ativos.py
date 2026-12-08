"""Ativos de cada CPF e CNPJ: posições mensais, relatórios de corretora e participações societárias."""
from datetime import date, datetime

import pandas as pd
import streamlit as st

from core import auth, db, financeiro, importadores, relatorio, ui
from core.utils import (brl, cnpj_valido, fmt_cnpj, fmt_data, fmt_doc, mes_ano, num, so_digitos, ultimos_fechamentos,
                        vazio)

gid = ui.exigir_grupo()
ui.cabecalho("Ativos e participações", f"{ui.nome_grupo(gid)} · ativos de cada CPF e CNPJ com posição de fechamento mensal")
usuario = st.session_state["usuario"]["username"]
editor = auth.pode_editar()

COLS_POS = importadores.COLUNAS
CFG_POS = {
    "classe": st.column_config.SelectboxColumn("Classe", options=importadores.CLASSES, required=True),
    "subclasse": st.column_config.TextColumn("Subclasse"),
    "ativo": st.column_config.TextColumn("Ativo", required=True, width="large"),
    "codigo": st.column_config.TextColumn("Código"),
    "emissor": st.column_config.TextColumn("Emissor"),
    "instituicao": st.column_config.TextColumn("Instituição"),
    "quantidade": st.column_config.NumberColumn("Quantidade", format="%.4f"),
    "preco_unitario": st.column_config.NumberColumn("Preço/PU", format="%.6f"),
    "valor_bruto": st.column_config.NumberColumn("Valor bruto", format="localized"),
    "ir_previsto": st.column_config.NumberColumn("IR previsto", format="localized"),
    "valor_liquido": st.column_config.NumberColumn("Valor líquido", format="localized"),
    "indexador": st.column_config.SelectboxColumn("Indexador", options=["", "CDI", "% CDI", "IPCA", "Pré", "Selic",
                                                                       "IGP-M", "USD", "Outro"]),
    "taxa": st.column_config.TextColumn("Taxa"),
    "data_aplicacao": st.column_config.DateColumn("Aplicação", format="DD/MM/YYYY"),
    "vencimento": st.column_config.DateColumn("Vencimento", format="DD/MM/YYYY"),
    "liquidez_dias": st.column_config.NumberColumn("Liquidez (D+)", format="%d"),
    "observacoes": st.column_config.TextColumn("Obs."),
}


def _meses_disponiveis(doc: str | None = None) -> list[date]:
    base = ultimos_fechamentos(24)
    filtros = {"titular_doc": doc} if doc else None
    existentes = db.ler("posicoes", filtros, colunas=["data_ref"]) if filtros else pd.DataFrame()
    extras = set(pd.to_datetime(existentes["data_ref"]).dt.date) if not existentes.empty else set()
    return sorted(set(base) | extras, reverse=True)


def _df_pos(doc: str, ref: date) -> pd.DataFrame:
    df = db.ler("posicoes", {"titular_doc": doc, "data_ref": ref}, ordem=["classe", "ativo"])
    if df.empty:
        return pd.DataFrame({c: pd.Series(dtype="float64" if c in ("quantidade", "preco_unitario", "valor_bruto",
                                                                   "ir_previsto", "valor_liquido", "liquidez_dias")
                                          else "object") for c in COLS_POS})
    return df[COLS_POS]


aba_vis, aba_pos, aba_rel, aba_par = st.tabs(["Visão por titular", "Posições mensais",
                                              "Relatório de corretora", "Participações societárias"])

# ---------------------------------------------------------------------------
with aba_vis:
    ref = st.selectbox("Posição em", _meses_disponiveis(), format_func=mes_ano, key="vis_ref")
    c = relatorio.consolidar(gid, ref)
    pt = c["por_titular"]
    if pt.empty:
        st.info("Cadastre pessoas e empresas para ver os ativos.")
    else:
        mostra = pt.assign(**{"CPF/CNPJ": pt["doc"].map(fmt_doc)})[
            ["Titular", "CPF/CNPJ", "Tipo", "Aplicações", "Imóveis", "Participações", "Total de ativos"]]
        ui.tabela_brl(mostra, colunas_moeda=["Aplicações", "Imóveis", "Participações", "Total de ativos"])
        st.caption("Aplicações = último fechamento até o mês escolhido. Imóveis = laudo de mercado (ou valor contábil) × "
                   "% de propriedade. Participações = valor de mercado atribuído (ou contábil).")
        pos = c["posicoes"]
        if not pos.empty:
            g1, g2 = st.columns(2)
            por_classe = pos.groupby("classe")["valor"].sum().reset_index().sort_values("valor", ascending=False)
            g1.plotly_chart(ui.fig_rosca(por_classe["classe"], por_classe["valor"], "Aplicações por classe"),
                            width="stretch")
            por_tit = pos.groupby("titular_doc")["valor"].sum().reset_index()
            por_tit["Titular"] = por_tit["titular_doc"].map(c["nomes"])
            g2.plotly_chart(ui.fig_barras(por_tit.sort_values("valor", ascending=False), "Titular", "valor",
                                          "Aplicações por titular", horizontal=True), width="stretch")
            if pos["defasado"].any():
                st.warning("Titulares sem posição no mês escolhido (usado o último mês disponível): " +
                           ", ".join(sorted({c['nomes'][d] for d in pos.loc[pos['defasado'], 'titular_doc']})))

# ---------------------------------------------------------------------------
with aba_pos:
    c1, c2 = st.columns([2, 1])
    with c1:
        doc, tipo, nome = ui.seletor_titular(gid, "pos_tit")
    if doc:
        ref = c2.selectbox("Fechamento do mês", _meses_disponiveis(doc), format_func=lambda d: f"{mes_ano(d)} ({fmt_data(d)})",
                           key="pos_ref")
        atual = _df_pos(doc, ref)
        if atual.empty and editor:
            anteriores = db.ler("posicoes", {"titular_doc": doc}, colunas=["data_ref"])
            anteriores = sorted({d for d in anteriores["data_ref"] if d < ref}, reverse=True) if not anteriores.empty else []
            if anteriores and st.button(f"📋 Copiar posições de {mes_ano(anteriores[0])} como ponto de partida"):
                base = _df_pos(doc, anteriores[0])
                db.substituir("posicoes", {"titular_doc": doc, "titular_tipo": tipo, "data_ref": ref},
                              base.to_dict("records"))
                st.rerun()
        st.caption("Inclua uma linha por ativo. Valores na data de fechamento do mês. "
                   "Classes: renda fixa, renda variável, fundos, previdência, cripto, caixa, exterior, outros.")
        editado = ui.editor_salvar(atual, f"ed_pos_{doc}_{ref}", num_rows="dynamic", column_config=CFG_POS,
                                   column_order=COLS_POS)
        tot_b = float(pd.to_numeric(editado["valor_bruto"], errors="coerce").fillna(0).sum())
        tot_l = float(pd.to_numeric(editado["valor_liquido"], errors="coerce").fillna(0).sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Valor bruto", brl(tot_b), border=True)
        m2.metric("Valor líquido", brl(tot_l), border=True)
        m3.metric("Ativos", len(editado.dropna(subset=["ativo"])), border=True)
        if editor and st.button("💾 Salvar posições do mês", type="primary"):
            linhas = editado.dropna(subset=["ativo"]).to_dict("records")
            for ln in linhas:
                if vazio(ln.get("valor_liquido")) and not vazio(ln.get("valor_bruto")):
                    ln["valor_liquido"] = num(ln["valor_bruto"]) - num(ln.get("ir_previsto"))
                if vazio(ln.get("classe")):
                    ln["classe"] = importadores.inferir_classe(f"{ln.get('subclasse') or ''} {ln.get('ativo') or ''}")
            n = db.substituir("posicoes", {"titular_doc": doc, "titular_tipo": tipo, "data_ref": ref}, linhas)
            db.auditar(usuario, "salvar_posicoes", f"{fmt_doc(doc)} {ref} ({n} linhas)")
            ui.avisar(f"{n} posição(ões) salvas para {mes_ano(ref)}.")
            st.rerun()

# ---------------------------------------------------------------------------
with aba_rel:
    c1, c2 = st.columns([2, 1])
    with c1:
        doc_r, tipo_r, nome_r = ui.seletor_titular(gid, "rel_tit")
    if doc_r:
        ref_r = c2.selectbox("Mês do relatório", ultimos_fechamentos(24), format_func=mes_ano, key="rel_ref")
        if editor:
            st.download_button("⬇️ Baixar planilha-modelo de posições", importadores.modelo_xlsx(),
                               file_name="modelo_posicoes.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            inst = st.text_input("Instituição / corretora do relatório", key="rel_inst")
            arq = st.file_uploader("Relatório da corretora (PDF, Excel ou CSV)", type=["pdf", "xlsx", "xls", "csv"],
                                   key=f"rel_up_{doc_r}")
            if arq is not None:
                conteudo = arq.getvalue()
                try:
                    if arq.name.lower().endswith(".pdf"):
                        lido, brutas = importadores.ler_pdf(conteudo)
                        if lido.empty:
                            st.warning("Não reconheci colunas de posição nas tabelas do PDF. O arquivo pode ser salvo "
                                       "como anexo e as posições digitadas na aba Posições mensais.")
                            for i, t in enumerate(brutas[:5], 1):
                                with st.expander(f"Tabela {i} extraída do PDF"):
                                    st.dataframe(t, hide_index=True)
                    else:
                        lido = importadores.ler_planilha(arq.name, conteudo)
                except Exception as e:  # noqa: BLE001
                    st.error(f"Não consegui ler o arquivo: {e}")
                    lido = pd.DataFrame(columns=COLS_POS)
                if inst:
                    lido["instituicao"] = lido["instituicao"].where(lido["instituicao"].map(lambda x: not vazio(x)), inst)
                st.markdown("**Revise antes de gravar** (é possível corrigir células e excluir linhas):")
                revisado = st.data_editor(lido, key=f"rev_{doc_r}_{arq.name}", num_rows="dynamic", hide_index=True,
                                          width="stretch", column_config=CFG_POS, column_order=COLS_POS,
                                          placeholder="")
                st.write(f"Total bruto: **{brl(pd.to_numeric(revisado['valor_bruto'], errors='coerce').sum())}** · "
                         f"{len(revisado)} linha(s)")
                modo = st.radio("Ao gravar", ["Substituir posições desta instituição no mês",
                                              "Acrescentar às posições do mês"], horizontal=True)
                if st.button("💾 Gravar relatório e posições", type="primary"):
                    linhas = revisado.dropna(subset=["ativo"]).to_dict("records")
                    rel_id = db.inserir("relatorios_corretora", {
                        "titular_doc": doc_r, "titular_tipo": tipo_r, "data_ref": ref_r, "instituicao": inst,
                        "nome_arquivo": arq.name, "arquivo": conteudo, "linhas_importadas": len(linhas),
                        "enviado_em": datetime.now(), "enviado_por": usuario})
                    for ln in linhas:
                        ln["relatorio_id"] = rel_id
                        ln["instituicao"] = ln.get("instituicao") or inst
                    if modo.startswith("Substituir") and inst:
                        db.substituir("posicoes", {"titular_doc": doc_r, "titular_tipo": tipo_r, "data_ref": ref_r,
                                                   "instituicao": inst}, linhas)
                    else:
                        db.inserir_varios("posicoes", [{**ln, "titular_doc": doc_r, "titular_tipo": tipo_r,
                                                        "data_ref": ref_r} for ln in linhas])
                    db.auditar(usuario, "importar_relatorio_corretora", f"{fmt_doc(doc_r)} {ref_r} {arq.name} ({len(linhas)})")
                    st.success(f"Relatório salvo e {len(linhas)} posição(ões) gravadas em {mes_ano(ref_r)}.")
        st.markdown("##### Relatórios recebidos")
        rels = db.ler("relatorios_corretora", {"titular_doc": doc_r}, ordem=["data_ref"],
                      colunas=["id", "data_ref", "instituicao", "nome_arquivo", "linhas_importadas", "enviado_em", "enviado_por"])
        if rels.empty:
            st.caption("Nenhum relatório enviado para este titular.")
        for _, rr in rels.iloc[::-1].iterrows():
            a, b, cc = st.columns([3, 2, 1])
            a.markdown(f"**{rr['nome_arquivo']}** · {rr['instituicao'] or '—'}")
            b.markdown(f"<span class='small'>{mes_ano(rr['data_ref'])} · {int(rr['linhas_importadas'] or 0)} linhas · "
                       f"enviado {fmt_data(rr['enviado_em'])}</span>", unsafe_allow_html=True)
            arquivo = db.um("relatorios_corretora", {"id": int(rr["id"])})["arquivo"]
            cc.download_button("Baixar", arquivo or b"", file_name=rr["nome_arquivo"], key=f"dlrel_{rr['id']}")

# ---------------------------------------------------------------------------
with aba_par:
    c1, _ = st.columns([2, 1])
    with c1:
        doc_p, tipo_p, nome_p = ui.seletor_titular(gid, "par_tit")
    if doc_p:
        par = db.ler("participacoes", {"titular_doc": doc_p}, ordem=["nome_investida"])
        cols = ["cnpj_investida", "nome_investida", "percentual", "qtd_quotas", "valor_contabil", "metodo_valor",
                "valor_mercado", "data_ref", "observacoes"]
        base = par[["id"] + cols] if not par.empty else pd.DataFrame({c: pd.Series(dtype="object") for c in ["id"] + cols})
        if not base.empty:
            base = base.assign(cnpj_investida=base["cnpj_investida"].map(fmt_cnpj))
        cfg = {
            "id": None,
            "cnpj_investida": st.column_config.TextColumn("CNPJ da empresa", required=True),
            "nome_investida": st.column_config.TextColumn("Empresa", width="large"),
            "percentual": st.column_config.NumberColumn("% do capital", format="%.4f", min_value=0, max_value=100),
            "qtd_quotas": st.column_config.NumberColumn("Quotas/ações", format="%.0f"),
            "valor_contabil": st.column_config.NumberColumn("Valor contábil (PL × %)", format="localized"),
            "metodo_valor": st.column_config.SelectboxColumn("Método do valor de mercado", options=[
                "", "DCF (Damodaran)", "Múltiplo EV/EBITDA", "Equivalência patrimonial", "PL ajustado a mercado",
                "Cotação em bolsa",
                "Transação recente", "Laudo independente", "Manual"]),
            "valor_mercado": st.column_config.NumberColumn("Valor de mercado da participação", format="localized"),
            "data_ref": st.column_config.DateColumn("Data-base", format="DD/MM/YYYY"),
            "observacoes": st.column_config.TextColumn("Memória de cálculo / observações", width="large"),
        }
        editado = ui.editor_salvar(base, f"ed_par_{doc_p}", num_rows="dynamic", column_config=cfg,
                                   column_order=cols)
        if editor and st.button("💾 Salvar participações", type="primary", key="salvar_par"):
            linhas, erros = [], []
            for ln in editado.to_dict("records"):
                cn = so_digitos(ln.get("cnpj_investida"))
                if not cn:
                    continue
                if not cnpj_valido(cn):
                    erros.append(f"CNPJ inválido: {ln.get('cnpj_investida')}")
                    continue
                if vazio(ln.get("nome_investida")):
                    e = db.um("pessoas_juridicas", {"cnpj": cn})
                    ln["nome_investida"] = e["razao_social"] if e else None
                ln["cnpj_investida"] = cn
                linhas.append(ln)
            if erros:
                st.error("; ".join(erros))
            else:
                db.substituir("participacoes", {"titular_doc": doc_p, "titular_tipo": tipo_p}, linhas)
                db.auditar(usuario, "salvar_participacoes", f"{fmt_doc(doc_p)} ({len(linhas)})")
                ui.avisar("Participações salvas.")
                st.rerun()

        if not par.empty:
            st.divider()
            st.markdown("##### Calculadora de valor da participação a preço de mercado")
            escolha = st.selectbox("Participação", par["id"].tolist(),
                                   format_func=lambda i: f"{par.loc[par['id'] == i, 'nome_investida'].iloc[0] or ''} — "
                                                         f"{fmt_cnpj(par.loc[par['id'] == i, 'cnpj_investida'].iloc[0])}")
            p = par[par["id"] == escolha].iloc[0]
            pct = num(p["percentual"]) / 100
            cn = p["cnpj_investida"]
            rot_bp, bp = financeiro.ultimo_balanco(cn)
            rot_eb, ebitda = financeiro.ebitda_recente(cn)
            val = financeiro.ultimo_valuation(cn)
            metodo = st.radio("Método", ["Equivalência patrimonial (PL × %)", "PL ajustado a mercado (holding)",
                                         "Múltiplo EV/EBITDA", "DCF (último valuation salvo)", "Manual"], horizontal=True,
                              help="PL ajustado a mercado: para holdings do grupo, soma os ativos da empresa a valor de "
                                   "mercado (aplicações, imóveis por laudo, participações) menos dívidas, obrigações e "
                                   "contingências prováveis.")
            resultado, memoria, contabil = None, "", None
            if bp:
                contabil = bp["patrimonio_liquido"] * pct
            if metodo.startswith("Equivalência"):
                if bp:
                    resultado = contabil
                    memoria = f"PL {brl(bp['patrimonio_liquido'])} ({rot_bp}) × {pct*100:.4f}%"
                else:
                    st.info("Sem balanço desta empresa. Lance em **Balanço, DRE e valuation**.")
            elif metodo.startswith("PL ajustado"):
                pt_h = relatorio.consolidar(gid, date.today())["por_titular"]
                linha_h = pt_h[pt_h["doc"] == cn] if not pt_h.empty else pt_h
                if linha_h.empty:
                    st.info("A empresa investida não está cadastrada neste grupo; use outro método.")
                else:
                    lh = linha_h.iloc[0]
                    desc = st.slider("Desconto de iliquidez / minoritário (%)", 0, 50, 0, key="desc_nav")
                    nav = float(lh["Patrimônio líquido"])
                    resultado = nav * (1 - desc / 100) * pct
                    memoria = (f"PL a mercado {brl(nav)} = ativos {brl(lh['Total de ativos'])} − dívidas "
                               f"{brl(lh['Dívidas'])} − obrigações {brl(lh['Obrigações'])} − contingências "
                               f"{brl(lh['Contingências prováveis'])}; × (1 − {desc}%) × {pct*100:.4f}%")
            elif metodo.startswith("Múltiplo"):
                c1, c2, c3 = st.columns(3)
                mult = c1.number_input("Múltiplo EV/EBITDA", 0.0, 50.0, 6.0, 0.5)
                eb = c2.number_input(f"EBITDA ({rot_eb or 'informar'})", value=float(ebitda or 0.0), step=1000.0)
                dl = c3.number_input("Dívida líquida", value=float(bp["divida_liquida"]) if bp else 0.0, step=1000.0)
                desc = st.slider("Desconto de iliquidez / minoritário (%)", 0, 50, 0)
                eq = (eb * mult - dl) * (1 - desc / 100)
                resultado = eq * pct
                memoria = (f"(EBITDA {brl(eb)} × {mult:.1f} − DL {brl(dl)}) × (1 − {desc}%) = equity {brl(eq)}; "
                           f"× {pct*100:.4f}%")
            elif metodo.startswith("DCF"):
                if val:
                    desc = st.slider("Desconto de iliquidez / minoritário (%)", 0, 50, 0, key="desc_dcf")
                    eq = num(val["valor_equity"]) * (1 - desc / 100)
                    resultado = eq * pct
                    memoria = (f"Equity DCF {brl(val['valor_equity'])} (valuation de {fmt_data(val['data'])}, "
                               f"WACC {num(val['wacc'])*100:.2f}%) × (1 − {desc}%) × {pct*100:.4f}%")
                else:
                    st.info("Nenhum valuation salvo para esta empresa. Faça o DCF em **Balanço, DRE e valuation**.")
            else:
                resultado = st.number_input("Valor de mercado da participação (R$)", value=float(num(p["valor_mercado"])),
                                            step=1000.0)
                memoria = st.text_input("Justificativa")
            if resultado is not None:
                st.metric("Valor da participação", brl(resultado), border=True)
                st.caption(memoria)
                if editor and st.button("Aplicar à participação", type="primary"):
                    nome_met = {"Equivalência": "Equivalência patrimonial", "PL": "PL ajustado a mercado",
                                "Múltiplo": "Múltiplo EV/EBITDA", "DCF": "DCF (Damodaran)",
                                "Manual": "Manual"}[metodo.split(" ")[0]]
                    db.atualizar("participacoes", {"id": int(escolha)}, {
                        "valor_mercado": resultado, "metodo_valor": nome_met, "data_ref": date.today(),
                        "valor_contabil": contabil if contabil is not None else p["valor_contabil"],
                        "observacoes": memoria})
                    db.auditar(usuario, "valorar_participacao", f"{fmt_cnpj(cn)} {nome_met} {resultado:,.2f}")
                    ui.avisar("Valor aplicado.")
                    st.rerun()
