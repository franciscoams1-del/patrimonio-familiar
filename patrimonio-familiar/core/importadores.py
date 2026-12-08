"""
Importação de relatórios de corretora / extratos de posição.

- Planilhas (XLSX/XLS/CSV): reconhece cabeçalhos usuais das corretoras
  (Ativo, Produto, Quantidade, Preço, Saldo bruto, Vencimento...).
- PDF: extrai tabelas com pdfplumber; o analista revisa antes de gravar.
- Modelo padrão: planilha com as colunas do sistema (botão "Baixar modelo").
"""
from __future__ import annotations

import io
import re
import unicodedata

import pandas as pd

from core.utils import num, para_data

COLUNAS = ["classe", "subclasse", "ativo", "codigo", "emissor", "instituicao", "quantidade",
           "preco_unitario", "valor_bruto", "ir_previsto", "valor_liquido", "indexador", "taxa",
           "data_aplicacao", "vencimento", "liquidez_dias", "observacoes"]

CLASSES = ["Renda fixa", "Renda variável", "Fundos", "Previdência", "Criptoativos",
           "Caixa / conta corrente", "Exterior", "Outros"]

SINONIMOS = {
    "classe": ["classe", "categoria", "tipo de ativo", "classe de ativo", "mercado"],
    "subclasse": ["subclasse", "tipo", "produto tipo", "tipo produto", "modalidade"],
    "ativo": ["ativo", "produto", "papel", "descricao", "descrição", "nome", "titulo", "título", "fundo", "aplicacao", "aplicação"],
    "codigo": ["codigo", "código", "ticker", "isin", "cod", "codigo de negociacao"],
    "emissor": ["emissor", "emitente", "gestor", "administrador"],
    "instituicao": ["instituicao", "instituição", "corretora", "banco", "custodiante", "distribuidor"],
    "quantidade": ["quantidade", "qtd", "qtde", "quant", "cotas", "qtd. disponivel", "quantidade total"],
    "preco_unitario": ["preco", "preço", "cotacao", "cotação", "pu", "preco unitario", "preço unitário", "valor da cota", "ultimo preco"],
    "valor_bruto": ["valor bruto", "saldo bruto", "posicao", "posição", "valor atual", "saldo", "valor", "total", "valor de mercado", "patrimonio"],
    "ir_previsto": ["ir", "ir previsto", "imposto", "ir/iof", "impostos"],
    "valor_liquido": ["valor liquido", "valor líquido", "saldo liquido", "saldo líquido", "liquido"],
    "indexador": ["indexador", "index", "indice", "índice", "rentabilidade indexador"],
    "taxa": ["taxa", "taxa contratada", "rentabilidade contratada", "taxa a.a.", "remuneracao", "remuneração"],
    "data_aplicacao": ["data aplicacao", "data aplicação", "data de aplicacao", "data compra", "aplicado em", "data inicio"],
    "vencimento": ["vencimento", "data vencimento", "data de vencimento", "venc"],
    "liquidez_dias": ["liquidez", "liquidez dias", "prazo resgate", "cotizacao", "d+"],
    "observacoes": ["observacoes", "observações", "obs"],
}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/+ ]", " ", s)).strip()


def mapear_colunas(colunas) -> dict:
    """{coluna_original: coluna_sistema} pelo melhor sinônimo (igualdade antes de 'contém')."""
    mapa, usados = {}, set()
    norm = {c: _norm(c) for c in colunas}
    for alvo, sins in SINONIMOS.items():
        sins_n = [_norm(s) for s in sins]
        escolhido = next((c for c, n in norm.items() if n in sins_n and c not in mapa), None)
        if escolhido is None:
            escolhido = next((c for c, n in norm.items() if c not in mapa and any(s in n for s in sins_n if len(s) > 3)), None)
        if escolhido is not None and alvo not in usados:
            mapa[escolhido] = alvo
            usados.add(alvo)
    return mapa


def inferir_classe(texto: str) -> str:
    t = _norm(texto)
    regras = [
        ("Previdência", ["previd", "pgbl", "vgbl"]),
        ("Criptoativos", ["cripto", "bitcoin", "btc", "ethereum"]),
        ("Fundos", ["fundo", "fic ", "fim ", "fia ", "multimercado"]),
        ("Renda variável", ["acao", "acoes", "fii", "bdr", "etf", "unit", "on ", " pn", "opcao"]),
        ("Renda fixa", ["cdb", "lci", "lca", "lc ", "tesouro", "ntn", "lft", "ltn", "debenture", "cri", "cra",
                        "compromissada", "letra", "poupanca", "rdb", "lig", "cdi", "ipca", "pre"]),
        ("Caixa / conta corrente", ["saldo em conta", "conta corrente", "caixa"]),
    ]
    for classe, chaves in regras:
        if any(k in f" {t} " for k in chaves):
            return classe
    return "Outros"


