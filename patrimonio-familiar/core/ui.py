"""Componentes visuais reutilizados pelas telas."""
from __future__ import annotations

import mimetypes
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

from core import db
from core.auth import pode_editar
from core.utils import brl, fmt_data, fmt_doc

# Paleta categórica (ordem fixa, validada para daltonismo) e cores de status
PALETA = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
STATUS = {"ok": "#008a17", "atencao": "#c27c00", "grave": "#d9480f", "critico": "#c92a2a"}

_tpl = go.layout.Template(pio.templates["plotly_white"])
_tpl.layout.colorway = PALETA
_tpl.layout.font = dict(family="Inter, Segoe UI, sans-serif", size=13, color="#191919")
_tpl.layout.margin = dict(l=10, r=10, t=40, b=10)
_tpl.layout.xaxis = dict(gridcolor="#eeeeee", zeroline=False, linecolor="#cccccc")
_tpl.layout.yaxis = dict(gridcolor="#eeeeee", zeroline=False, linecolor="#cccccc")
_tpl.layout.hoverlabel = dict(bgcolor="white", font_size=12)
_tpl.layout.separators = ",."
pio.templates["patrimonio"] = _tpl
pio.templates.default = "patrimonio"

CSS = """
<style>
.block-container {padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1400px;}
[data-testid="stMetricValue"] {font-size: 1.45rem;}
.badge {display:inline-block; padding:2px 8px; border-radius:10px; font-size:0.78rem; font-weight:600;}
.badge-ok {background:#e6f4ea; color:#0b6b1f;}
.badge-warn {background:#fff4e0; color:#8a5700;}
.badge-bad {background:#fde8e8; color:#a61b1b;}
.small {font-size:0.85rem; color:#666;}
</style>
"""


def aplicar_estilo() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def avisar(msg: str) -> None:
    """Guarda uma confirmação para mostrar depois do st.rerun()."""
    st.session_state["_aviso"] = msg


def mostrar_aviso() -> None:
    msg = st.session_state.pop("_aviso", None)
    if msg:
        st.toast(msg, icon="✅")


def cabecalho(titulo: str, subtitulo: str | None = None) -> None:
    st.title(titulo)
    if subtitulo:
        st.caption(subtitulo)


def grupo_atual() -> int | None:
    return st.session_state.get("grupo_id")


def nome_grupo(gid: int | None) -> str:
    if gid is None:
        return "—"
    g = db.um("grupos", {"id": gid})
    return g["nome"] if g else "—"


def exigir_grupo() -> int:
    gid = grupo_atual()
    if gid is None:
        st.warning("Nenhum grupo familiar disponível. O administrador precisa criar um grupo "
                   "em **Administração → Grupos** e atribuí-lo ao seu usuário.")
        st.stop()
    return gid


def seletor_titular(gid: int, chave: str, rotulo: str = "Titular (CPF/CNPJ)",
                    incluir_todos: bool = False, tipos: tuple[str, ...] = ("PF", "PJ")):
    """Selectbox com todos os CPFs e CNPJs do grupo. Retorna (doc, tipo, nome) ou (None,...)."""
    tit = db.titulares_do_grupo(gid)
    tit = tit[tit["tipo"].isin(tipos)]
    if tit.empty:
        st.info("Cadastre primeiro as pessoas (CPF) e empresas (CNPJ) do grupo.")
        return None, None, None
    opcoes = tit["doc"].tolist()
    rotulos = dict(zip(tit["doc"], tit["rotulo"]))
    if incluir_todos:
        opcoes = ["__todos__"] + opcoes
        rotulos["__todos__"] = "Todos os titulares do grupo"
    doc = st.selectbox(rotulo, opcoes, format_func=lambda d: rotulos.get(d, d), key=chave)
    if doc == "__todos__":
        return "__todos__", None, "Todos"
    linha = tit[tit["doc"] == doc].iloc[0]
    return doc, linha["tipo"], linha["nome"]


