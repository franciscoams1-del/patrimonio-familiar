"""
Banco de dados do sistema.

- Padrão: SQLite (arquivo data/patrimonio.db).
- Opcional: qualquer banco aceito pelo SQLAlchemy (ex.: PostgreSQL) informando
  DATABASE_URL nos "secrets" do Streamlit. Útil no Streamlit Community Cloud,
  onde arquivos locais são apagados quando o app reinicia.

Regra de modelagem: toda informação está ligada a um CPF ou a um CNPJ
(somente dígitos). Tabelas com dono genérico usam as colunas
`titular_doc` (CPF ou CNPJ) e `titular_tipo` ('PF' ou 'PJ').
"""
from __future__ import annotations

import os
from datetime import datetime, date
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import streamlit as st
from sqlalchemy import (
    Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, LargeBinary,
    MetaData, PrimaryKeyConstraint, String, Table, Text, UniqueConstraint,
    create_engine, delete, event, insert, select, update, and_, func,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

# ---------------------------------------------------------------------------
# Tabelas
# ---------------------------------------------------------------------------
grupos = Table(
    "grupos", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("nome", String(200), nullable=False, unique=True),
    Column("descricao", Text),
    Column("criado_em", DateTime, default=datetime.now),
)

usuarios = Table(
    "usuarios", metadata,
    Column("username", String(80), primary_key=True),
    Column("nome", String(200)),
    Column("email", String(200)),
    Column("senha_hash", String(300), nullable=False),
    Column("papel", String(20), nullable=False),  # admin | gestor | cliente
    Column("ativo", Boolean, default=True),
    Column("trocar_senha", Boolean, default=True),
    Column("tentativas", Integer, default=0),
    Column("bloqueado_ate", DateTime),
    Column("ultimo_login", DateTime),
    Column("criado_em", DateTime, default=datetime.now),
)

usuario_grupo = Table(
    "usuario_grupo", metadata,
    Column("username", String(80), ForeignKey("usuarios.username", ondelete="CASCADE")),
    Column("grupo_id", Integer, ForeignKey("grupos.id", ondelete="CASCADE")),
    PrimaryKeyConstraint("username", "grupo_id"),
)

# --- Pessoas físicas (chave = CPF) -----------------------------------------
pessoas_fisicas = Table(
    "pessoas_fisicas", metadata,
    Column("cpf", String(11), primary_key=True),
    Column("grupo_id", Integer, ForeignKey("grupos.id")),
    Column("nome", String(200), nullable=False),
    Column("data_nascimento", Date),
    Column("sexo", String(20)),
    Column("rg", String(30)),
    Column("orgao_emissor", String(30)),
    Column("email", String(200)),
    Column("telefone", String(40)),
    Column("endereco", String(300)),
    Column("cidade", String(100)),
    Column("uf", String(2)),
    Column("cep", String(9)),
    Column("profissao", String(120)),
    Column("empregador", String(200)),
    Column("nacionalidade", String(80)),
    Column("outras_nacionalidades", String(200)),
    Column("naturalidade", String(120)),
    Column("estado_civil", String(40)),
    Column("regime_bens", String(80)),
    Column("cpf_conjuge", String(11)),
    Column("data_casamento", Date),
    Column("pacto_antenupcial", Boolean, default=False),
    Column("falecido", Boolean, default=False),
    Column("observacoes", Text),
    Column("atualizado_em", DateTime, default=datetime.now),
    Column("atualizado_por", String(80)),
)

# Vínculo de parentesco: cpf_origem é PAI/MÃE de cpf_destino.
# Irmãos e avós são deduzidos a partir destes vínculos (não se cadastra duas vezes).
vinculos = Table(
    "vinculos", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cpf_origem", String(11), ForeignKey("pessoas_fisicas.cpf", ondelete="CASCADE"), nullable=False),
    Column("cpf_destino", String(11), ForeignKey("pessoas_fisicas.cpf", ondelete="CASCADE"), nullable=False),
    Column("tipo", String(20), nullable=False, default="PAI_MAE"),
    Column("descricao", String(120)),
    UniqueConstraint("cpf_origem", "cpf_destino", "tipo", name="uq_vinculo"),
)

# --- Pessoas jurídicas (chave = CNPJ) ---------------------------------------
pessoas_juridicas = Table(
    "pessoas_juridicas", metadata,
    Column("cnpj", String(14), primary_key=True),
    Column("grupo_id", Integer, ForeignKey("grupos.id")),
    Column("razao_social", String(250), nullable=False),
    Column("nome_fantasia", String(250)),
    Column("situacao", String(60)),
    Column("data_situacao", Date),
    Column("data_abertura", Date),
    Column("natureza_juridica", String(200)),
    Column("porte", String(60)),
    Column("capital_social", Float),
    Column("cnae_principal", String(20)),
    Column("cnae_descricao", String(300)),
    Column("cnaes_secundarios", Text),   # JSON
    Column("logradouro", String(250)),
    Column("numero", String(30)),
    Column("complemento", String(150)),
    Column("bairro", String(120)),
    Column("municipio", String(120)),
    Column("uf", String(2)),
    Column("cep", String(9)),
    Column("email", String(200)),
    Column("telefone", String(60)),
    Column("opcao_simples", String(10)),
    Column("opcao_mei", String(10)),
    Column("regime_tributario", String(60)),
    Column("qsa_json", Text),            # JSON do quadro de sócios
    Column("fonte", String(60)),
    Column("consultado_em", DateTime),
    Column("observacoes", Text),
    Column("atualizado_em", DateTime, default=datetime.now),
)

# --- Participações societárias (CPF/CNPJ -> CNPJ) ---------------------------
participacoes = Table(
    "participacoes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("titular_doc", String(14), nullable=False),
    Column("titular_tipo", String(2), nullable=False),
    Column("cnpj_investida", String(14), nullable=False),
    Column("nome_investida", String(250)),
    Column("percentual", Float),             # 0-100
    Column("qtd_quotas", Float),
    Column("valor_contabil", Float),
    Column("metodo_valor", String(60)),
    Column("valor_mercado", Float),
    Column("data_ref", Date),
    Column("observacoes", Text),
    UniqueConstraint("titular_doc", "cnpj_investida", name="uq_participacao"),
)

# --- Ativos mobiliários / aplicações ----------------------------------------
relatorios_corretora = Table(
    "relatorios_corretora", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("titular_doc", String(14), nullable=False),
    Column("titular_tipo", String(2), nullable=False),
    Column("data_ref", Date, nullable=False),
    Column("instituicao", String(150)),
    Column("nome_arquivo", String(250)),
    Column("arquivo", LargeBinary),
    Column("linhas_importadas", Integer, default=0),
    Column("enviado_em", DateTime, default=datetime.now),
    Column("enviado_por", String(80)),
)

posicoes = Table(
    "posicoes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("titular_doc", String(14), nullable=False),
    Column("titular_tipo", String(2), nullable=False),
    Column("data_ref", Date, nullable=False),          # fechamento do mês
    Column("classe", String(40)),                       # Renda fixa, Renda variável, Fundos...
    Column("subclasse", String(80)),                    # CDB, LCI, Ações, FII, Tesouro IPCA+...
    Column("ativo", String(200)),
    Column("codigo", String(40)),                       # ticker / ISIN
    Column("emissor", String(200)),
    Column("instituicao", String(150)),
    Column("quantidade", Float),
    Column("preco_unitario", Float),
    Column("valor_bruto", Float),
    Column("ir_previsto", Float),
    Column("valor_liquido", Float),
    Column("indexador", String(30)),
    Column("taxa", String(40)),
    Column("data_aplicacao", Date),
    Column("vencimento", Date),
    Column("liquidez_dias", Integer),
    Column("relatorio_id", Integer),
    Column("observacoes", Text),
)

# --- Demonstrações financeiras por CNPJ -------------------------------------
# tipo: REALIZADO (anual), BALANCETE (ano corrente, `meses` acumulados), PROJECAO
demonstrativos = Table(
    "demonstrativos", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cnpj", String(14), ForeignKey("pessoas_juridicas.cnpj", ondelete="CASCADE"), nullable=False),
    Column("tipo", String(12), nullable=False),
    Column("ano", Integer, nullable=False),
    Column("meses", Integer, default=12),
    Column("conta", String(60), nullable=False),
    Column("valor", Float),
    UniqueConstraint("cnpj", "tipo", "ano", "conta", name="uq_demonstrativo"),
)

valuations = Table(
    "valuations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cnpj", String(14), nullable=False),
    Column("data", DateTime, default=datetime.now),
    Column("usuario", String(80)),
    Column("parametros", Text),   # JSON
    Column("resultado", Text),    # JSON
    Column("wacc", Float),
    Column("valor_firma", Float),
    Column("valor_equity", Float),
)

