"""Funções utilitárias: CPF/CNPJ, formatação brasileira, datas."""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime

import pandas as pd


# ---------------------------------------------------------------------------
# CPF / CNPJ
# ---------------------------------------------------------------------------
def so_digitos(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def cpf_valido(cpf: str) -> bool:
    c = so_digitos(cpf)
    if len(c) != 11 or c == c[0] * 11:
        return False
    for i in (9, 10):
        soma = sum(int(c[j]) * ((i + 1) - j) for j in range(i))
        dig = (soma * 10) % 11 % 10
        if dig != int(c[i]):
            return False
    return True


def cnpj_valido(cnpj: str) -> bool:
    c = so_digitos(cnpj)
    if len(c) != 14 or c == c[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, pos in ((pesos1, 12), (pesos2, 13)):
        soma = sum(int(c[i]) * pesos[i] for i in range(len(pesos)))
        resto = soma % 11
        dig = 0 if resto < 2 else 11 - resto
        if dig != int(c[pos]):
            return False
    return True


def tipo_doc(doc: str) -> str | None:
    d = so_digitos(doc)
    if len(d) == 11:
        return "PF"
    if len(d) == 14:
        return "PJ"
    return None


def fmt_cpf(cpf: str) -> str:
    c = so_digitos(cpf)
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if len(c) == 11 else str(cpf or "")


def fmt_cnpj(cnpj: str) -> str:
    c = so_digitos(cnpj)
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if len(c) == 14 else str(cnpj or "")


def fmt_doc(doc: str) -> str:
    d = so_digitos(doc)
    return fmt_cpf(d) if len(d) == 11 else fmt_cnpj(d) if len(d) == 14 else str(doc or "")


def cpf_mascarado_confere(cpf: str, mascarado: str) -> bool:
    """A Receita publica o CPF de sócios mascarado (***123456**).
    Confere os 6 dígitos visíveis (posições 4 a 9)."""
    c = so_digitos(cpf)
    m = so_digitos(mascarado)
    return len(c) == 11 and len(m) == 6 and c[3:9] == m


def vazio(v) -> bool:
    """True para None, NaN, NaT e texto em branco."""
    if v is None:
        return True
    if isinstance(v, str):
        return v.strip() == ""
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def txt(v, padrao: str = "") -> str:
    return padrao if vazio(v) else str(v)


# ---------------------------------------------------------------------------
# Números
# ---------------------------------------------------------------------------
def num(v, padrao: float = 0.0) -> float:
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return padrao
        if isinstance(v, str):
            s = v.strip().replace("R$", "").replace("%", "").replace(" ", "")
            if s == "" or s == "-":
                return padrao
            if "," in s:
                s = s.replace(".", "").replace(",", ".")
            return float(s)
        f = float(v)
        return padrao if pd.isna(f) else f
    except (TypeError, ValueError):
        return padrao


def brl(v, casas: int = 2, prefixo: bool = True) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    s = f"{float(v):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}" if prefixo else s


def brl_mi(v) -> str:
    """Valor compacto: R$ 12,3 mi / R$ 850 mil."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    v = float(v)
    a = abs(v)
    if a >= 1e9:
        return f"R$ {v/1e9:,.2f} bi".replace(",", "X").replace(".", ",").replace("X", ".")
    if a >= 1e6:
        return f"R$ {v/1e6:,.2f} mi".replace(",", "X").replace(".", ",").replace("X", ".")
    if a >= 1e3:
        return f"R$ {v/1e3:,.1f} mil".replace(",", "X").replace(".", ",").replace("X", ".")
    return brl(v)


def pct(v, casas: int = 2) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return "—"
    return f"{float(v)*100:.{casas}f}%".replace(".", ",")


# ---------------------------------------------------------------------------
# Datas
# ---------------------------------------------------------------------------
def para_data(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        iso = isinstance(v, str) and len(v) >= 10 and v[4] == "-" and v[7] == "-"
        ts = pd.to_datetime(v[:10] if iso else v, dayfirst=not iso, errors="coerce")
        return None if pd.isna(ts) else ts.date()
    except Exception:
        return None


def fmt_data(v) -> str:
    d = para_data(v)
    return d.strftime("%d/%m/%Y") if d else "—"


def fim_do_mes(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def fim_mes_anterior(d: date | None = None) -> date:
    d = d or date.today()
    primeiro = date(d.year, d.month, 1)
    return fim_do_mes(date(primeiro.year - (primeiro.month == 1), 12 if primeiro.month == 1 else primeiro.month - 1, 1))


def meses_entre(inicio: date, fim: date) -> int:
    """Meses completos decorridos entre duas datas (>= 0)."""
    if not inicio or not fim or fim < inicio:
        return 0
    m = (fim.year - inicio.year) * 12 + (fim.month - inicio.month)
    if fim.day < inicio.day and fim != fim_do_mes(fim):
        m -= 1
    return max(m, 0)


def idade(nascimento, ref: date | None = None) -> int | None:
    n = para_data(nascimento)
    if not n:
        return None
    ref = ref or date.today()
    return ref.year - n.year - ((ref.month, ref.day) < (n.month, n.day))


def ultimos_fechamentos(n: int = 24, ref: date | None = None) -> list[date]:
    """Lista dos últimos n fins de mês (do mais recente para o mais antigo)."""
    d = fim_mes_anterior(ref) if ref is None or ref != fim_do_mes(ref) else ref
    out = []
    for _ in range(n):
        out.append(d)
        d = fim_mes_anterior(d)
    return out


MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def mes_ano(d) -> str:
    d = para_data(d)
    return f"{MESES_PT[d.month-1]}/{d.year}" if d else "—"
