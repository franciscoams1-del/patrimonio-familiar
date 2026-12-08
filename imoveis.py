"""Imóveis do grupo (chave = CPF/CNPJ + matrícula), depreciação CPC 27/28, conformidade e laudos."""
from datetime import date, datetime

import pandas as pd
import streamlit as st

from core import auth, db, ui
from core.depreciacao import CLASSIFICACOES, depreciacao_imovel
from core.utils import brl, brl_mi, fmt_doc, num, para_data, txt

gid = ui.exigir_grupo()
ui.cabecalho("Imóveis", f"{ui.nome_grupo(gid)} · imóveis de propriedade dos CPFs e CNPJs do grupo")
usuario = st.session_state["usuario"]["username"]
editor = auth.pode_editar()

ORGAOS = ["Prefeitura", "Estado", "IBAMA", "Vigilância Sanitária", "Defesa Civil", "Corpo de Bombeiros"]
STATUS_CONF = ["", "Conforme", "Pendente", "Em andamento", "Vencido", "Não se aplica"]
TIPOS = ["", "Residencial", "Comercial", "Sala / escritório", "Loja", "Galpão / industrial", "Rural", "Terreno",
         "Misto", "Outro"]
USOS = ["", "Uso próprio", "Locado", "Vago", "Em obras", "Comodato", "Outro"]
CATEGORIAS = ["Laudo de avaliação de mercado", "Laudo de valor patrimonial", "Matrícula atualizada"] + \
             [f"Parecer de conformidade – {o}" for o in ORGAOS] + ["Carnê de IPTU", "Contrato de locação",
                                                                  "Habite-se", "Outros"]

tit = db.titulares_do_grupo(gid)
if tit.empty:
    st.info("Cadastre pessoas e empresas do grupo antes dos imóveis.")
    st.stop()
nomes = dict(zip(tit["doc"], tit["nome"]))
tipos_doc = dict(zip(tit["doc"], tit["tipo"]))
im = db.ler("imoveis", {"titular_doc": tit["doc"].tolist()}, ordem=["titular_doc", "matricula"])
conf = db.ler("conformidades", {"titular_doc": tit["doc"].tolist()}) if not im.empty else pd.DataFrame()
hoje = date.today()


def _pend(doc, mat) -> int:
    if conf.empty:
        return 0
    c = conf[(conf["titular_doc"] == doc) & (conf["matricula"] == mat)]
    ruins = c["status"].isin(["Pendente", "Vencido", "Em andamento"])
    vencidos = c["validade"].map(lambda d: para_data(d) is not None and para_data(d) < hoje) & (c["status"] != "Não se aplica")
    return int((ruins | vencidos).sum())


aba_lista, aba_cad = st.tabs(["Relação de imóveis", "Cadastrar / editar imóvel"])

with aba_lista:
    if im.empty:
        st.info("Nenhum imóvel cadastrado.")
    else:
        linhas = []
        for _, r in im.iterrows():
            dep = depreciacao_imovel(r["valor_aquisicao"], r["parcela_terreno"], r["vida_util_anos"],
                                     r["valor_residual_pct"], r["data_aquisicao"], hoje, r["classificacao_contabil"],
                                     r["valor_laudo"])
            p = num(r["percentual_propriedade"], 100) / 100
            mercado_v = dep["valor_mercado"]
            linhas.append({
                "Proprietário": nomes.get(r["titular_doc"]), "CPF/CNPJ": fmt_doc(r["titular_doc"]),
                "Matrícula": r["matricula"], "Tipo": r["tipo"], "Endereço": f"{txt(r['endereco'])} – {txt(r['municipio'])}/{txt(r['uf'])}",
                "Área constr. (m²)": r["area_construida"], "% propriedade": num(r["percentual_propriedade"], 100),
                "Custo de aquisição": r["valor_aquisicao"], "Depreciação acumulada": dep["depreciacao_acumulada"],
                "Valor contábil": dep["valor_contabil"], "Laudo de mercado": mercado_v, "Data do laudo": r["data_laudo"],
                "Valor considerado (× %)": (mercado_v or dep["valor_contabil"]) * p,
                "Custo anual (IPTU+cond.+outros)": num(r["iptu_anual"]) + num(r["condominio_anual"]) + num(r["outras_despesas_anual"]),
                "Aluguel anual": num(r["receita_aluguel_mensal"]) * 12,
                "Pendências de conformidade": _pend(r["titular_doc"], r["matricula"]),
            })
        tab = pd.DataFrame(linhas)
        k1, k2, k3, k4, k5 = st.columns(5)
        ui.kpi(k1, "Valor considerado", tab["Valor considerado (× %)"].sum(), "Laudo de mercado (ou contábil) × % de propriedade")
        ui.kpi(k2, "Valor contábil", tab["Valor contábil"].sum())
        ui.kpi(k3, "Custo anual de manutenção", tab["Custo anual (IPTU+cond.+outros)"].sum())
        ui.kpi(k4, "Receita anual de aluguel", tab["Aluguel anual"].sum())
        k5.metric("Pendências de conformidade", int(tab["Pendências de conformidade"].sum()), border=True)
        ui.tabela_brl(tab, colunas_moeda=["Custo de aquisição", "Depreciação acumulada", "Valor contábil", "Laudo de mercado",
                                          "Valor considerado (× %)", "Custo anual (IPTU+cond.+outros)", "Aluguel anual"],
                      colunas_pct=["% propriedade"], colunas_data=["Data do laudo"])
        laudos_velhos = tab[tab["Data do laudo"].map(lambda d: para_data(d) is None or (hoje - para_data(d)).days > 365)]
        if not laudos_velhos.empty:
            st.warning("Laudo de mercado ausente ou com mais de 12 meses: " +
                       ", ".join(f"mat. {m}" for m in laudos_velhos["Matrícula"]))
        if not conf.empty:
            st.markdown("##### Matriz de conformidade")
            mat = conf.assign(Imóvel=conf["matricula"]).pivot_table(index="Imóvel", columns="orgao", values="status",
                                                                     aggfunc="first")
            mat = mat.reindex(columns=[o for o in ORGAOS if o in mat.columns]).fillna("—")
            cores = {"Conforme": "background-color:#e6f4ea", "Pendente": "background-color:#fde8e8",
                     "Vencido": "background-color:#fde8e8", "Em andamento": "background-color:#fff4e0"}
            st.dataframe(mat.style.map(lambda v: cores.get(v, "")), width="stretch")