def mapa_nomes(gid: int) -> dict:
    tit = db.titulares_do_grupo(gid)
    return dict(zip(tit["doc"], tit["nome"]))


def badge(texto: str, nivel: str = "ok") -> str:
    cls = {"ok": "badge-ok", "warn": "badge-warn", "bad": "badge-bad"}.get(nivel, "badge-ok")
    return f"<span class='badge {cls}'>{texto}</span>"


def tabela_brl(df: pd.DataFrame, colunas_moeda: list[str] | None = None,
               colunas_pct: list[str] | None = None, colunas_data: list[str] | None = None,
               altura: int | None = None, **kw) -> None:
    """Mostra DataFrame com formatação brasileira (R$ 1.234,56 · 12,34% · dd/mm/aaaa)."""
    from core.utils import brl as _brl, fmt_data as _fd
    d = df.copy()
    cfg = {}
    for c in colunas_moeda or []:
        if c in d.columns:
            d[c] = d[c].map(lambda v: "—" if v is None or (isinstance(v, float) and pd.isna(v)) else _brl(v))
            cfg[c] = st.column_config.TextColumn(c)
    for c in colunas_pct or []:
        if c in d.columns:
            d[c] = d[c].map(lambda v: "—" if v is None or (isinstance(v, float) and pd.isna(v))
                            else f"{float(v):.2f}%".replace(".", ","))
    for c in colunas_data or []:
        if c in d.columns:
            d[c] = d[c].map(lambda v: _fd(v) if v is not None and not (isinstance(v, float) and pd.isna(v)) else "—")
    for c in d.columns:
        if c not in (colunas_moeda or []) + (colunas_pct or []) + (colunas_data or []) and d[c].dtype.kind == "f":
            d[c] = d[c].map(lambda v: "" if pd.isna(v) else (f"{v:,.0f}" if float(v).is_integer() else f"{v:,.2f}")
                            .replace(",", "X").replace(".", ",").replace("X", "."))
    params = dict(hide_index=True, width="stretch", column_config=cfg)
    if altura:
        params["height"] = altura
    params.update(kw)
    st.dataframe(d, **params)


def fig_rosca(rotulos, valores, titulo: str = "") -> go.Figure:
    fig = go.Figure(go.Pie(labels=rotulos, values=valores, hole=0.55, sort=False,
                           marker=dict(colors=PALETA[:len(rotulos)], line=dict(color="white", width=2)),
                           textinfo="percent", hovertemplate="%{label}<br>R$ %{value:,.2f}<br>%{percent}<extra></extra>"))
    fig.update_layout(title=titulo, height=330, showlegend=True,
                      legend=dict(orientation="v", yanchor="middle", y=0.5))
    return fig


def fig_barras(df: pd.DataFrame, x: str, y: str, titulo: str = "", cor: str | None = None,
               horizontal: bool = False, altura: int = 340) -> go.Figure:
    if horizontal:
        fig = go.Figure(go.Bar(y=df[x], x=df[y], orientation="h", marker_color=cor or PALETA[0],
                               marker_cornerradius=4,
                               hovertemplate="%{y}<br>R$ %{x:,.2f}<extra></extra>"))
        fig.update_yaxes(autorange="reversed")
    else:
        fig = go.Figure(go.Bar(x=df[x], y=df[y], marker_color=cor or PALETA[0], marker_cornerradius=4,
                               hovertemplate="%{x}<br>R$ %{y:,.2f}<extra></extra>"))
    fig.update_layout(title=titulo, height=altura, bargap=0.35)
    return fig


# ---------------------------------------------------------------------------
# Anexos (PDF/Excel) ligados a CPF/CNPJ
# ---------------------------------------------------------------------------
TAMANHO_MAX_MB = 20