# --- Imóveis (chave = CPF/CNPJ + matrícula) ---------------------------------
imoveis = Table(
    "imoveis", metadata,
    Column("titular_doc", String(14), nullable=False),
    Column("matricula", String(60), nullable=False),
    Column("titular_tipo", String(2), nullable=False),
    Column("cartorio", String(200)),
    Column("percentual_propriedade", Float, default=100.0),
    Column("tipo", String(60)),
    Column("caracteristicas", Text),
    Column("endereco", String(300)),
    Column("municipio", String(120)),
    Column("uf", String(2)),
    Column("cep", String(9)),
    Column("area_terreno", Float),
    Column("area_construida", Float),
    Column("inscricao_iptu", String(60)),
    Column("uso", String(60)),
    Column("receita_aluguel_mensal", Float),
    Column("classificacao_contabil", String(80)),
    Column("data_aquisicao", Date),
    Column("valor_aquisicao", Float),
    Column("parcela_terreno", Float),
    Column("vida_util_anos", Float, default=25.0),
    Column("valor_residual_pct", Float, default=0.0),
    Column("valor_laudo", Float),
    Column("data_laudo", Date),
    Column("avaliador", String(200)),
    Column("iptu_anual", Float),
    Column("condominio_anual", Float),
    Column("outras_despesas_anual", Float),
    Column("descricao_outras_despesas", String(300)),
    Column("observacoes", Text),
    Column("atualizado_em", DateTime, default=datetime.now),
    PrimaryKeyConstraint("titular_doc", "matricula"),
)

