"""Administração: usuários e perfis, grupos familiares, backup, auditoria e configurações."""
import io
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime

import pandas as pd
import streamlit as st

from core import auth, db, mercado, ui

if not auth.eh_admin():
    st.error("Acesso restrito ao administrador.")
    st.stop()
ui.cabecalho("Administração", "Usuários, perfis de acesso, grupos familiares, backup e auditoria")
eu = st.session_state["usuario"]["username"]

aba_u, aba_g, aba_b, aba_a, aba_c = st.tabs(["Usuários", "Grupos familiares", "Backup e restauração", "Auditoria",
                                             "Configurações"])
grupos = db.ler("grupos", ordem=["nome"])
nomes_g = dict(zip(grupos["id"].astype(int), grupos["nome"])) if not grupos.empty else {}

# ---------------------------------------------------------------------------
with aba_u:
    us = db.ler("usuarios", ordem=["papel", "username"],
                colunas=["username", "nome", "email", "papel", "ativo", "ultimo_login", "bloqueado_ate", "criado_em"])
    ug = db.ler("usuario_grupo")
    if not us.empty:
        us["Grupos"] = us["username"].map(lambda u: ", ".join(nomes_g.get(int(g), "?") for g in
                                                               ug.loc[ug["username"] == u, "grupo_id"]) or
                                          ("todos" if us.loc[us["username"] == u, "papel"].iloc[0] == "admin" else "—"))
        us["Perfil"] = us["papel"].map(auth.PAPEIS)
        ui.tabela_brl(us[["username", "nome", "email", "Perfil", "Grupos", "ativo", "ultimo_login", "bloqueado_ate"]]
                      .rename(columns={"username": "Usuário", "nome": "Nome", "email": "E-mail", "ativo": "Ativo",
                                       "ultimo_login": "Último acesso", "bloqueado_ate": "Bloqueado até"}))
    st.info("**Perfis:** Cliente consulta os grupos atribuídos (somente leitura). Gestor da conta cadastra e edita os "
            "grupos atribuídos. Administrador gerencia tudo. Ninguém altera o código pela tela: o código fica no "
            "GitHub e só o administrador deve ter acesso ao repositório.")

    c1, c2 = st.columns(2)
    with c1, st.form("novo_usuario", clear_on_submit=True):
        st.markdown("**Novo usuário**")
        username = st.text_input("Usuário (login)").strip().lower()
        nome = st.text_input("Nome")
        email = st.text_input("E-mail")
        papel = st.selectbox("Perfil", list(auth.PAPEIS), format_func=auth.PAPEIS.get, index=2)
        gs = st.multiselect("Grupos familiares", list(nomes_g), format_func=nomes_g.get)
        if st.form_submit_button("Criar usuário", type="primary"):
            if not username or " " in username:
                st.error("Informe um login sem espaços.")
            elif db.um("usuarios", {"username": username}):
                st.error("Este login já existe.")
            else:
                temp = auth.gerar_senha_temporaria()
                db.inserir("usuarios", {"username": username, "nome": nome, "email": email, "papel": papel,
                                        "senha_hash": auth.hash_senha(temp), "ativo": True, "trocar_senha": True,
                                        "tentativas": 0, "criado_em": datetime.now()})
                for g in gs:
                    db.inserir("usuario_grupo", {"username": username, "grupo_id": g})
                db.auditar(eu, "criar_usuario", f"{username} ({papel})")
                st.session_state["senha_mostrar"] = (username, temp)
                st.rerun()
    if st.session_state.get("senha_mostrar"):
        u_, s_ = st.session_state["senha_mostrar"]
        c1.success(f"Senha temporária de **{u_}**: `{s_}`  \nEnvie por canal seguro. Ela será trocada no primeiro acesso.")
        if c1.button("Ok, já anotei"):
            st.session_state.pop("senha_mostrar")
            st.rerun()

    with c2:
        st.markdown("**Editar usuário**")
        if us.empty:
            st.caption("Sem usuários.")
        else:
            sel = st.selectbox("Usuário", us["username"].tolist(), key="adm_sel")
            reg = db.um("usuarios", {"username": sel})
            atuais = [int(g) for g in ug.loc[ug["username"] == sel, "grupo_id"]]
            with st.form(f"edit_{sel}"):
                nome_e = st.text_input("Nome", reg.get("nome") or "")
                email_e = st.text_input("E-mail", reg.get("email") or "")
                papel_e = st.selectbox("Perfil", list(auth.PAPEIS), index=list(auth.PAPEIS).index(reg["papel"]),
                                       format_func=auth.PAPEIS.get, disabled=sel == eu)
                gs_e = st.multiselect("Grupos familiares", list(nomes_g), default=[g for g in atuais if g in nomes_g],
                                      format_func=nomes_g.get)
                ativo_e = st.checkbox("Ativo", value=bool(reg.get("ativo")), disabled=sel == eu)
                if st.form_submit_button("Salvar alterações"):
                    if sel != eu and reg["papel"] == "admin" and papel_e != "admin" and \
                            db.contar("usuarios", {"papel": "admin"}) <= 1:
                        st.error("É preciso manter ao menos um administrador.")
                    else:
                        db.atualizar("usuarios", {"username": sel}, {"nome": nome_e, "email": email_e,
                                                                     "papel": papel_e if sel != eu else reg["papel"],
                                                                     "ativo": ativo_e if sel != eu else True})
                        db.apagar("usuario_grupo", {"username": sel})
                        for g in gs_e:
                            db.inserir("usuario_grupo", {"username": sel, "grupo_id": g})
                        db.auditar(eu, "editar_usuario", f"{sel}: {papel_e}, grupos {gs_e}, ativo {ativo_e}")
                        ui.avisar("Usuário atualizado.")
                        st.rerun()
            b1, b2, b3 = st.columns(3)
            if b1.button("Gerar nova senha temporária", disabled=sel == eu):
                temp = auth.gerar_senha_temporaria()
                db.atualizar("usuarios", {"username": sel}, {"senha_hash": auth.hash_senha(temp), "trocar_senha": True,
                                                             "tentativas": 0, "bloqueado_ate": None})
                db.auditar(eu, "resetar_senha", sel)
                st.session_state["senha_mostrar"] = (sel, temp)
                st.rerun()
            if b2.button("Desbloquear"):
                db.atualizar("usuarios", {"username": sel}, {"tentativas": 0, "bloqueado_ate": None})
                st.success("Desbloqueado.")
            if b3.button("Excluir usuário", disabled=sel == eu):
                st.session_state["exc_user"] = sel
            if st.session_state.get("exc_user") == sel:
                if st.button(f"Confirmar exclusão de {sel}", type="primary"):
                    db.apagar("usuario_grupo", {"username": sel})
                    db.apagar("usuarios", {"username": sel})
                    db.auditar(eu, "excluir_usuario", sel)
                    st.session_state.pop("exc_user")
                    st.rerun()

