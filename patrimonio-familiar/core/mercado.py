"""
Captura de dados de mercado para o custo de capital.

Fontes (todas públicas; se falharem, o valor pode ser digitado manualmente
e fica salvo na tabela `mercado`):
- Treasury 5 anos (DGS5) e inflação implícita 5 anos (T5YIE): FRED / St. Louis Fed
- EMBI+ Risco-Brasil (JPM366_EMBI366): Ipeadata
- Expectativa de IPCA (mediana Focus): Banco Central – API Olinda
- Betas setoriais e prêmio de risco-país: tabelas do Prof. Aswath Damodaran (NYU Stern)
"""
from __future__ import annotations

import io
from datetime import date, datetime

import pandas as pd
import requests
import streamlit as st

from core import db

UA = {"User-Agent": "Mozilla/5.0 (Acompanhamento Patrimonial; Streamlit)"}
TIMEOUT = 20

DAMODARAN_BASE = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/"
DAMODARAN_BETAS = {
    "Mercados emergentes": "betaemerg.xls",
    "Estados Unidos": "betas.xls",
    "Global": "betaGlobal.xls",
}
DAMODARAN_CRP = "ctryprem.xlsx"

# Valores iniciais (editáveis na tela) – usados apenas se nada foi capturado/salvo
PADROES = {
    "erp_maduro": (0.042, "Damodaran – ERP de mercado maduro (jul/2026). Atualize mensalmente."),
    "ajuste_default_eua": (0.0023, "Damodaran – spread de default dos EUA (jan/2026). Atualize."),
    "lambda_pais": (1.0, "λ = σ ações/σ títulos. 1,0 = usar apenas o spread soberano."),
    "inflacao_eua": (0.025, "Premissa de inflação dos EUA (substituída pela T5YIE se capturada)."),
    "inflacao_brasil": (0.04, "Premissa de IPCA (substituída pelo Focus se capturado)."),
}


# ---------------------------------------------------------------------------
# Persistência
# ---------------------------------------------------------------------------
def salvar(chave: str, valor: float, data_ref: str, fonte: str) -> None:
    db.upsert("mercado", {"chave": chave, "valor": float(valor), "data_ref": str(data_ref),
                          "fonte": fonte, "atualizado_em": datetime.now()})


def obter(chave: str) -> dict | None:
    r = db.um("mercado", {"chave": chave})
    if r:
        return r
    if chave in PADROES:
        v, f = PADROES[chave]
        return {"chave": chave, "valor": v, "data_ref": "premissa", "fonte": f, "atualizado_em": None}
    return None


def valor(chave: str, padrao: float | None = None) -> float | None:
    r = obter(chave)
    return float(r["valor"]) if r and r.get("valor") is not None else padrao


# ---------------------------------------------------------------------------
# Capturas
# ---------------------------------------------------------------------------
def _get(url: str, **kw) -> requests.Response:
    r = requests.get(url, headers=UA, timeout=TIMEOUT, **kw)
    r.raise_for_status()
    return r


def _fred(serie: str) -> tuple[float, str]:
    r = _get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}")
    df = pd.read_csv(io.StringIO(r.text))
    col_data, col_val = df.columns[0], df.columns[-1]
    df[col_val] = pd.to_numeric(df[col_val], errors="coerce")
    df = df.dropna(subset=[col_val])
    ult = df.iloc[-1]
    return float(ult[col_val]) / 100, str(ult[col_data])


def capturar_treasury_5y() -> dict:
    try:
        v, d = _fred("DGS5")
        fonte = "FRED – DGS5 (Treasury 5 anos)"
    except Exception:
        # Alternativa: curva oficial do Tesouro americano
        ano = date.today().year
        url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
               f"daily-treasury-rates.csv/{ano}/all?type=daily_treasury_yield_curve"
               f"&field_tdr_date_value={ano}&page&_format=csv")
        df = pd.read_csv(io.StringIO(_get(url).text))
        col = [c for c in df.columns if c.strip().lower() in ("5 yr", "5yr")][0]
        df["Date"] = pd.to_datetime(df["Date"])
        ult = df.sort_values("Date").iloc[-1]
        v, d = float(ult[col]) / 100, ult["Date"].date().isoformat()
        fonte = "U.S. Treasury – Daily Yield Curve (5 Yr)"
    salvar("treasury_5y", v, d, fonte)
    return obter("treasury_5y")