conformidades = Table(
    "conformidades", metadata,
    Column("titular_doc", String(14), nullable=False),
    Column("matricula", String(60), nullable=False),
    Column("orgao", String(60), nullable=False),
    Column("status", String(40)),
    Column("validade", Date),
    Column("documento_ref", String(200)),
    Column("observacoes", Text),
    PrimaryKeyConstraint("titular_doc", "matricula", "orgao"),
)

# --- Documentos anexos (PDF, Excel) – sempre ligados a CPF/CNPJ -------------
documentos = Table(
    "documentos", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("titular_doc", String(14), nullable=False),
    Column("titular_tipo", String(2), nullable=False),
    Column("entidade", String(30)),       # IMOVEL, EMPRESA, PESSOA, CREDITO, DIVIDA, PROCESSO
    Column("referencia", String(100)),    # ex.: matrícula do imóvel
    Column("categoria", String(120)),
    Column("nome_arquivo", String(250)),
    Column("mime", String(120)),
    Column("tamanho", Integer),
    Column("arquivo", LargeBinary),
    Column("observacoes", Text),
    Column("enviado_em", DateTime, default=datetime.now),
    Column("enviado_por", String(80)),
)

# --- Crédito: scores e pendências -------------------------------------------
scores = Table(
    "scores", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("doc", String(14), nullable=False),
    Column("tipo_doc", String(2), nullable=False),
    Column("data_consulta", Date, nullable=False),
    Column("fonte", String(60)),
    Column("score", Float),
    Column("faixa_risco", String(60)),
    Column("negativado", Boolean, default=False),
    Column("qtd_pendencias", Integer),
    Column("valor_pendencias", Float),
    Column("protestos_qtd", Integer),
    Column("protestos_valor", Float),
    Column("cheques_sem_fundo", Integer),
    Column("detalhes", Text),
    Column("consultado_por", String(80)),
)

# --- Processos judiciais ----------------------------------------------------
processos = Table(
    "processos", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("doc", String(14), nullable=False),
    Column("tipo_doc", String(2), nullable=False),
    Column("numero", String(40), nullable=False),
    Column("tribunal", String(80)),
    Column("orgao_julgador", String(200)),
    Column("classe", String(200)),
    Column("assunto", String(300)),
    Column("polo", String(20)),               # ATIVO | PASSIVO | OUTRO
    Column("parte_contraria", String(300)),
    Column("valor_causa", Float),
    Column("status", String(60)),
    Column("data_distribuicao", Date),
    Column("ultima_movimentacao", Text),
    Column("data_ultima_mov", Date),
    Column("prob_perda", String(30)),         # Provável | Possível | Remota | Não avaliado
    Column("provisao", Float),
    Column("fonte", String(60)),
    Column("atualizado_em", DateTime, default=datetime.now),
    Column("observacoes", Text),
    UniqueConstraint("doc", "numero", name="uq_processo"),
)

