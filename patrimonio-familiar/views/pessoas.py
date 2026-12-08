"""Cadastro de pessoas físicas (chave = CPF) e vínculos familiares."""
from datetime import date, datetime

import pandas as pd
import streamlit as st

from core import auth, db, familia, ui
from core.utils import cpf_valido, fmt_cpf, idade, so_digitos, txt, vazio

if not auth.exigir_edicao():
    st.stop()
gid = ui.exigir_grupo()
ui.cabecalho("Pessoas físicas (CPF)",
             f"{ui.nome_grupo(gid)} · cadastro dos membros e dos vínculos entre os CPFs")

ESTADOS_CIVIS = ["", "Solteiro(a)", "Casado(a)", "União estável", "Divorciado(a)", "Separado(a)", "Viúvo(a)"]
REGIMES = ["", "Comunhão parcial de bens", "Comunhão universal de bens", "Separação convencional de bens",
           "Separação obrigatória de bens", "Participação final nos aquestos", "Não se aplica"]
SEXOS = ["", "Feminino", "Masculino", "Outro"]
UFS = ["", "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE",
       "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO", "EX"]

usuario = st.session_state["usuario"]["username"]
pf = db.ler("pessoas_fisicas", {"grupo_id": gid}, ordem=["nome"])
nomes = dict(zip(pf["cpf"], pf["nome"]))
v = familia.vinculos_grupo(gid)

aba_cad, aba_lista, aba_arvore = st.tabs(["Cadastrar / editar", "Membros e vínculos", "Árvore familiar"])


def _idx(lista, valor):
    valor = txt(valor)
    return lista.index(valor) if valor in lista else 0


def _criar_minimo(cpf: str, nome: str, nasc=None) -> str | None:
    """Cria cadastro mínimo (CPF + nome) para completar depois. Retorna erro ou None."""
    cpf = so_digitos(cpf)
    if not cpf_valido(cpf):
        return f"CPF inválido: {fmt_cpf(cpf) or '(vazio)'}"
    if not nome.strip():
        return f"Informe o nome para o CPF {fmt_cpf(cpf)}"
    existente = db.um("pessoas_fisicas", {"cpf": cpf})
    if existente:
        if existente["grupo_id"] != gid:
            return f"O CPF {fmt_cpf(cpf)} já está cadastrado em outro grupo familiar."
        return None
    db.inserir("pessoas_fisicas", {"cpf": cpf, "grupo_id": gid, "nome": nome.strip(), "data_nascimento": nasc,
                                   "nacionalidade": "Brasileira", "atualizado_em": datetime.now(),
                                   "atualizado_por": usuario})
    return None