def capturar_inflacao_eua() -> dict:
    v, d = _fred("T5YIE")
    salvar("inflacao_eua", v, d, "FRED – T5YIE (inflação implícita 5 anos EUA)")
    return obter("inflacao_eua")


def capturar_embi() -> dict:
    url = "http://www.ipeadata.gov.br/api/odata4/ValoresSerie(SERCODIGO='JPM366_EMBI366')"
    js = _get(url).json()
    df = pd.DataFrame(js.get("value", []))
    df["VALVALOR"] = pd.to_numeric(df["VALVALOR"], errors="coerce")
    df = df.dropna(subset=["VALVALOR"])
    df["VALDATA"] = pd.to_datetime(df["VALDATA"].astype(str).str[:10])
    ult = df.sort_values("VALDATA").iloc[-1]
    v = float(ult["VALVALOR"]) / 10000  # pontos-base -> decimal
    salvar("embi_brasil", v, ult["VALDATA"].date().isoformat(), "Ipeadata – EMBI+ Risco-Brasil (JPMorgan)")
    return obter("embi_brasil")


def capturar_ipca_focus() -> dict:
    ano = date.today().year + 1
    url = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoAnuais"
    params = {"$top": "50", "$format": "json", "$orderby": "Data desc",
              "$filter": f"Indicador eq 'IPCA' and DataReferencia eq '{ano}'"}
    js = _get(url, params=params).json()
    df = pd.DataFrame(js.get("value", []))
    if "baseCalculo" in df.columns:
        df = df[df["baseCalculo"] == 0]
    ult = df.iloc[0]
    v = float(ult["Mediana"]) / 100
    salvar("inflacao_brasil", v, str(ult["Data"]), f"Banco Central – Focus, mediana IPCA {ano}")
    return obter("inflacao_brasil")


# ---------------------------------------------------------------------------
# Damodaran
# ---------------------------------------------------------------------------
@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def _baixar_excel(arquivo: str) -> bytes:
    return _get(DAMODARAN_BASE + arquivo).content


def _achar_cabecalho(raw: pd.DataFrame, termo: str) -> int:
    for i in range(min(len(raw), 40)):
        linha = [str(x).strip().lower() for x in raw.iloc[i].tolist()]
        if any(termo in c for c in linha):
            return i
    raise ValueError(f"Cabeçalho '{termo}' não encontrado")


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def betas_damodaran(regiao: str = "Mercados emergentes") -> pd.DataFrame:
    """Tabela 'Industry Averages' do Damodaran (beta, D/E, beta desalavancado)."""
    conteudo = _baixar_excel(DAMODARAN_BETAS[regiao])
    xls = pd.ExcelFile(io.BytesIO(conteudo))
    aba = next((s for s in xls.sheet_names if "industry" in s.lower()), xls.sheet_names[0])
    raw = pd.read_excel(xls, sheet_name=aba, header=None)
    h = _achar_cabecalho(raw, "industry name")
    df = pd.read_excel(xls, sheet_name=aba, header=h)
    df.columns = [str(c).strip() for c in df.columns]
    low = {c.lower(): c for c in df.columns}

    def col(*termos):
        for k, c in low.items():
            if all(t in k for t in termos):
                return c
        return None

    c_ind = col("industry name")
    c_n = col("number of firms")
    c_beta = next((c for c in df.columns if c.lower().strip() == "beta"), None)
    c_de = col("d/e")
    c_tax = col("tax")
    c_bu = next((c for k, c in low.items() if k.startswith("unlevered beta") and "cash" not in k), None)
    c_buc = col("unlevered beta", "cash")
    out = pd.DataFrame({
        "Setor (Damodaran)": df[c_ind],
        "Nº empresas": df[c_n] if c_n else None,
        "Beta": pd.to_numeric(df[c_beta], errors="coerce") if c_beta else None,
        "D/E": pd.to_numeric(df[c_de], errors="coerce") if c_de else None,
        "Alíquota efetiva": pd.to_numeric(df[c_tax], errors="coerce") if c_tax else None,
        "Beta desalavancado": pd.to_numeric(df[c_bu], errors="coerce") if c_bu else None,
        "Beta desalavancado ajustado p/ caixa": pd.to_numeric(df[c_buc], errors="coerce") if c_buc else None,
    })
    out = out.dropna(subset=["Setor (Damodaran)"])
    out = out[out["Beta desalavancado"].notna()]
    out = out[~out["Setor (Damodaran)"].astype(str).str.lower().str.startswith("total")]
    return out.reset_index(drop=True)


