"""Cadastro de pessoas jurídicas (chave = CNPJ) com captura dos dados da Receita Federal."""
import json
import unicodedata
from datetime import datetime

import pandas as pd
import streamlit as st

from core import auth, db, receita, ui
from core.utils import (cnpj_valido, cpf_mascarado_confere, fmt_cnpj, fmt_data, fmt_doc, num, so_digitos, txt,
                        vazio)

if not auth.exigir_edicao():
    st.stop()
gid = ui.exigir_grupo()
ui.cabecalho("Empresas (CNPJ)", f"{ui.nome_grupo(gid)} · dados cadastrais capturados da Receita Federal")
usuario = st.session_state["usuario"]["username"]

REGIMES_TRIB = ["", "Simples Nacional", "Lucro Presumido", "Lucro Real", "Lucro Arbitrado", "Imune / Isenta", "MEI"]
pj = db.ler("pessoas_juridicas", {"grupo_id": gid}, ordem=["razao_social"])
nomes_pj = dict(zip(pj["cnpj"], pj["razao_social"]))


def _n(s) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().upper().strip()


aba_cad, aba_lista = st.tabs(["Consultar / cadastrar CNPJ", "Empresas do grupo"])

with aba_cad:
    if "_pj_sel_proximo" in st.session_state:
        st.session_state["pj_sel"] = st.session_state.pop("_pj_sel_proximo")
    opcoes = ["__novo__"] + pj["cnpj"].tolist()
    sel = st.selectbox("Empresa", opcoes, key="pj_sel",
                       format_func=lambda c: "➕ Nova empresa (consultar CNPJ)" if c == "__novo__"
                       else f"{nomes_pj[c]} — {fmt_cnpj(c)}")
    novo = sel == "__novo__"

    c1, c2, c3 = st.columns([1.5, 1, 1.4])
    cnpj_txt = c1.text_input("CNPJ", value="" if novo else fmt_cnpj(sel), disabled=not novo, key=f"cnpj_in_{sel}")
    cnpj = so_digitos(cnpj_txt) if novo else sel
    c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    buscar = c2.button("🔎 Buscar na Receita", type="primary" if novo else "secondary",
                       disabled=not cnpj_valido(cnpj), key=f"buscar_{sel}")
    if cnpj_valido(cnpj):
        c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        c3.link_button("Comprovante oficial (Receita)", receita.link_comprovante(cnpj))
    elif cnpj:
        st.caption("CNPJ incompleto ou inválido.")

    if buscar:
        with st.spinner("Consultando dados públicos da Receita Federal..."):
            dados, erros = receita.consultar_cnpj(cnpj)
        if dados:
            st.session_state["cnpj_busca"] = {"cnpj": cnpj, "dados": dados,
                                              "versao": st.session_state.get("cnpj_busca", {}).get("versao", 0) + 1}
            st.success(f"Dados encontrados via {dados['fonte']}. Confira e salve.")
        else:
            st.error("Não foi possível consultar agora. Preencha manualmente ou tente de novo em 1 minuto.")
            with st.expander("Detalhes técnicos"):
                st.write(erros)

    busca = st.session_state.get("cnpj_busca", {})
    base = dict(db.um("pessoas_juridicas", {"cnpj": cnpj}) or {}) if cnpj else {}
    if busca.get("cnpj") == cnpj:
        d = busca["dados"]
        base.update({k: v for k, v in receita.para_registro(cnpj, d).items() if not vazio(v)})
        base["consultado_em"] = datetime.now()
    k = f"{cnpj}_{busca.get('versao', 0) if busca.get('cnpj') == cnpj else 0}"

    if cnpj_valido(cnpj):
        st.markdown("##### Dados cadastrais")
        c1, c2 = st.columns([2, 1.3])
        razao = c1.text_input("Razão social *", txt(base.get("razao_social")), key=f"rz_{k}")
        fantasia = c2.text_input("Nome fantasia", txt(base.get("nome_fantasia")), key=f"nf_{k}")
        c1, c2, c3, c4 = st.columns(4)
        situacao = c1.text_input("Situação cadastral", txt(base.get("situacao")), key=f"sit_{k}")
        data_sit = c2.date_input("Data da situação", base.get("data_situacao"), format="DD/MM/YYYY", key=f"dsit_{k}")
        abertura = c3.date_input("Data de abertura", base.get("data_abertura"), format="DD/MM/YYYY", key=f"ab_{k}")
        capital = c4.number_input("Capital social (R$)", value=float(num(base.get("capital_social"))), step=1000.0,
                                  format="%.2f", key=f"cap_{k}")
        c1, c2, c3 = st.columns([2, 1, 1])
        natureza = c1.text_input("Natureza jurídica", txt(base.get("natureza_juridica")), key=f"nat_{k}")
        porte = c2.text_input("Porte", txt(base.get("porte")), key=f"porte_{k}")
        reg_atual = txt(base.get("regime_tributario"))
        if not reg_atual and base.get("opcao_simples") == "Sim":
            reg_atual = "Simples Nacional"
        regime = c3.selectbox("Regime tributário", REGIMES_TRIB,
                              index=REGIMES_TRIB.index(reg_atual) if reg_atual in REGIMES_TRIB else 0, key=f"rt_{k}")
        c1, c2 = st.columns([1, 3])
        cnae = c1.text_input("CNAE principal", txt(base.get("cnae_principal")), key=f"cnae_{k}")
        cnae_desc = c2.text_input("Atividade principal", txt(base.get("cnae_descricao")), key=f"cnaed_{k}")
        c1, c2, c3 = st.columns([3, 1, 2])
        logradouro = c1.text_input("Logradouro", txt(base.get("logradouro")), key=f"log_{k}")
        numero = c2.text_input("Número", txt(base.get("numero")), key=f"num_{k}")
        complemento = c3.text_input("Complemento", txt(base.get("complemento")), key=f"comp_{k}")
        c1, c2, c3, c4 = st.columns([2, 2, 0.7, 1])
        bairro = c1.text_input("Bairro", txt(base.get("bairro")), key=f"bai_{k}")
        municipio = c2.text_input("Município", txt(base.get("municipio")), key=f"mun_{k}")
        uf = c3.text_input("UF", txt(base.get("uf")), max_chars=2, key=f"uf_{k}")
        cep = c4.text_input("CEP", txt(base.get("cep")), key=f"cep_{k}")
        c1, c2, c3, c4 = st.columns([2, 2, 1, 1])
        email = c1.text_input("E-mail", txt(base.get("email")), key=f"em_{k}")
        telefone = c2.text_input("Telefone", txt(base.get("telefone")), key=f"tel_{k}")
        simples = c3.selectbox("Optante Simples", ["", "Sim", "Não"],
                               index=["", "Sim", "Não"].index(txt(base.get("opcao_simples"))) if txt(base.get("opcao_simples")) in ("Sim", "Não") else 0,
                               key=f"sim_{k}")
        mei = c4.selectbox("MEI", ["", "Sim", "Não"],
                           index=["", "Sim", "Não"].index(txt(base.get("opcao_mei"))) if txt(base.get("opcao_mei")) in ("Sim", "Não") else 0,
                           key=f"mei_{k}")
        secundarios = json.loads(base.get("cnaes_secundarios") or "[]") if isinstance(base.get("cnaes_secundarios"), str) else []
        if secundarios:
            with st.expander(f"Atividades secundárias ({len(secundarios)})"):
                st.dataframe(pd.DataFrame(secundarios), hide_index=True, width="stretch")
        obs = st.text_area("Observações", txt(base.get("observacoes")), key=f"obs_{k}")
        if base.get("fonte"):
            st.caption(f"Fonte: {base.get('fonte')} · consultado em {fmt_data(base.get('consultado_em'))}")

        c1, c2, _ = st.columns([1, 1, 3])
        if c1.button("💾 Salvar empresa", type="primary", key=f"salvar_{k}"):
            if not razao.strip():
                st.error("Informe a razão social.")
            else:
                existente = db.um("pessoas_juridicas", {"cnpj": cnpj})
                if existente and existente["grupo_id"] not in (None, gid):
                    st.error("Este CNPJ já pertence a outro grupo familiar.")
                    st.stop()
                db.upsert("pessoas_juridicas", {
                    "cnpj": cnpj, "grupo_id": gid, "razao_social": razao.strip(), "nome_fantasia": fantasia,
                    "situacao": situacao, "data_situacao": data_sit, "data_abertura": abertura,
                    "natureza_juridica": natureza, "porte": porte, "capital_social": capital,
                    "cnae_principal": cnae, "cnae_descricao": cnae_desc,
                    "cnaes_secundarios": base.get("cnaes_secundarios"), "logradouro": logradouro, "numero": numero,
                    "complemento": complemento, "bairro": bairro, "municipio": municipio, "uf": uf.upper(),
                    "cep": cep, "email": email, "telefone": telefone, "opcao_simples": simples or None,
                    "opcao_mei": mei or None, "regime_tributario": regime or None, "qsa_json": base.get("qsa_json"),
                    "fonte": base.get("fonte"), "consultado_em": base.get("consultado_em"), "observacoes": obs,
                    "atualizado_em": datetime.now(),
                })
                db.auditar(usuario, "salvar_empresa", f"{fmt_cnpj(cnpj)} {razao}")
                st.session_state.pop("cnpj_busca", None)
                st.session_state["_pj_sel_proximo"] = cnpj
                ui.avisar("Empresa salva.")
                st.rerun()
        if not novo and c2.button("🗑 Excluir empresa", key=f"exc_{k}"):
            st.session_state["confirmar_exc_pj"] = cnpj
        if st.session_state.get("confirmar_exc_pj") == cnpj and not novo:
            st.warning("Excluir a empresa apaga também balanços, DREs e projeções dela.")
            if st.button("Confirmar exclusão", type="primary"):
                db.apagar("demonstrativos", {"cnpj": cnpj})
                db.apagar("pessoas_juridicas", {"cnpj": cnpj})
                db.auditar(usuario, "excluir_empresa", fmt_cnpj(cnpj))
                st.session_state.pop("confirmar_exc_pj", None)
                st.session_state["_pj_sel_proximo"] = "__novo__"
                st.rerun()

        # ------------------------------------------------------------------
        # Quadro societário e vínculo com os CPFs/CNPJs do grupo
        # ------------------------------------------------------------------
        if not novo:
            st.divider()
            st.markdown("##### Quadro de sócios (QSA) e participações da família")
            qsa = json.loads(base.get("qsa_json") or "[]") if isinstance(base.get("qsa_json"), str) else []
            tit = db.titulares_do_grupo(gid)
            pf_grupo = db.ler("pessoas_fisicas", {"grupo_id": gid}, colunas=["cpf", "nome"])
            if qsa:
                linhas = []
                for s in qsa:
                    sug = ""
                    docs = so_digitos(s.get("documento"))
                    if len(docs) == 14 and docs in tit["doc"].tolist():
                        sug = tit.loc[tit["doc"] == docs, "rotulo"].iloc[0]
                    else:
                        for _, p in pf_grupo.iterrows():
                            if _n(p["nome"]) == _n(s.get("nome")) or (len(docs) == 6 and cpf_mascarado_confere(p["cpf"], docs)):
                                sug = f"👤 {p['nome']} — {fmt_doc(p['cpf'])}"
                                break
                    linhas.append({"Sócio / administrador": s.get("nome"), "Documento (Receita)": s.get("documento") or "—",
                                   "Qualificação": s.get("qualificacao"), "Entrada": s.get("data_entrada"),
                                   "Membro do grupo (sugestão)": sug or "—"})
                st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch")
                st.caption("A Receita publica o CPF dos sócios mascarado (***123456**). A sugestão compara o nome "
                           "e os 6 dígitos visíveis com os CPFs cadastrados. A Receita não informa o percentual: "
                           "registre-o abaixo.")
            else:
                st.caption("QSA não disponível — busque o CNPJ na Receita para carregar os sócios.")

            part = db.ler("participacoes", {"cnpj_investida": cnpj})
            if not part.empty:
                mostra = part.assign(Titular=part["titular_doc"].map(lambda d: ui.mapa_nomes(gid).get(d, fmt_doc(d))))
                ui.tabela_brl(mostra[["Titular", "percentual", "valor_contabil", "valor_mercado", "metodo_valor"]]
                              .rename(columns={"percentual": "% do capital", "valor_contabil": "Valor contábil",
                                               "valor_mercado": "Valor de mercado", "metodo_valor": "Método"}),
                              colunas_moeda=["Valor contábil", "Valor de mercado"], colunas_pct=["% do capital"])
            with st.form(f"vinc_{cnpj}"):
                st.markdown("**Registrar participação de um CPF/CNPJ do grupo nesta empresa**")
                cand = tit[tit["doc"] != cnpj]
                c1, c2, c3 = st.columns([3, 1, 1])
                titular = c1.selectbox("Sócio (titular)", cand["doc"].tolist(),
                                       format_func=lambda d: cand.loc[cand["doc"] == d, "rotulo"].iloc[0])
                pct = c2.number_input("% do capital", 0.0, 100.0, step=0.01, format="%.4f")
                quotas = c3.number_input("Quotas/ações", 0.0, step=1.0)
                if st.form_submit_button("Salvar participação"):
                    tipo = cand.loc[cand["doc"] == titular, "tipo"].iloc[0]
                    db.upsert("participacoes", {"titular_doc": titular, "titular_tipo": tipo, "cnpj_investida": cnpj,
                                                "nome_investida": razao, "percentual": pct, "qtd_quotas": quotas},
                              chaves=["titular_doc", "cnpj_investida"])
                    db.auditar(usuario, "salvar_participacao", f"{fmt_doc(titular)} em {fmt_cnpj(cnpj)} {pct}%")
                    ui.avisar("Participação registrada. Valores de mercado em Ativos e participações.")
                    st.rerun()

            st.divider()
            st.markdown("##### Documentos da empresa")
            ui.anexos(cnpj, "PJ", "EMPRESA", None,
                      ["Contrato/estatuto social", "Última alteração contratual", "Cartão CNPJ", "Balanço / DRE",
                       "Balancete", "Certidões negativas", "Acordo de sócios", "Outros"], chave=f"docpj_{cnpj}")

