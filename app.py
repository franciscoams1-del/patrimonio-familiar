"""
Acompanhamento Patrimonial de Grupos Familiares
Ponto de entrada do Streamlit:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="Acompanhamento Patrimonial", page_icon="🏛️", layout="wide",
                   initial_sidebar_state="expanded")

from core import auth, db, ui  # noqa: E402

db.init_db()
ui.aplicar_estilo()

usuario = auth.usuario_atual()
if not usuario:
    auth.tela_login()
    st.stop()

if usuario.get("trocar_senha"):
    auth.tela_troca_obrigatoria(usuario)
    st.stop()

# Grupos permitidos são relidos a cada execução (o admin pode mudar acessos)
usuario["grupos"] = auth.grupos_permitidos(usuario)

with st.sidebar:
    st.markdown(f"### 🏛️ Patrimônio\n**{usuario['nome']}**  \n"
                f"<span class='small'>{auth.PAPEIS.get(usuario['papel'], usuario['papel'])}</span>",
                unsafe_allow_html=True)
    grupos = db.ler("grupos", {"id": usuario["grupos"]}, ordem=["nome"]) if usuario["grupos"] else None
    if grupos is not None and not grupos.empty:
        ids = grupos["id"].astype(int).tolist()
        nomes = dict(zip(ids, grupos["nome"]))
        atual = st.session_state.get("grupo_id")
        idx = ids.index(atual) if atual in ids else 0
        st.session_state["grupo_id"] = st.selectbox("Grupo familiar", ids, index=idx,
                                                    format_func=lambda i: nomes[i])
    else:
        st.session_state["grupo_id"] = None
        st.caption("Nenhum grupo familiar atribuído.")

editor = auth.pode_editar()
P = lambda arq, titulo, icone: st.Page(f"views/{arq}.py", title=titulo, icon=icone)  # noqa: E731

paginas = {
    "Família": [P("painel", "Painel da família", "🏠")]
               + ([P("pessoas", "Pessoas físicas (CPF)", "👤"),
                   P("empresas", "Empresas (CNPJ)", "🏢")] if editor else []),
    "Patrimônio": [
        P("ativos", "Ativos e participações", "💼"),
        P("aplicacoes", "Aplicações financeiras", "📈"),
        P("imoveis", "Imóveis", "🏘️"),
        P("analise_empresas", "Balanço, DRE e valuation", "📊"),
    ],
    "Passivos e riscos": [
        P("endividamento", "Endividamento", "🏦"),
        P("credito_processos", "Crédito e processos", "⚖️"),
    ],
    "Relatórios": [P("relatorio_mensal", "Relatório mensal", "📑")],
    "Conta": [P("minha_conta", "Minha conta", "🔑")]
             + ([P("admin", "Administração", "⚙️")] if auth.eh_admin() else []),
}

nav = st.navigation(paginas)

with st.sidebar:
    st.divider()
    if st.button("Sair", width="stretch"):
        auth.sair()
        st.rerun()

ui.mostrar_aviso()
nav.run()
