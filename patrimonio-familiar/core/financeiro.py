"""Leitura das demonstrações de uma empresa (CNPJ) gravadas no banco."""
from __future__ import annotations

import pandas as pd

from core import db
from core.valuation import calc_bp, calc_dre


def carregar(cnpj: str) -> dict:
    """{'REALIZADO': {ano: {conta: valor}}, 'BALANCETE': {ano: {...}}, 'PROJECAO': {...}, 'meses': {ano: m}}"""
    df = db.ler("demonstrativos", {"cnpj": cnpj})
    out = {"REALIZADO": {}, "BALANCETE": {}, "PROJECAO": {}, "meses": {}}
    for _, r in df.iterrows():
        out[r["tipo"]].setdefault(int(r["ano"]), {})[r["conta"]] = r["valor"]
        if r["tipo"] == "BALANCETE":
            out["meses"][int(r["ano"])] = int(r["meses"] or 12)
    return out


def salvar_periodo(cnpj: str, tipo: str, ano: int, valores: dict, meses: int = 12) -> None:
    linhas = [{"cnpj": cnpj, "tipo": tipo, "ano": int(ano), "meses": int(meses), "conta": k,
               "valor": None if v is None or (isinstance(v, float) and pd.isna(v)) else float(v)}
              for k, v in valores.items()]
    db.substituir("demonstrativos", {"cnpj": cnpj, "tipo": tipo, "ano": int(ano)}, linhas)


def ultimo_balanco(cnpj: str) -> tuple[str | None, dict | None]:
    d = carregar(cnpj)
    if d["BALANCETE"]:
        ano = max(d["BALANCETE"])
        return f"Balancete {ano} ({d['meses'].get(ano, 12)} meses)", calc_bp(d["BALANCETE"][ano])
    if d["REALIZADO"]:
        ano = max(d["REALIZADO"])
        return f"Balanço {ano}", calc_bp(d["REALIZADO"][ano])
    return None, None


def ebitda_recente(cnpj: str) -> tuple[str | None, float | None]:
    d = carregar(cnpj)
    if d["BALANCETE"]:
        ano = max(d["BALANCETE"])
        m = d["meses"].get(ano, 12) or 12
        return f"{ano} anualizado ({m} meses)", calc_dre(d["BALANCETE"][ano], 12 / m)["ebitda"]
    if d["REALIZADO"]:
        ano = max(d["REALIZADO"])
        return str(ano), calc_dre(d["REALIZADO"][ano])["ebitda"]
    return None, None


def ultimo_valuation(cnpj: str) -> dict | None:
    v = db.ler("valuations", {"cnpj": cnpj}, ordem=["data"])
    if v.empty:
        return None
    return v.iloc[-1].to_dict()