with aba_cad:
    if "_pf_sel_proximo" in st.session_state:
        st.session_state["pf_sel"] = st.session_state.pop("_pf_sel_proximo")
    opcoes = ["__novo__"] + pf["cpf"].tolist()
    sel = st.selectbox("Pessoa", opcoes, key="pf_sel",
                       format_func=lambda c: "➕ Nova pessoa" if c == "__novo__" else f"{nomes[c]} — {fmt_cpf(c)}")
    novo = sel == "__novo__"
    reg = {} if novo else (db.um("pessoas_fisicas", {"cpf": sel}) or {})
    k = sel

    st.markdown("##### Dados cadastrais")
    c1, c2, c3, c4 = st.columns([1.2, 2.5, 1.2, 1])
    cpf_txt = c1.text_input("CPF *", value=fmt_cpf(reg.get("cpf", "")), disabled=not novo, key=f"cpf_{k}")
    nome = c2.text_input("Nome completo *", value=txt(reg.get("nome")), key=f"nome_{k}")
    nasc = c3.date_input("Data de nascimento", value=reg.get("data_nascimento"), min_value=date(1900, 1, 1),
                         max_value=date.today(), format="DD/MM/YYYY", key=f"nasc_{k}")
    c4.text_input("Idade", value=str(idade(nasc)) if nasc else "", disabled=True, key=f"idade_{k}")

    c1, c2, c3, c4 = st.columns(4)
    sexo = c1.selectbox("Sexo", SEXOS, index=_idx(SEXOS, reg.get("sexo")), key=f"sexo_{k}")
    rg = c2.text_input("RG", value=txt(reg.get("rg")), key=f"rg_{k}")
    orgao = c3.text_input("Órgão emissor", value=txt(reg.get("orgao_emissor")), key=f"org_{k}")
    falecido = c4.checkbox("Falecido(a)", value=bool(reg.get("falecido")), key=f"fal_{k}")

    c1, c2, c3 = st.columns(3)
    nacionalidade = c1.text_input("Nacionalidade vigente", value=txt(reg.get("nacionalidade"), "Brasileira"),
                                  key=f"nac_{k}")
    outras_nac = c2.text_input("Outras nacionalidades / cidadanias", value=txt(reg.get("outras_nacionalidades")),
                               key=f"onac_{k}")
    naturalidade = c3.text_input("Naturalidade (cidade/UF)", value=txt(reg.get("naturalidade")), key=f"natu_{k}")

    c1, c2 = st.columns(2)
    profissao = c1.text_input("Profissão", value=txt(reg.get("profissao")), key=f"prof_{k}")
    empregador = c2.text_input("Empregador / atividade principal", value=txt(reg.get("empregador")), key=f"emp_{k}")

    c1, c2 = st.columns(2)
    email = c1.text_input("E-mail", value=txt(reg.get("email")), key=f"mail_{k}")
    telefone = c2.text_input("Telefone", value=txt(reg.get("telefone")), key=f"tel_{k}")
    c1, c2, c3, c4 = st.columns([3, 1.5, 0.7, 1])
    endereco = c1.text_input("Endereço", value=txt(reg.get("endereco")), key=f"end_{k}")
    cidade = c2.text_input("Cidade", value=txt(reg.get("cidade")), key=f"cid_{k}")
    uf = c3.selectbox("UF", UFS, index=_idx(UFS, reg.get("uf")), key=f"uf_{k}")
    cep = c4.text_input("CEP", value=txt(reg.get("cep")), key=f"cep_{k}")

    st.markdown("##### Estado civil e cônjuge")
    c1, c2, c3, c4 = st.columns([1.2, 2, 1.2, 1])
    estado_civil = c1.selectbox("Estado civil", ESTADOS_CIVIS, index=_idx(ESTADOS_CIVIS, reg.get("estado_civil")),
                                key=f"ec_{k}")
    regime = c2.selectbox("Regime matrimonial de bens", REGIMES, index=_idx(REGIMES, reg.get("regime_bens")),
                          key=f"reg_{k}")
    data_cas = c3.date_input("Data do casamento / união", value=reg.get("data_casamento"), min_value=date(1900, 1, 1),
                             format="DD/MM/YYYY", key=f"dcas_{k}")
    pacto = c4.checkbox("Pacto antenupcial", value=bool(reg.get("pacto_antenupcial")), key=f"pacto_{k}")

    outros = [c for c in pf["cpf"].tolist() if c != sel]
    conj_atual = txt(reg.get("cpf_conjuge"))
    conj_opcoes = ["", *outros, "__outro__"]
    if conj_atual and conj_atual not in conj_opcoes:
        conj_opcoes.insert(1, conj_atual)
    rot_pessoa = lambda c: ("— sem cônjuge —" if c == "" else "➕ Cônjuge ainda não cadastrado (informar CPF)"  # noqa: E731
                            if c == "__outro__" else f"{nomes.get(c, '')} — {fmt_cpf(c)}")
    conj = st.selectbox("Cônjuge / companheiro(a)", conj_opcoes, index=_idx(conj_opcoes, conj_atual),
                        format_func=rot_pessoa, key=f"conj_{k}")
    conj_cpf_novo, conj_nome_novo = "", ""
    if conj == "__outro__":
        c1, c2 = st.columns([1, 2])
        conj_cpf_novo = c1.text_input("CPF do cônjuge", key=f"ccpf_{k}")
        conj_nome_novo = c2.text_input("Nome do cônjuge", key=f"cnome_{k}")
        st.caption("O cônjuge será criado com cadastro mínimo, ligado a este grupo; complete os dados depois.")

    st.markdown("##### Pais e filhos (vínculos entre CPFs)")
    st.caption("Selecione pessoas já cadastradas — assim cada CPF é cadastrado uma única vez. "
               "Irmãos, avós e netos são deduzidos automaticamente.")
    pais_atuais = familia.pais_de(sel, v) if not novo else []
    filhos_atuais = familia.filhos_de(sel, v) if not novo else []
    c1, c2 = st.columns(2)
    pais_sel = c1.multiselect("Pai / mãe", outros, default=[p for p in pais_atuais if p in outros],
                              format_func=lambda c: f"{nomes.get(c, '')} — {fmt_cpf(c)}", key=f"pais_{k}")
    filhos_sel = c2.multiselect("Filhos", outros, default=[f for f in filhos_atuais if f in outros],
                                format_func=lambda c: f"{nomes.get(c, '')} — {fmt_cpf(c)}", key=f"filhos_{k}")
    st.markdown("<span class='small'>Filhos ainda não cadastrados (serão criados e ligados a este CPF):</span>",
                unsafe_allow_html=True)
    novos_filhos = st.data_editor(
        pd.DataFrame({"CPF": pd.Series(dtype="object"), "Nome": pd.Series(dtype="object"),
                      "Nascimento": pd.Series(dtype="object")}),
        num_rows="dynamic", hide_index=True, width="stretch", key=f"nf_{k}", placeholder="",
        column_config={"Nascimento": st.column_config.DateColumn(format="DD/MM/YYYY")})

    observacoes = st.text_area("Observações", value=txt(reg.get("observacoes")), key=f"obs_{k}")

    c1, c2, _ = st.columns([1, 1, 3])
    salvar = c1.button("💾 Salvar", type="primary", key=f"salvar_{k}")
    excluir = (not novo) and c2.button("🗑 Excluir pessoa", key=f"excluir_{k}")

    if salvar:
        erros = []
        cpf = so_digitos(cpf_txt) if novo else sel
        if not cpf_valido(cpf):
            erros.append("CPF inválido.")
        if not nome.strip():
            erros.append("Informe o nome.")
        if novo and db.um("pessoas_fisicas", {"cpf": cpf}):
            erros.append("Este CPF já está cadastrado. Selecione-o na lista para editar.")
        if set(pais_sel) & set(filhos_sel):
            erros.append("Uma pessoa não pode ser, ao mesmo tempo, pai/mãe e filho(a).")
        conj_final = None
        if conj == "__outro__":
            conj_final = so_digitos(conj_cpf_novo)
            if conj_final == cpf:
                erros.append("O cônjuge não pode ser a própria pessoa.")
        elif conj:
            conj_final = conj
        if conj_final and conj_final in set(pais_sel) | set(filhos_sel):
            erros.append("O cônjuge não pode ser pai/mãe ou filho(a).")
        nf = novos_filhos.dropna(how="all")
        nf = nf[nf["CPF"].map(lambda x: not vazio(x)) | nf["Nome"].map(lambda x: not vazio(x))]
        if erros:
            for e in erros:
                st.error(e)
        else:
            dados = {
                "cpf": cpf, "grupo_id": gid, "nome": nome.strip(), "data_nascimento": nasc, "sexo": sexo or None,
                "rg": rg, "orgao_emissor": orgao, "email": email, "telefone": telefone, "endereco": endereco,
                "cidade": cidade, "uf": uf or None, "cep": cep, "profissao": profissao, "empregador": empregador,
                "nacionalidade": nacionalidade, "outras_nacionalidades": outras_nac, "naturalidade": naturalidade,
                "estado_civil": estado_civil or None, "regime_bens": regime or None, "cpf_conjuge": conj_final,
                "data_casamento": data_cas, "pacto_antenupcial": pacto, "falecido": falecido,
                "observacoes": observacoes, "atualizado_em": datetime.now(), "atualizado_por": usuario,
            }
            # cônjuge novo: cria cadastro mínimo antes (chave estrangeira lógica)
            if conj == "__outro__":
                erro = _criar_minimo(conj_cpf_novo, conj_nome_novo)
                if erro:
                    st.error(erro)
                    st.stop()
            db.upsert("pessoas_fisicas", dados)

            # cônjuge: vínculo dos dois lados, desfazendo o anterior se mudou
            if conj_atual and conj_atual != conj_final:
                db.atualizar("pessoas_fisicas", {"cpf": conj_atual, "cpf_conjuge": cpf}, {"cpf_conjuge": None})
            if conj_final:
                espelho = {"cpf_conjuge": cpf}
                c_reg = db.um("pessoas_fisicas", {"cpf": conj_final}) or {}
                for campo, val in (("estado_civil", estado_civil), ("regime_bens", regime),
                                   ("data_casamento", data_cas), ("pacto_antenupcial", pacto)):
                    if val and vazio(c_reg.get(campo)):
                        espelho[campo] = val
                db.atualizar("pessoas_fisicas", {"cpf": conj_final}, espelho)

            # filhos novos
            for _, f in nf.iterrows():
                erro = _criar_minimo(txt(f["CPF"]), txt(f["Nome"]), f["Nascimento"] if not vazio(f["Nascimento"]) else None)
                if erro:
                    st.warning(erro)
                    continue
                filhos_sel.append(so_digitos(f["CPF"]))

            # pais: sincroniza
            for p in set(pais_atuais) - set(pais_sel):
                db.apagar("vinculos", {"cpf_origem": p, "cpf_destino": cpf, "tipo": "PAI_MAE"})
            for p in set(pais_sel) - set(pais_atuais):
                db.upsert("vinculos", {"cpf_origem": p, "cpf_destino": cpf, "tipo": "PAI_MAE"},
                          chaves=["cpf_origem", "cpf_destino", "tipo"])
            # filhos: sincroniza
            for f in set(filhos_atuais) - set(filhos_sel):
                db.apagar("vinculos", {"cpf_origem": cpf, "cpf_destino": f, "tipo": "PAI_MAE"})
            for f in set(filhos_sel) - set(filhos_atuais):
                db.upsert("vinculos", {"cpf_origem": cpf, "cpf_destino": f, "tipo": "PAI_MAE"},
                          chaves=["cpf_origem", "cpf_destino", "tipo"])
            db.auditar(usuario, "salvar_pessoa_fisica", f"{fmt_cpf(cpf)} {nome}")
            ui.avisar(f"{nome} salvo(a).")
            st.session_state["_pf_sel_proximo"] = cpf
            st.rerun()

    if excluir:
        st.session_state["confirmar_exclusao_pf"] = sel
    if st.session_state.get("confirmar_exclusao_pf") == sel and not novo:
        st.warning(f"Excluir **{nomes.get(sel)}**? Os vínculos familiares serão removidos. "
                   "Ativos, imóveis e dívidas ligados ao CPF continuam no banco.")
        c1, c2, _ = st.columns([1, 1, 4])
        if c1.button("Confirmar exclusão", type="primary"):
            db.atualizar("pessoas_fisicas", {"cpf_conjuge": sel}, {"cpf_conjuge": None})
            db.apagar("vinculos", {"cpf_origem": sel})
            db.apagar("vinculos", {"cpf_destino": sel})
            db.apagar("pessoas_fisicas", {"cpf": sel})
            db.auditar(usuario, "excluir_pessoa_fisica", fmt_cpf(sel))
            st.session_state.pop("confirmar_exclusao_pf", None)
            st.session_state["_pf_sel_proximo"] = "__novo__"
            st.rerun()
        if c2.button("Cancelar"):
            st.session_state.pop("confirmar_exclusao_pf", None)
            st.rerun()

    if not novo:
        st.divider()
        st.markdown("##### Documentos da pessoa")
        ui.anexos(sel, "PF", "PESSOA", None,
                  ["Documento de identidade", "Certidão de casamento", "Pacto antenupcial", "Comprovante de residência",
                   "Declaração de IR", "Outros"], chave=f"docpf_{sel}")

with aba_lista:
    tab = familia.tabela_membros(gid)
    if tab.empty:
        st.info("Nenhuma pessoa cadastrada neste grupo.")
    else:
        ui.tabela_brl(tab, colunas_data=["Nascimento"])
        st.download_button("Baixar lista (CSV)", tab.to_csv(index=False, sep=";").encode("utf-8-sig"),
                           file_name="membros_familia.csv", mime="text/csv")

with aba_arvore:
    dot = familia.arvore_dot(gid)
    if dot:
        st.graphviz_chart(dot, width="stretch")
        st.caption("Setas: pai/mãe → filho(a). Linha tracejada laranja: cônjuges (com o regime de bens).")
    else:
        st.info("Cadastre os membros para ver a árvore.")
