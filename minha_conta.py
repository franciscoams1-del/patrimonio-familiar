"""Troca de senha do próprio usuário."""
import streamlit as st

from core import auth, ui

u = st.session_state["usuario"]
ui.cabecalho("Minha conta", f"{u['nome']} · {auth.PAPEIS.get(u['papel'], u['papel'])}")

with st.form("trocar_senha", clear_on_submit=True):
    atual = st.text_input("Senha atual", type="password")
    nova = st.text_input("Nova senha (mín. 10 caracteres, letras e números)", type="password")
    conf = st.text_input("Confirme a nova senha", type="password")
    if st.form_submit_button("Alterar senha", type="primary"):
        if nova != conf:
            st.error("As senhas não conferem.")
        else:
            erro = auth.trocar_senha(u["username"], atual, nova)
            if erro:
                st.error(erro)
            else:
                st.success("Senha alterada.")

st.caption("A sessão expira após 60 minutos sem uso. Após 5 tentativas erradas, o acesso fica bloqueado por 15 minutos.")