def anexos(titular_doc: str, titular_tipo: str, entidade: str, referencia: str | None,
           categorias: list[str], chave: str, tipos_arquivo=("pdf", "xlsx", "xls", "csv", "docx", "jpg", "png")) -> None:
    """Upload + lista + download de documentos de um CPF/CNPJ (e referência, ex. matrícula)."""
    filtros = {"titular_doc": titular_doc, "entidade": entidade}
    if referencia:
        filtros["referencia"] = referencia
    docs = db.ler("documentos", filtros, ordem=["enviado_em"],
                  colunas=["id", "categoria", "nome_arquivo", "tamanho", "enviado_em", "enviado_por", "observacoes"])
    if pode_editar():
        with st.expander("📎 Enviar documento", expanded=docs.empty):
            c1, c2 = st.columns([1, 2])
            cat = c1.selectbox("Categoria", categorias, key=f"{chave}_cat")
            obs = c2.text_input("Observação (opcional)", key=f"{chave}_obs")
            arqs = st.file_uploader("Arquivos (PDF ou Excel)", type=list(tipos_arquivo),
                                    accept_multiple_files=True, key=f"{chave}_up")
            if st.button("Salvar documento(s)", key=f"{chave}_btn", disabled=not arqs):
                u = st.session_state["usuario"]["username"]
                for a in arqs:
                    dados = a.getvalue()
                    if len(dados) > TAMANHO_MAX_MB * 1024 * 1024:
                        st.error(f"{a.name}: acima de {TAMANHO_MAX_MB} MB.")
                        continue
                    db.inserir("documentos", {
                        "titular_doc": titular_doc, "titular_tipo": titular_tipo, "entidade": entidade,
                        "referencia": referencia, "categoria": cat, "nome_arquivo": a.name,
                        "mime": a.type or mimetypes.guess_type(a.name)[0], "tamanho": len(dados),
                        "arquivo": dados, "observacoes": obs, "enviado_em": datetime.now(), "enviado_por": u,
                    })
                    db.auditar(u, "upload_documento", f"{entidade} {fmt_doc(titular_doc)} {referencia or ''} {a.name}")
                st.success("Documento(s) salvo(s).")
                st.rerun()
    if docs.empty:
        st.caption("Nenhum documento anexado.")
        return
    for _, d in docs.iloc[::-1].iterrows():
        c1, c2, c3, c4 = st.columns([3, 2, 1.2, 0.6])
        c1.markdown(f"**{d['nome_arquivo']}**  \n<span class='small'>{d['categoria']}"
                    f"{' — ' + d['observacoes'] if d['observacoes'] else ''}</span>", unsafe_allow_html=True)
        c2.markdown(f"<span class='small'>{fmt_data(d['enviado_em'])} por {d['enviado_por'] or '—'}"
                    f" · {(d['tamanho'] or 0)/1024:,.0f} KB</span>", unsafe_allow_html=True)
        reg = db.um("documentos", {"id": int(d["id"])})
        c3.download_button("Baixar", data=reg["arquivo"] or b"", file_name=d["nome_arquivo"],
                           mime=reg.get("mime") or "application/octet-stream", key=f"{chave}_dl_{d['id']}")
        if pode_editar() and c4.button("🗑", key=f"{chave}_del_{d['id']}", help="Excluir documento"):
            db.apagar("documentos", {"id": int(d["id"])})
            db.auditar(st.session_state["usuario"]["username"], "excluir_documento", d["nome_arquivo"])
            st.rerun()


def editor_salvar(df: pd.DataFrame, chave: str, **kw) -> pd.DataFrame:
    """data_editor desabilitado para quem não pode editar."""
    if not pode_editar():
        kw["disabled"] = True
        kw["num_rows"] = "fixed"
    kw.setdefault("placeholder", "")
    return st.data_editor(df, key=chave, width="stretch", hide_index=True, **kw)


def kpi(col, rotulo: str, valor: float | None, ajuda: str | None = None, delta: str | None = None,
        compacto: bool = True) -> None:
    from core.utils import brl_mi
    col.metric(rotulo, brl_mi(valor) if compacto else brl(valor), delta=delta, help=ajuda, border=True)