# --- Endividamento ----------------------------------------------------------
dividas = Table(
    "dividas", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("devedor_doc", String(14), nullable=False),
    Column("devedor_tipo", String(2), nullable=False),
    Column("credor", String(200)),
    Column("modalidade", String(120)),
    Column("numero_contrato", String(80)),
    Column("data_contratacao", Date),
    Column("vencimento_final", Date),
    Column("valor_original", Float),
    Column("saldo_devedor", Float),
    Column("indexador", String(30)),
    Column("taxa_aa", Float),                 # % a.a. (pré) ou spread sobre o indexador
    Column("periodicidade", String(30)),
    Column("sistema_amortizacao", String(30)),
    Column("carencia_meses", Integer),
    Column("parcelas_totais", Integer),
    Column("parcelas_restantes", Integer),
    Column("valor_parcela", Float),
    Column("garantias", String(300)),
    Column("avalistas", String(300)),
    Column("covenants", String(300)),
    Column("despesa_financeira_12m", Float),
    Column("data_ref", Date),
    Column("status", String(40)),
    Column("observacoes", Text),
)

obrigacoes = Table(
    "obrigacoes", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("doc", String(14), nullable=False),
    Column("tipo_doc", String(2), nullable=False),
    Column("tipo", String(60)),
    Column("descricao", String(300)),
    Column("credor", String(200)),
    Column("valor", Float),
    Column("vencimento", Date),
    Column("recorrencia", String(40)),
    Column("status", String(40)),
    Column("observacoes", Text),
)

# --- Fechamento mensal do grupo (histórico) ---------------------------------
fechamentos = Table(
    "fechamentos", metadata,
    Column("grupo_id", Integer, nullable=False),
    Column("data_ref", Date, nullable=False),
    Column("aplicacoes", Float),
    Column("participacoes", Float),
    Column("imoveis", Float),
    Column("total_ativos", Float),
    Column("dividas", Float),
    Column("obrigacoes", Float),
    Column("contingencias", Float),
    Column("patrimonio_liquido", Float),
    Column("detalhes", Text),
    Column("gerado_em", DateTime, default=datetime.now),
    Column("gerado_por", String(80)),
    PrimaryKeyConstraint("grupo_id", "data_ref"),
)

# --- Dados de mercado capturados (cache persistente) ------------------------
mercado = Table(
    "mercado", metadata,
    Column("chave", String(60), primary_key=True),
    Column("valor", Float),
    Column("data_ref", String(30)),
    Column("fonte", String(200)),
    Column("atualizado_em", DateTime, default=datetime.now),
)

config = Table(
    "config", metadata,
    Column("chave", String(80), primary_key=True),
    Column("valor", Text),
)

auditoria = Table(
    "auditoria", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ts", DateTime, default=datetime.now),
    Column("usuario", String(80)),
    Column("acao", String(80)),
    Column("detalhe", Text),
)

T = metadata.tables  # atalho: T["pessoas_fisicas"]


# ---------------------------------------------------------------------------
# Conexão
# ---------------------------------------------------------------------------
def _database_url() -> str:
    url = None
    try:
        url = st.secrets.get("DATABASE_URL")
    except Exception:
        url = None
    url = url or os.environ.get("DATABASE_URL")
    if url:
        # Supabase/Heroku às vezes entregam "postgres://"
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]  # driver psycopg 3
        return url
    pasta = Path(__file__).resolve().parent.parent / "data"
    pasta.mkdir(exist_ok=True)
    return f"sqlite:///{pasta / 'patrimonio.db'}"


def sqlite_path() -> Path | None:
    url = _database_url()
    if url.startswith("sqlite:///"):
        return Path(url.replace("sqlite:///", "", 1))
    return None


@st.cache_resource(show_spinner=False)
def get_engine() -> Engine:
    url = _database_url()
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args={"check_same_thread": False})

        @event.listens_for(eng, "connect")
        def _pragma(dbapi_con, _):
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    else:
        eng = create_engine(url, pool_pre_ping=True)
    metadata.create_all(eng)
    return eng


def is_sqlite() -> bool:
    return get_engine().dialect.name == "sqlite"


