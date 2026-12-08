"""Login, senhas e permissões.

Perfis:
- admin   : vê e edita tudo, gerencia usuários, grupos, backup e configurações.
            (Alterar o código é feito no GitHub; só o administrador deve ter
            acesso ao repositório.)
- gestor  : gestor da conta – edita os grupos familiares atribuídos a ele.
- cliente : membro da família – só consulta os grupos atribuídos a ele.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets as _secrets
from datetime import datetime, timedelta

import streamlit as st

from core import db

PAPEIS = {"admin": "Administrador", "gestor": "Gestor da conta", "cliente": "Cliente"}
MAX_TENTATIVAS = 5
BLOQUEIO_MIN = 15
SESSAO_MIN = 60
ITERACOES = 260_000


# ---------------------------------------------------------------------------
# Senhas (PBKDF2-SHA256 com sal; nunca guardamos a senha em texto)
# ---------------------------------------------------------------------------
def hash_senha(senha: str) -> str:
    sal = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, ITERACOES)
    return f"pbkdf2_sha256${ITERACOES}${sal.hex()}${h.hex()}"


def confere_senha(senha: str, armazenado: str) -> bool:
    try:
        _, it, sal, h = armazenado.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), int(it))
        return hmac.compare_digest(calc.hex(), h)
    except Exception:
        return False


def senha_forte(senha: str) -> str | None:
    """Retorna mensagem de erro ou None se a senha for aceitável."""
    if len(senha) < 10:
        return "A senha precisa ter pelo menos 10 caracteres."
    if not any(c.isdigit() for c in senha) or not any(c.isalpha() for c in senha):
        return "Use letras e números."
    return None


def gerar_senha_temporaria() -> str:
    alfabeto = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
    while True:
        s = "".join(_secrets.choice(alfabeto) for _ in range(12))
        if any(c.isdigit() for c in s) and any(c.isalpha() for c in s):
            return s


# ---------------------------------------------------------------------------
# Usuário administrador inicial (vem dos secrets)
# ---------------------------------------------------------------------------
def _secret(nome: str, padrao=None):
    try:
        return st.secrets.get(nome, os.environ.get(nome, padrao))
    except Exception:
        return os.environ.get(nome, padrao)


def garantir_admin() -> str | None:
    """Cria o administrador na primeira execução. Retorna mensagem de erro, se houver."""
    if db.contar("usuarios", {"papel": "admin"}) > 0:
        return None
    usuario = _secret("ADMIN_USER", "admin")
    senha = _secret("ADMIN_PASSWORD")
    if not senha:
        return ("Nenhum administrador cadastrado. Defina ADMIN_USER e ADMIN_PASSWORD "
                "nos *secrets* do Streamlit (veja o README) e recarregue a página.")
    db.upsert("usuarios", {
        "username": usuario, "nome": "Administrador", "senha_hash": hash_senha(senha),
        "papel": "admin", "ativo": True, "trocar_senha": False, "tentativas": 0,
        "criado_em": datetime.now(),
    })
    db.auditar(usuario, "criar_admin_inicial", "Administrador criado a partir dos secrets")
    return None


# ---------------------------------------------------------------------------
# Sessão
# ---------------------------------------------------------------------------
def usuario_atual() -> dict | None:
    u = st.session_state.get("usuario")
    if not u:
        return None
    ultimo = st.session_state.get("ultimo_uso")
    if ultimo and datetime.now() - ultimo > timedelta(minutes=SESSAO_MIN):
        sair("Sessão expirada por inatividade. Entre novamente.")
        return None
    st.session_state["ultimo_uso"] = datetime.now()
    return u


def grupos_permitidos(u: dict) -> list[int]:
    if u["papel"] == "admin":
        df = db.ler("grupos", colunas=["id"])
    else:
        df = db.ler("usuario_grupo", {"username": u["username"]}, colunas=["grupo_id"])
        df = df.rename(columns={"grupo_id": "id"})
    return [int(x) for x in df["id"].tolist()]


def entrar(usuario: str, senha: str) -> tuple[bool, str]:
    usuario = (usuario or "").strip()
    reg = db.um("usuarios", {"username": usuario})
    if not reg or not reg.get("ativo"):
        db.auditar(usuario, "login_falhou", "usuário inexistente ou inativo")
        return False, "Usuário ou senha inválidos."
    bloqueado = reg.get("bloqueado_ate")
    if bloqueado and bloqueado > datetime.now():
        return False, f"Acesso bloqueado temporariamente. Tente após {bloqueado:%H:%M}."
    if not confere_senha(senha or "", reg["senha_hash"]):
        tent = int(reg.get("tentativas") or 0) + 1
        vals = {"tentativas": tent}
        if tent >= MAX_TENTATIVAS:
            vals = {"tentativas": 0, "bloqueado_ate": datetime.now() + timedelta(minutes=BLOQUEIO_MIN)}
        db.atualizar("usuarios", {"username": usuario}, vals)
        db.auditar(usuario, "login_falhou", f"tentativa {tent}")
        return False, "Usuário ou senha inválidos."
    db.atualizar("usuarios", {"username": usuario},
                 {"tentativas": 0, "bloqueado_ate": None, "ultimo_login": datetime.now()})
    u = {"username": reg["username"], "nome": reg.get("nome") or reg["username"],
         "papel": reg["papel"], "trocar_senha": bool(reg.get("trocar_senha"))}
    u["grupos"] = grupos_permitidos(u)
    st.session_state["usuario"] = u
    st.session_state["ultimo_uso"] = datetime.now()
    db.auditar(usuario, "login", PAPEIS.get(reg["papel"], reg["papel"]))
    return True, ""


def sair(msg: str | None = None) -> None:
    u = st.session_state.get("usuario")
    if u:
        db.auditar(u["username"], "logout", "")
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    if msg:
        st.session_state["msg_login"] = msg


def trocar_senha(username: str, senha_atual: str | None, nova: str, conferir_atual: bool = True) -> str | None:
    reg = db.um("usuarios", {"username": username})
    if not reg:
        return "Usuário não encontrado."
    if conferir_atual and not confere_senha(senha_atual or "", reg["senha_hash"]):
        return "Senha atual incorreta."
    erro = senha_forte(nova)
    if erro:
        return erro
    db.atualizar("usuarios", {"username": username},
                 {"senha_hash": hash_senha(nova), "trocar_senha": False})
    db.auditar(username, "trocar_senha", "")
    return None


# ---------------------------------------------------------------------------
# Permissões
# ---------------------------------------------------------------------------
def papel() -> str:
    u = st.session_state.get("usuario") or {}
    return u.get("papel", "")


def pode_editar() -> bool:
    return papel() in ("admin", "gestor")


def eh_admin() -> bool:
    return papel() == "admin"


def exigir_edicao() -> bool:
    """Mostra aviso de somente leitura e retorna False para clientes."""
    if not pode_editar():
        st.info("🔒 Seu perfil é de consulta. Alterações são feitas pelo gestor da conta.")
        return False
    return True


# ---------------------------------------------------------------------------
# Tela de login
# ---------------------------------------------------------------------------
def tela_login() -> None:
    erro_admin = garantir_admin()
    _, meio, _ = st.columns([1, 1.2, 1])
    with meio:
        st.markdown("<div style='height:6vh'></div>", unsafe_allow_html=True)
        st.markdown("## Acompanhamento Patrimonial")
        st.caption("Ativos, passivos e riscos do grupo familiar — acesso restrito")
        if erro_admin:
            st.error(erro_admin)
            return
        if st.session_state.get("msg_login"):
            st.warning(st.session_state.pop("msg_login"))
        with st.form("login"):
            usuario = st.text_input("Usuário")
            senha = st.text_input("Senha", type="password")
            ok = st.form_submit_button("Entrar", type="primary", width="stretch")
        if ok:
            sucesso, msg = entrar(usuario, senha)
            if sucesso:
                st.rerun()
            else:
                st.error(msg)


def tela_troca_obrigatoria(u: dict) -> None:
    _, meio, _ = st.columns([1, 1.2, 1])
    with meio:
        st.markdown("## Defina uma nova senha")
        st.caption("Por segurança, troque a senha temporária no primeiro acesso.")
        with st.form("troca"):
            atual = st.text_input("Senha temporária", type="password")
            nova = st.text_input("Nova senha (mín. 10 caracteres, letras e números)", type="password")
            conf = st.text_input("Confirme a nova senha", type="password")
            ok = st.form_submit_button("Salvar", type="primary", width="stretch")
        if ok:
            if nova != conf:
                st.error("As senhas não conferem.")
                return
            erro = trocar_senha(u["username"], atual, nova)
            if erro:
                st.error(erro)
            else:
                st.session_state["usuario"]["trocar_senha"] = False
                st.success("Senha alterada.")
                st.rerun()