def padronizar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    mapa = mapear_colunas(df.columns)
    df = df.rename(columns=mapa)
    for c in COLUNAS:
        if c not in df.columns:
            df[c] = None
    df = df[COLUNAS]
    for c in ("quantidade", "preco_unitario", "valor_bruto", "ir_previsto", "valor_liquido"):
        df[c] = pd.to_numeric(df[c].map(lambda v: num(v, None)), errors="coerce").astype("float64")
    df["liquidez_dias"] = df["liquidez_dias"].map(lambda v: int(num(re.sub(r"\D", "", str(v)) or None, 0)) if v not in (None, "") and not pd.isna(v) else None)
    for c in ("data_aplicacao", "vencimento"):
        df[c] = df[c].map(para_data)
    # valor bruto ausente = quantidade × preço
    falta = df["valor_bruto"].isna() & df["quantidade"].notna() & df["preco_unitario"].notna()
    if falta.any():
        df.loc[falta, "valor_bruto"] = df.loc[falta, "quantidade"] * df.loc[falta, "preco_unitario"]
    df["valor_liquido"] = df["valor_liquido"].fillna(df["valor_bruto"] - df["ir_previsto"].fillna(0))
    # classe
    df["classe"] = df["classe"].astype("object")
    sem_classe = df["classe"].map(lambda v: v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() == "")
    base = (df["subclasse"].fillna("").astype(str) + " " + df["ativo"].fillna("").astype(str))
    df.loc[sem_classe, "classe"] = base[sem_classe].map(inferir_classe)
    df["classe"] = df["classe"].map(lambda c: next((k for k in CLASSES if _norm(k) == _norm(c)), c))
    # descarta linhas vazias / totais
    df = df[df["ativo"].notna() & df["valor_bruto"].notna()]
    df = df[~df["ativo"].astype(str).str.lower().str.contains(r"^\s*(?:total|subtotal|saldo total)", regex=True)]
    return df.reset_index(drop=True)


def ler_planilha(nome: str, conteudo: bytes) -> pd.DataFrame:
    if nome.lower().endswith(".csv"):
        texto = conteudo.decode("utf-8", errors="ignore")
        sep = ";" if texto.count(";") > texto.count(",") else ","
        bruto = pd.read_csv(io.StringIO(texto), sep=sep, header=None, dtype=str)
    else:
        bruto = pd.read_excel(io.BytesIO(conteudo), header=None, dtype=object)
    # encontra a linha de cabeçalho (a que mais casa com sinônimos)
    melhor, idx = 0, 0
    for i in range(min(len(bruto), 30)):
        acertos = len(mapear_colunas([c for c in bruto.iloc[i].tolist() if pd.notna(c)]))
        if acertos > melhor:
            melhor, idx = acertos, i
    df = bruto.iloc[idx + 1:].copy()
    df.columns = [str(c) if pd.notna(c) else f"col{j}" for j, c in enumerate(bruto.iloc[idx].tolist())]
    return padronizar(df)


def ler_pdf(conteudo: bytes) -> tuple[pd.DataFrame, list[pd.DataFrame]]:
    """Extrai tabelas do PDF. Retorna (posições padronizadas, tabelas brutas)."""
    import pdfplumber
    def _tabelas(pag, cfg=None):
        out = []
        for t in (pag.extract_tables(cfg) if cfg else pag.extract_tables()) or []:
            if t and len(t) > 1:
                out.append(pd.DataFrame(t))
        return out

    def _aproveitar(t: pd.DataFrame):
        """Procura a linha de cabeçalho dentro da tabela e padroniza o restante."""
        for i in range(min(len(t), 8)):
            cab = [str(c or "").replace("\n", " ").strip() for c in t.iloc[i].tolist()]
            if len(mapear_colunas([c for c in cab if c])) >= 2:
                d = t.iloc[i + 1:].copy()
                d.columns = [c if c else f"col{j}" for j, c in enumerate(cab)]
                return padronizar(d)
        return None

    brutas, partes = [], []
    with pdfplumber.open(io.BytesIO(conteudo)) as pdf:
        for pag in pdf.pages:
            achou = False
            # 1º: tabelas com linhas; 2º: tabelas alinhadas só por texto (relatórios sem grade)
            for cfg in (None, {"vertical_strategy": "text", "horizontal_strategy": "text"}):
                for t in _tabelas(pag, cfg):
                    brutas.append(t)
                    d = _aproveitar(t)
                    if d is not None and not d.empty:
                        partes.append(d)
                        achou = True
                if achou:
                    break
    df = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=COLUNAS)
    return df, brutas


def modelo_xlsx() -> bytes:
    exemplo = pd.DataFrame([
        {"classe": "Renda fixa", "subclasse": "CDB", "ativo": "CDB Banco X 110% CDI", "codigo": "",
         "emissor": "Banco X", "instituicao": "Corretora Y", "quantidade": 1, "preco_unitario": 105000,
         "valor_bruto": 105000, "ir_previsto": 900, "valor_liquido": 104100, "indexador": "% CDI",
         "taxa": "110%", "data_aplicacao": "2025-03-10", "vencimento": "2028-03-10", "liquidez_dias": 0,
         "observacoes": ""},
        {"classe": "Renda variável", "subclasse": "Ações", "ativo": "Itaú Unibanco PN", "codigo": "ITUB4",
         "emissor": "Itaú Unibanco", "instituicao": "Corretora Y", "quantidade": 2000, "preco_unitario": 38.5,
         "valor_bruto": 77000, "ir_previsto": 0, "valor_liquido": 77000, "indexador": "", "taxa": "",
         "data_aplicacao": "", "vencimento": "", "liquidez_dias": 2, "observacoes": ""},
    ], columns=COLUNAS)
    instr = pd.DataFrame({
        "Campo": COLUNAS,
        "Descrição": [
            "Uma de: " + ", ".join(CLASSES), "CDB, LCI, Tesouro IPCA+, Ações, FII, Multimercado...",
            "Nome do ativo", "Ticker ou ISIN", "Emissor/gestor", "Corretora ou banco custodiante",
            "Quantidade", "Preço/PU de fechamento do mês", "Valor bruto na data", "IR/IOF previsto",
            "Valor líquido", "CDI, % CDI, IPCA, Pré, Selic, USD...", "Taxa contratada (texto)",
            "AAAA-MM-DD", "AAAA-MM-DD", "Prazo de resgate em dias (D+)", "Livre"],
    })
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        exemplo.to_excel(w, sheet_name="Posicoes", index=False)
        instr.to_excel(w, sheet_name="Instrucoes", index=False)
    return buf.getvalue()