with aba_lista:
    if pj.empty:
        st.info("Nenhuma empresa cadastrada.")
    else:
        part = db.ler("participacoes", {"cnpj_investida": pj["cnpj"].tolist()})
        mapa = ui.mapa_nomes(gid)
        socios = part.groupby("cnpj_investida").apply(
            lambda g: ", ".join(f"{mapa.get(r.titular_doc, fmt_doc(r.titular_doc))} ({num(r.percentual):.2f}%)"
                                for r in g.itertuples()), include_groups=False).to_dict() if not part.empty else {}
        tab = pd.DataFrame({
            "Razão social": pj["razao_social"], "CNPJ": pj["cnpj"].map(fmt_cnpj), "Situação": pj["situacao"],
            "Abertura": pj["data_abertura"], "Atividade": pj["cnae_descricao"], "Município/UF":
                pj["municipio"].fillna("") + "/" + pj["uf"].fillna(""), "Regime": pj["regime_tributario"],
            "Capital social": pj["capital_social"], "Sócios do grupo": pj["cnpj"].map(lambda c: socios.get(c, "—")),
            "Consultado em": pj["consultado_em"]})
        ui.tabela_brl(tab, colunas_moeda=["Capital social"], colunas_data=["Abertura", "Consultado em"])
        inativas = pj[pj["situacao"].map(lambda x: not vazio(x) and str(x).strip().upper() != "ATIVA")]
        if not inativas.empty:
            st.warning("Empresas com situação diferente de ATIVA: " + ", ".join(inativas["razao_social"]))
        if st.button("🔄 Atualizar todos os CNPJs na Receita"):
            prog = st.progress(0.0)
            falhas = []
            for i, c in enumerate(pj["cnpj"].tolist(), 1):
                dados, erros = receita.consultar_cnpj(c)
                if dados:
                    reg = receita.para_registro(c, dados)
                    reg["consultado_em"] = datetime.now()
                    reg["grupo_id"] = gid
                    db.upsert("pessoas_juridicas", reg)
                else:
                    falhas.append(fmt_cnpj(c))
                prog.progress(i / len(pj))
            db.auditar(usuario, "atualizar_cnpjs", f"{len(pj)} consultados, {len(falhas)} falhas")
            ui.avisar("Atualização concluída." + (f" Falharam: {', '.join(falhas)}" if falhas else ""))
            st.rerun()