with aba_cad:
    chaves = [f"{r.titular_doc}|{r.matricula}" for r in im.itertuples()] if not im.empty else []
    if "_im_sel_proximo" in st.session_state:
        st.session_state["im_sel"] = st.session_state.pop("_im_sel_proximo")
    sel = st.selectbox("Imóvel", ["__novo__"] + chaves, key="im_sel",
                       format_func=lambda k: "➕ Novo imóvel" if k == "__novo__" else
                       f"Matrícula {k.split('|')[1]} — {nomes.get(k.split('|')[0], '')}")
    novo = sel == "__novo__"
    reg = {} if novo else (db.um("imoveis", {"titular_doc": sel.split("|")[0], "matricula": sel.split("|")[1]}) or {})
    k = sel.replace("|", "_")

    st.markdown("##### Identificação (chave: CPF/CNPJ + matrícula)")
    c1, c2, c3, c4 = st.columns([2.2, 1, 1.6, 0.8])
    docs = tit["doc"].tolist()
    titular = c1.selectbox("Proprietário", docs, index=docs.index(reg["titular_doc"]) if reg.get("titular_doc") in docs else 0,
                           format_func=lambda d: tit.loc[tit["doc"] == d, "rotulo"].iloc[0], disabled=not novo,
                           key=f"tit_{k}")
    matricula = c2.text_input("Matrícula *", txt(reg.get("matricula")), disabled=not novo, key=f"mat_{k}")
    cartorio = c3.text_input("Cartório de registro", txt(reg.get("cartorio")), key=f"cart_{k}")
    pct_prop = c4.number_input("% propriedade", 0.0, 100.0, float(num(reg.get("percentual_propriedade"), 100.0)),
                               step=1.0, key=f"pct_{k}")
    c1, c2, c3 = st.columns(3)
    tipo = c1.selectbox("Tipo", TIPOS, index=TIPOS.index(txt(reg.get("tipo"))) if txt(reg.get("tipo")) in TIPOS else 0,
                        key=f"tipo_{k}")
    uso = c2.selectbox("Uso", USOS, index=USOS.index(txt(reg.get("uso"))) if txt(reg.get("uso")) in USOS else 0,
                       key=f"uso_{k}")
    iptu_insc = c3.text_input("Inscrição IPTU / CCIR", txt(reg.get("inscricao_iptu")), key=f"insc_{k}")
    c1, c2, c3, c4 = st.columns([3, 1.5, 0.6, 1])
    endereco = c1.text_input("Endereço", txt(reg.get("endereco")), key=f"end_{k}")
    municipio = c2.text_input("Município", txt(reg.get("municipio")), key=f"mun_{k}")
    uf = c3.text_input("UF", txt(reg.get("uf")), max_chars=2, key=f"uf_{k}")
    cep = c4.text_input("CEP", txt(reg.get("cep")), key=f"cep_{k}")
    c1, c2, c3 = st.columns(3)
    a_terr = c1.number_input("Área do terreno (m²)", value=float(num(reg.get("area_terreno"))), step=1.0, key=f"at_{k}")
    a_const = c2.number_input("Área construída (m²)", value=float(num(reg.get("area_construida"))), step=1.0, key=f"ac_{k}")
    aluguel = c3.number_input("Aluguel mensal recebido (R$)", value=float(num(reg.get("receita_aluguel_mensal"))),
                              step=100.0, key=f"alu_{k}")
    caract = st.text_area("Características", txt(reg.get("caracteristicas")), key=f"car_{k}",
                          placeholder="Padrão construtivo, vagas, benfeitorias, estado de conservação, ônus na matrícula...")

    st.markdown("##### Valores, depreciação e laudo")
    c1, c2, c3, c4 = st.columns(4)
    classif = c1.selectbox("Classificação contábil", CLASSIFICACOES,
                           index=CLASSIFICACOES.index(reg["classificacao_contabil"]) if reg.get("classificacao_contabil") in CLASSIFICACOES else 0,
                           key=f"cls_{k}")
    d_aq = c2.date_input("Data de aquisição / início de uso", reg.get("data_aquisicao"), min_value=date(1900, 1, 1),
                         format="DD/MM/YYYY", key=f"daq_{k}")
    v_aq = c3.number_input("Custo de aquisição (R$)", value=float(num(reg.get("valor_aquisicao"))), step=1000.0, key=f"vaq_{k}")
    terreno = c4.number_input("Parcela do terreno (R$, não deprecia)", value=float(num(reg.get("parcela_terreno"))),
                              step=1000.0, key=f"ter_{k}")
    c1, c2, c3, c4 = st.columns(4)
    vida = c1.number_input("Vida útil (anos)", 1.0, 100.0, float(num(reg.get("vida_util_anos"), 25.0)), step=1.0,
                           key=f"vida_{k}", help="25 anos = taxa fiscal de 4% a.a. para edificações; ajuste à vida útil "
                                                 "econômica estimada (CPC 27, item 57).")
    resid = c2.number_input("Valor residual (% da edificação)", 0.0, 100.0, float(num(reg.get("valor_residual_pct"))),
                            step=1.0, key=f"res_{k}")
    v_laudo = c3.number_input("Último laudo de mercado (R$)", value=float(num(reg.get("valor_laudo"))), step=1000.0,
                              key=f"vl_{k}")
    d_laudo = c4.date_input("Data do laudo", reg.get("data_laudo"), format="DD/MM/YYYY", key=f"dl_{k}")
    avaliador = st.text_input("Avaliador / empresa do laudo", txt(reg.get("avaliador")), key=f"aval_{k}")

    dep = depreciacao_imovel(v_aq, terreno, vida, resid, d_aq, hoje, classif, v_laudo or None)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Depreciação mensal", brl(dep["depreciacao_mensal"]), border=True)
    c2.metric("Depreciação acumulada", brl_mi(dep["depreciacao_acumulada"]), border=True)
    c3.metric("Valor contábil", brl_mi(dep["valor_contabil"]), border=True)
    c4.metric("Mais-valia (laudo − contábil)", brl_mi(dep["mais_valia"]) if dep["mais_valia"] is not None else "—", border=True)
    c5.metric("Meses depreciados / restantes", f"{dep['meses_depreciados']} / {dep['meses_restantes'] if dep['meses_restantes'] is not None else '—'}",
              border=True)
    if dep["valor_justo"]:
        st.caption("Propriedade para investimento ao valor justo (CPC 28): não há depreciação; o valor contábil é o laudo.")
    else:
        st.caption(f"CPC 27 — método linear: (custo {brl(v_aq)} − terreno {brl(terreno)} − residual {brl(dep['valor_residual'])}) "
                   f"÷ {vida:.0f} anos = {brl(dep['depreciacao_anual'])}/ano. O terreno não é depreciado.")
    if dep["indicativo_impairment"]:
        st.warning(f"Laudo abaixo do valor contábil: indicativo de perda por redução ao valor recuperável (CPC 01) de "
                   f"{brl(dep['indicativo_impairment'])}.")

    st.markdown("##### Despesas anuais")
    c1, c2, c3 = st.columns(3)
    iptu = c1.number_input("IPTU / ITR anual (R$)", value=float(num(reg.get("iptu_anual"))), step=100.0, key=f"iptu_{k}")
    condo = c2.number_input("Condomínio anual (R$)", value=float(num(reg.get("condominio_anual"))), step=100.0, key=f"cond_{k}")
    outras = c3.number_input("Outras despesas anuais (R$)", value=float(num(reg.get("outras_despesas_anual"))), step=100.0,
                             key=f"out_{k}")
    desc_outras = st.text_input("Descrição das outras despesas", txt(reg.get("descricao_outras_despesas")), key=f"dout_{k}",
                                placeholder="Seguro, manutenção, taxa de lixo, vigilância...")
    obs = st.text_area("Observações", txt(reg.get("observacoes")), key=f"obs_{k}")

    if editor:
        c1, c2, _ = st.columns([1, 1, 3])
        if c1.button("💾 Salvar imóvel", type="primary", key=f"salvar_{k}"):
            mat_limpa = matricula.strip()
            if not mat_limpa:
                st.error("Informe a matrícula.")
            elif novo and db.um("imoveis", {"titular_doc": titular, "matricula": mat_limpa}):
                st.error("Já existe imóvel com esta matrícula para este proprietário.")
            else:
                db.upsert("imoveis", {
                    "titular_doc": titular, "matricula": mat_limpa, "titular_tipo": tipos_doc[titular], "cartorio": cartorio,
                    "percentual_propriedade": pct_prop, "tipo": tipo or None, "caracteristicas": caract,
                    "endereco": endereco, "municipio": municipio, "uf": uf.upper(), "cep": cep, "area_terreno": a_terr,
                    "area_construida": a_const, "inscricao_iptu": iptu_insc, "uso": uso or None,
                    "receita_aluguel_mensal": aluguel, "classificacao_contabil": classif, "data_aquisicao": d_aq,
                    "valor_aquisicao": v_aq, "parcela_terreno": terreno, "vida_util_anos": vida,
                    "valor_residual_pct": resid, "valor_laudo": v_laudo or None, "data_laudo": d_laudo,
                    "avaliador": avaliador, "iptu_anual": iptu, "condominio_anual": condo,
                    "outras_despesas_anual": outras, "descricao_outras_despesas": desc_outras, "observacoes": obs,
                    "atualizado_em": datetime.now()})
                if novo:
                    db.inserir_varios("conformidades", [{"titular_doc": titular, "matricula": mat_limpa, "orgao": o,
                                                         "status": ""} for o in ORGAOS])
                db.auditar(usuario, "salvar_imovel", f"{fmt_doc(titular)} mat. {mat_limpa}")
                st.session_state["_im_sel_proximo"] = f"{titular}|{mat_limpa}"
                ui.avisar("Imóvel salvo.")
                st.rerun()
        if not novo and c2.button("🗑 Excluir imóvel", key=f"exc_{k}"):
            st.session_state["conf_exc_im"] = sel
        if st.session_state.get("conf_exc_im") == sel:
            st.warning("Confirma a exclusão do imóvel, da conformidade e dos documentos anexos?")
            if st.button("Confirmar exclusão", type="primary", key=f"conf_{k}"):
                d, m = sel.split("|")
                db.apagar("conformidades", {"titular_doc": d, "matricula": m})
                db.apagar("documentos", {"titular_doc": d, "entidade": "IMOVEL", "referencia": m})
                db.apagar("imoveis", {"titular_doc": d, "matricula": m})
                db.auditar(usuario, "excluir_imovel", f"{fmt_doc(d)} mat. {m}")
                st.session_state.pop("conf_exc_im", None)
                st.session_state["_im_sel_proximo"] = "__novo__"
                st.rerun()

    if not novo:
        d, m = sel.split("|")
        st.divider()
        st.markdown("##### Conformidade regulatória")
        atual = db.ler("conformidades", {"titular_doc": d, "matricula": m})
        base = pd.DataFrame({"orgao": ORGAOS})
        if not atual.empty:
            base = base.merge(atual[["orgao", "status", "validade", "documento_ref", "observacoes"]], on="orgao", how="left")
        for col in ("status", "documento_ref", "observacoes"):
            if col not in base.columns:
                base[col] = None
            base[col] = base[col].astype("object").where(base[col].notna(), None)
        if "validade" not in base.columns:
            base["validade"] = None
        base["validade"] = base["validade"].map(para_data)
        ed = ui.editor_salvar(base[["orgao", "status", "validade", "documento_ref", "observacoes"]], f"conf_{k}",
                              num_rows="fixed", column_config={
                                  "orgao": st.column_config.TextColumn("Órgão", disabled=True),
                                  "status": st.column_config.SelectboxColumn("Status", options=STATUS_CONF),
                                  "validade": st.column_config.DateColumn("Validade", format="DD/MM/YYYY"),
                                  "documento_ref": st.column_config.TextColumn("Documento (alvará, AVCB, licença...)"),
                                  "observacoes": st.column_config.TextColumn("Observações", width="large")})
        if editor and st.button("💾 Salvar conformidade", key=f"sconf_{k}"):
            db.substituir("conformidades", {"titular_doc": d, "matricula": m}, ed.to_dict("records"))
            db.auditar(usuario, "salvar_conformidade", f"{fmt_doc(d)} mat. {m}")
            ui.avisar("Conformidade salva.")
            st.rerun()
        st.markdown("##### Laudos e pareceres (PDF ou Excel)")
        ui.anexos(d, tipos_doc.get(d, "PF"), "IMOVEL", m, CATEGORIAS, chave=f"anx_im_{k}")