@st.cache_data(ttl=60 * 60 * 24, show_spinner=False)
def crp_damodaran(pais: str = "Brazil") -> dict:
    """Prêmio de risco-país e ERP total do país na planilha ctryprem.xlsx."""
    xls = pd.ExcelFile(io.BytesIO(_baixar_excel(DAMODARAN_CRP)))
    for aba in xls.sheet_names:
        raw = pd.read_excel(xls, sheet_name=aba, header=None)
        try:
            h = _achar_cabecalho(raw, "country risk premium")
        except ValueError:
            continue
        df = pd.read_excel(xls, sheet_name=aba, header=h)
        df.columns = [str(c).strip() for c in df.columns]
        c_pais = next((c for c in df.columns if c.lower().startswith("country") and "risk" not in c.lower()), df.columns[0])
        linha = df[df[c_pais].astype(str).str.strip().str.lower() == pais.lower()]
        if linha.empty:
            continue
        linha = linha.iloc[0]
        c_crp = next(c for c in df.columns if "country risk premium" in c.lower())
        c_erp = next((c for c in df.columns if "equity risk premium" in c.lower() and "cds" not in c.lower()), None)
        c_spread = next((c for c in df.columns if "default spread" in c.lower()), None)
        c_tax = next((c for c in df.columns if "tax" in c.lower()), None)
        return {
            "crp": float(linha[c_crp]),
            "erp_total": float(linha[c_erp]) if c_erp else None,
            "default_spread": float(linha[c_spread]) if c_spread else None,
            "aliquota": float(linha[c_tax]) if c_tax else None,
            "aba": aba,
        }
    raise ValueError("Brasil não encontrado na planilha de risco-país.")


def capturar_crp_damodaran() -> dict:
    r = crp_damodaran()
    salvar("crp_damodaran", r["crp"], "planilha atual", f"Damodaran – ctryprem.xlsx ({r['aba']})")
    if r.get("default_spread") is not None:
        salvar("spread_default_damodaran", r["default_spread"], "planilha atual",
               "Damodaran – default spread do Brasil (rating)")
    return r


# ---------------------------------------------------------------------------
# CDI / Selic (para custo dos contratos indexados)
# ---------------------------------------------------------------------------
def capturar_cdi() -> dict:
    """CDI anualizado (série SGS 4389 – CDI anualizado base 252)."""
    js = _get("https://api.bcb.gov.br/dados/serie/bcdata.sgs.4389/dados/ultimos/1?formato=json").json()
    v = float(str(js[-1]["valor"]).replace(",", ".")) / 100
    salvar("cdi", v, js[-1]["data"], "Banco Central – SGS 4389 (CDI anualizado)")
    return obter("cdi")


def capturar_tudo() -> dict:
    """Tenta capturar todas as séries; devolve {chave: 'ok' | mensagem de erro}."""
    resultado = {}
    for nome, fn in [("treasury_5y", capturar_treasury_5y), ("embi_brasil", capturar_embi),
                     ("inflacao_eua", capturar_inflacao_eua), ("inflacao_brasil", capturar_ipca_focus),
                     ("crp_damodaran", capturar_crp_damodaran), ("cdi", capturar_cdi)]:
        try:
            fn()
            resultado[nome] = "ok"
        except Exception as e:  # noqa: BLE001
            resultado[nome] = f"falhou ({type(e).__name__})"
    return resultado