# ---------------------------------------------------------------------------
with aba_g:
    if not grupos.empty:
        resumo = []
        for g in grupos.itertuples():
            resumo.append({"Grupo": g.nome, "Descrição": g.descricao or "",
                           "Pessoas": db.contar("pessoas_fisicas", {"grupo_id": int(g.id)}),
                           "Empresas": db.contar("pessoas_juridicas", {"grupo_id": int(g.id)}),
                           "Usuários com acesso": db.contar("usuario_grupo", {"grupo_id": int(g.id)}),
                           "Criado em": g.criado_em})
        ui.tabela_brl(pd.DataFrame(resumo), colunas_data=["Criado em"])
    c1, c2 = st.columns(2)
    with c1, st.form("novo_grupo", clear_on_submit=True):
        st.markdown("**Novo grupo familiar**")
        nome_g = st.text_input("Nome (ex.: Família Silva)")
        desc_g = st.text_input("Descrição")
        if st.form_submit_button("Criar grupo", type="primary"):
            if not nome_g.strip():
                st.error("Informe o nome.")
            elif nome_g.strip() in nomes_g.values():
                st.error("Já existe um grupo com esse nome.")
            else:
                db.inserir("grupos", {"nome": nome_g.strip(), "descricao": desc_g, "criado_em": datetime.now()})
                db.auditar(eu, "criar_grupo", nome_g)
                st.rerun()
    with c2:
        if nomes_g:
            st.markdown("**Editar grupo**")
            gsel = st.selectbox("Grupo", list(nomes_g), format_func=nomes_g.get, key="g_sel")
            g = db.um("grupos", {"id": gsel})
            novo_nome = st.text_input("Nome", g["nome"], key=f"gn_{gsel}")
            nova_desc = st.text_input("Descrição", g.get("descricao") or "", key=f"gd_{gsel}")
            b1, b2 = st.columns(2)
            if b1.button("Salvar grupo"):
                db.atualizar("grupos", {"id": gsel}, {"nome": novo_nome.strip(), "descricao": nova_desc})
                db.auditar(eu, "editar_grupo", novo_nome)
                st.rerun()
            vazio_g = db.contar("pessoas_fisicas", {"grupo_id": gsel}) + db.contar("pessoas_juridicas", {"grupo_id": gsel}) == 0
            if b2.button("Excluir grupo", disabled=not vazio_g, help=None if vazio_g else "Só é possível excluir grupos vazios."):
                db.apagar("usuario_grupo", {"grupo_id": gsel})
                db.apagar("fechamentos", {"grupo_id": gsel})
                db.apagar("grupos", {"id": gsel})
                db.auditar(eu, "excluir_grupo", g["nome"])
                st.rerun()