# ---------------------------------------------------------------------------
# Utilitários de leitura/escrita
# ---------------------------------------------------------------------------
def _clean(v: Any) -> Any:
    """Converte NaN/NaT/numpy em tipos Python aceitos pelo banco."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if hasattr(v, "item") and not isinstance(v, (bytes, bytearray)):
        try:
            return v.item()
        except Exception:
            return v
    return v


def _coerce_row(table: Table, row: dict) -> dict:
    """Mantém apenas colunas da tabela e ajusta tipos (datas, números)."""
    out = {}
    for k, v in row.items():
        if k not in table.c:
            continue
        v = _clean(v)
        col_type = table.c[k].type
        if v is not None:
            if isinstance(col_type, Date) and not isinstance(col_type, DateTime):
                if isinstance(v, datetime):
                    v = v.date()
                elif isinstance(v, str):
                    v = pd.to_datetime(v, dayfirst=False, errors="coerce")
                    v = None if pd.isna(v) else v.date()
            elif isinstance(col_type, DateTime):
                if isinstance(v, date) and not isinstance(v, datetime):
                    v = datetime(v.year, v.month, v.day)
                elif isinstance(v, str):
                    v = pd.to_datetime(v, errors="coerce")
                    v = None if pd.isna(v) else v.to_pydatetime()
            elif isinstance(col_type, Float):
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    v = None
            elif isinstance(col_type, Integer):
                try:
                    v = int(float(v))
                except (TypeError, ValueError):
                    v = None
            elif isinstance(col_type, Boolean):
                if isinstance(v, str):
                    v = v.strip().lower() in ("1", "sim", "s", "true", "verdadeiro", "x")
                else:
                    v = bool(v)
            elif isinstance(col_type, (String, Text)) and not isinstance(v, str):
                v = str(v)
        out[k] = v
    return out


def _where(table: Table, filtros: dict | None):
    conds = []
    for k, v in (filtros or {}).items():
        col = table.c[k]
        if isinstance(v, (list, tuple, set)):
            conds.append(col.in_(list(v)))
        else:
            conds.append(col == v)
    return and_(*conds) if conds else None


def ler(nome: str, filtros: dict | None = None, ordem: Iterable[str] | None = None,
        colunas: Iterable[str] | None = None) -> pd.DataFrame:
    """SELECT simples devolvendo DataFrame (com tipos convertidos)."""
    table = T[nome]
    cols = [table.c[c] for c in colunas] if colunas else [table]
    stmt = select(*cols)
    w = _where(table, filtros)
    if w is not None:
        stmt = stmt.where(w)
    if ordem:
        stmt = stmt.order_by(*[table.c[o] for o in ordem])
    with get_engine().connect() as con:
        res = con.execute(stmt)
        nomes = list(res.keys())
        df = pd.DataFrame(res.fetchall(), columns=nomes, dtype=object)
    # Tipos previsíveis em qualquer versão do pandas: números como float,
    # textos/datas como objetos Python (ausente = None).
    for c in nomes:
        if c in table.c and isinstance(table.c[c].type, (Float, Integer)) and not isinstance(table.c[c].type, Boolean):
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def um(nome: str, filtros: dict) -> dict | None:
    df = ler(nome, filtros)
    if df.empty:
        return None
    return {k: _clean(v) for k, v in df.iloc[0].to_dict().items()}


def inserir(nome: str, row: dict) -> Any:
    table = T[nome]
    data = _coerce_row(table, row)
    with get_engine().begin() as con:
        res = con.execute(insert(table).values(**data))
        pk = res.inserted_primary_key
    return pk[0] if pk and len(pk) == 1 else pk


def inserir_varios(nome: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    table = T[nome]
    data = [_coerce_row(table, r) for r in rows]
    with get_engine().begin() as con:
        con.execute(insert(table), data)
    return len(data)


def upsert(nome: str, row: dict, chaves: list[str] | None = None) -> None:
    """Insere ou atualiza pela chave primária (ou pelas colunas `chaves`)."""
    table = T[nome]
    data = _coerce_row(table, row)
    chaves = chaves or [c.name for c in table.primary_key.columns]
    eng = get_engine()
    if eng.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    elif eng.dialect.name == "postgresql":  # inclui postgresql+psycopg
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        dialect_insert = None

    if dialect_insert is not None:
        stmt = dialect_insert(table).values(**data)
        atualizar = {k: stmt.excluded[k] for k in data if k not in chaves}
        if atualizar:
            stmt = stmt.on_conflict_do_update(index_elements=chaves, set_=atualizar)
        else:
            stmt = stmt.on_conflict_do_nothing(index_elements=chaves)
        with eng.begin() as con:
            con.execute(stmt)
        return

    # Fallback genérico
    filtros = {k: data[k] for k in chaves}
    with eng.begin() as con:
        existe = con.execute(select(func.count()).select_from(table).where(_where(table, filtros))).scalar()
        if existe:
            con.execute(update(table).where(_where(table, filtros)).values(**data))
        else:
            con.execute(insert(table).values(**data))


def atualizar(nome: str, filtros: dict, valores: dict) -> int:
    table = T[nome]
    data = _coerce_row(table, valores)
    with get_engine().begin() as con:
        res = con.execute(update(table).where(_where(table, filtros)).values(**data))
    return res.rowcount


def apagar(nome: str, filtros: dict) -> int:
    if not filtros:
        raise ValueError("Exclusão sem filtro bloqueada por segurança.")
    table = T[nome]
    with get_engine().begin() as con:
        res = con.execute(delete(table).where(_where(table, filtros)))
    return res.rowcount


def substituir(nome: str, filtros: dict, rows: list[dict]) -> int:
    """Apaga as linhas do escopo `filtros` e grava `rows` (numa só transação)."""
    table = T[nome]
    data = []
    for r in rows:
        r = {**r, **filtros}
        r.pop("id", None)
        data.append(_coerce_row(table, r))
    with get_engine().begin() as con:
        con.execute(delete(table).where(_where(table, filtros)))
        if data:
            con.execute(insert(table), data)
    return len(data)


def substituir_escopo(nome: str, filtros: dict, rows: list[dict]) -> int:
    """Como `substituir`, mas o escopo pode ter listas (ex.: todos os CPFs/CNPJs de um grupo)
    e as linhas trazem seus próprios valores de chave."""
    table = T[nome]
    data = []
    for r in rows:
        r = dict(r)
        r.pop("id", None)
        data.append(_coerce_row(table, r))
    with get_engine().begin() as con:
        con.execute(delete(table).where(_where(table, filtros)))
        if data:
            con.execute(insert(table), data)
    return len(data)


def contar(nome: str, filtros: dict | None = None) -> int:
    table = T[nome]
    stmt = select(func.count()).select_from(table)
    w = _where(table, filtros)
    if w is not None:
        stmt = stmt.where(w)
    with get_engine().connect() as con:
        return int(con.execute(stmt).scalar() or 0)


def auditar(usuario: str | None, acao: str, detalhe: str = "") -> None:
    try:
        inserir("auditoria", {"usuario": usuario, "acao": acao, "detalhe": detalhe[:2000],
                              "ts": datetime.now()})
    except Exception:
        pass


def get_config(chave: str, padrao: str | None = None) -> str | None:
    r = um("config", {"chave": chave})
    return r["valor"] if r and r.get("valor") not in (None, "") else padrao


def set_config(chave: str, valor: str) -> None:
    upsert("config", {"chave": chave, "valor": valor})


# ---------------------------------------------------------------------------
# Consultas de domínio usadas em várias telas
# ---------------------------------------------------------------------------
def titulares_do_grupo(grupo_id: int) -> pd.DataFrame:
    """Todos os CPFs e CNPJs de um grupo familiar: colunas doc, tipo, nome, rotulo."""
    pf = ler("pessoas_fisicas", {"grupo_id": grupo_id}, ordem=["nome"], colunas=["cpf", "nome"])
    pj = ler("pessoas_juridicas", {"grupo_id": grupo_id}, ordem=["razao_social"],
             colunas=["cnpj", "razao_social"])
    from core.utils import fmt_doc
    linhas = []
    for _, r in pf.iterrows():
        linhas.append({"doc": r["cpf"], "tipo": "PF", "nome": r["nome"],
                       "rotulo": f"👤 {r['nome']} — {fmt_doc(r['cpf'])}"})
    for _, r in pj.iterrows():
        linhas.append({"doc": r["cnpj"], "tipo": "PJ", "nome": r["razao_social"],
                       "rotulo": f"🏢 {r['razao_social']} — {fmt_doc(r['cnpj'])}"})
    return pd.DataFrame(linhas, columns=["doc", "tipo", "nome", "rotulo"])


def init_db() -> None:
    get_engine()