# ---------------------------------------------------------------------------
with aba_b:
    caminho = db.sqlite_path()
    if caminho:
        st.markdown(f"Banco de dados: **SQLite** (`{caminho.name}`, {caminho.stat().st_size/1024:,.0f} KB)"
                    if caminho.exists() else "Banco SQLite ainda não criado.")
        st.warning("No Streamlit Community Cloud o arquivo SQLite é apagado quando o app reinicia (atualização de "
                   "código, reinício ou hibernação). Faça backup com frequência ou configure um banco persistente "
                   "(DATABASE_URL — veja o README).")
        if caminho.exists():
            tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
            tmp.close()
            src = sqlite3.connect(str(caminho))
            dst = sqlite3.connect(tmp.name)
            src.backup(dst)
            src.close()
            dst.close()
            with open(tmp.name, "rb") as f:
                dados_db = f.read()
            os.unlink(tmp.name)
            if st.download_button("⬇️ Baixar backup completo (.db)", dados_db,
                                  file_name=f"patrimonio_backup_{datetime.now():%Y%m%d_%H%M}.db",
                                  mime="application/octet-stream"):
                db.auditar(eu, "backup_download", "")
        st.markdown("**Restaurar backup**")
        up = st.file_uploader("Arquivo .db gerado por este sistema", type=["db", "sqlite", "sqlite3"])
        if up is not None:
            st.error("A restauração substitui TODOS os dados atuais pelos do arquivo.")
            if st.button("Restaurar agora", type="primary"):
                tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
                tmp.write(up.getvalue())
                tmp.close()
                try:
                    con = sqlite3.connect(tmp.name)
                    tabelas = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
                    n_admin = con.execute("select count(*) from usuarios where papel='admin'").fetchone()[0] \
                        if "usuarios" in tabelas else 0
                    con.close()
                    if not {"usuarios", "pessoas_fisicas", "pessoas_juridicas"} <= tabelas or n_admin == 0:
                        raise ValueError("arquivo não é um backup válido deste sistema")
                    db.get_engine().dispose()
                    for suf in ("-wal", "-shm"):
                        p = caminho.with_name(caminho.name + suf)
                        if p.exists():
                            p.unlink()
                    shutil.copyfile(tmp.name, caminho)
                    db.get_engine.clear()
                    db.auditar(eu, "backup_restaurado", up.name)
                    st.success("Backup restaurado. Saia e entre novamente.")
                except Exception as e:  # noqa: BLE001
                    st.error(f"Não foi possível restaurar: {e}")
                finally:
                    os.unlink(tmp.name)
    else:
        st.markdown(f"Banco de dados: **{db.get_engine().dialect.name}** (persistente, configurado via DATABASE_URL).")
        st.caption("Os backups do banco externo devem ser feitos pelo provedor (ex.: Supabase/Neon). "
                   "Abaixo é possível exportar todas as tabelas em Excel.")
    st.markdown("**Exportar todas as tabelas (Excel, sem os arquivos anexos)**")
    if st.button("Gerar exportação"):
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            for nome_t, tabela in db.T.items():
                cols = [c.name for c in tabela.columns if c.name not in ("arquivo", "senha_hash")]
                db.ler(nome_t, colunas=cols).to_excel(w, sheet_name=nome_t[:31], index=False)
        db.auditar(eu, "exportar_tabelas", "")
        st.download_button("⬇️ Baixar exportação", buf.getvalue(), file_name=f"patrimonio_tabelas_{datetime.now():%Y%m%d}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ---------------------------------------------------------------------------
with aba_a:
    aud = db.ler("auditoria", ordem=["id"])
    if aud.empty:
        st.caption("Sem registros.")
    else:
        aud = aud.iloc[::-1]
        c1, c2 = st.columns(2)
        fu = c1.multiselect("Usuário", sorted(aud["usuario"].dropna().unique()))
        fa = c2.multiselect("Ação", sorted(aud["acao"].dropna().unique()))
        if fu:
            aud = aud[aud["usuario"].isin(fu)]
        if fa:
            aud = aud[aud["acao"].isin(fa)]
        st.dataframe(aud.head(1000).rename(columns={"ts": "Data/hora", "usuario": "Usuário", "acao": "Ação",
                                                    "detalhe": "Detalhe"}).drop(columns="id"),
                     hide_index=True, width="stretch", height=500)

# ---------------------------------------------------------------------------
with aba_c:
    st.markdown("##### Premissas de mercado (usadas quando não há captura automática)")
    c1, c2, c3 = st.columns(3)
    erp = c1.number_input("ERP de mercado maduro (%)", value=mercado.valor("erp_maduro") * 100, step=0.05, format="%.2f")
    adj = c2.number_input("Default spread dos EUA (%)", value=mercado.valor("ajuste_default_eua") * 100, step=0.01,
                          format="%.2f")
    lam = c3.number_input("λ padrão do risco-país", value=float(mercado.valor("lambda_pais", 1.0)), step=0.05)
    st.caption("Fonte sugerida: atualizações mensais do Prof. Damodaran (pages.stern.nyu.edu/~adamodar).")
    if st.button("Salvar premissas"):
        hoje = datetime.now().date().isoformat()
        mercado.salvar("erp_maduro", erp / 100, hoje, "Informado pelo administrador (Damodaran)")
        mercado.salvar("ajuste_default_eua", adj / 100, hoje, "Informado pelo administrador (Damodaran)")
        mercado.salvar("lambda_pais", lam, hoje, "Informado pelo administrador")
        db.auditar(eu, "premissas_mercado", f"ERP {erp}, ajuste {adj}, λ {lam}")
        st.success("Premissas salvas.")
    st.markdown("##### Integrações e banco de dados")
    from core.integracoes import config_api
    st.markdown(f"- Banco: **{db.get_engine().dialect.name}**")
    st.markdown(f"- API de processos: {'✅' if config_api('processos_api') else '⚪ não configurada'}")
    st.markdown(f"- API de crédito: {'✅' if config_api('credito_api') else '⚪ não configurada'}")
