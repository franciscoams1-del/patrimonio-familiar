"""Estrutura familiar a partir dos vínculos (pai/mãe → filho) e do cônjuge."""
from __future__ import annotations

import pandas as pd

from core import db
from core.utils import fmt_cpf, idade


def membros(gid: int) -> pd.DataFrame:
    return db.ler("pessoas_fisicas", {"grupo_id": gid}, ordem=["data_nascimento", "nome"])


def vinculos_grupo(gid: int) -> pd.DataFrame:
    pf = db.ler("pessoas_fisicas", {"grupo_id": gid}, colunas=["cpf"])
    if pf.empty:
        return pd.DataFrame(columns=["cpf_origem", "cpf_destino", "tipo"])
    cpfs = pf["cpf"].tolist()
    v1 = db.ler("vinculos", {"cpf_origem": cpfs})
    v2 = db.ler("vinculos", {"cpf_destino": cpfs})
    v = pd.concat([v1, v2]).drop_duplicates(subset=["cpf_origem", "cpf_destino", "tipo"])
    return v


def pais_de(cpf: str, v: pd.DataFrame) -> list[str]:
    return v.loc[(v["cpf_destino"] == cpf) & (v["tipo"] == "PAI_MAE"), "cpf_origem"].tolist()


def filhos_de(cpf: str, v: pd.DataFrame) -> list[str]:
    return v.loc[(v["cpf_origem"] == cpf) & (v["tipo"] == "PAI_MAE"), "cpf_destino"].tolist()


def parentes(cpf: str, v: pd.DataFrame) -> dict:
    pais = pais_de(cpf, v)
    filhos = filhos_de(cpf, v)
    irmaos = sorted({f for p in pais for f in filhos_de(p, v)} - {cpf})
    avos = sorted({a for p in pais for a in pais_de(p, v)})
    netos = sorted({n for f in filhos for n in filhos_de(f, v)})
    return {"pais": pais, "filhos": filhos, "irmaos": irmaos, "avos": avos, "netos": netos}


def tabela_membros(gid: int) -> pd.DataFrame:
    pf = membros(gid)
    if pf.empty:
        return pd.DataFrame()
    v = vinculos_grupo(gid)
    todos = db.ler("pessoas_fisicas", colunas=["cpf", "nome"])
    nome = dict(zip(todos["cpf"], todos["nome"]))
    nomes = lambda lista: ", ".join(nome.get(c, fmt_cpf(c)) for c in lista) or "—"  # noqa: E731
    linhas = []
    for _, r in pf.iterrows():
        p = parentes(r["cpf"], v)
        linhas.append({
            "Nome": r["nome"], "CPF": fmt_cpf(r["cpf"]), "Idade": idade(r["data_nascimento"]),
            "Nascimento": r["data_nascimento"], "Profissão": r["profissao"] or "—",
            "Nacionalidade": r["nacionalidade"] or "—", "Estado civil": r["estado_civil"] or "—",
            "Regime de bens": r["regime_bens"] or "—",
            "Cônjuge": nome.get(r["cpf_conjuge"], fmt_cpf(r["cpf_conjuge"])) if r["cpf_conjuge"] else "—",
            "CPF do cônjuge": fmt_cpf(r["cpf_conjuge"]) if r["cpf_conjuge"] else "—",
            "Pais": nomes(p["pais"]), "Filhos": nomes(p["filhos"]),
            "CPF dos filhos": ", ".join(fmt_cpf(c) for c in p["filhos"]) or "—",
            "Irmãos": nomes(p["irmaos"]),
        })
    return pd.DataFrame(linhas)


def arvore_dot(gid: int) -> str | None:
    """Árvore em DOT: casais ligados por um nó de união; filhos descem do nó do casal."""
    pf = membros(gid)
    if pf.empty:
        return None
    v = vinculos_grupo(gid)
    cpfs = set(pf["cpf"])
    linhas = ['digraph G {', 'rankdir=TB; nodesep=0.35; ranksep=0.55; newrank=true;',
              'node [shape=box, style="rounded,filled", fillcolor="#f4f8fe", color="#257de0", '
              'fontname="Helvetica", fontsize=11, margin="0.15,0.06"];',
              'edge [color="#7a7a7a", arrowsize=0.6];']
    for _, r in pf.iterrows():
        i = idade(r["data_nascimento"])
        sub = fmt_cpf(r["cpf"]) + (f"\\n{i} anos" if i is not None else "")
        if r.get("profissao"):
            sub += f" · {r['profissao']}"
        cor = 'fillcolor="#fdf1ec", color="#f47230"' if r.get("falecido") else ""
        nome = str(r["nome"]).replace('"', "'")
        linhas.append(f'"{r["cpf"]}" [label="{nome}\\n{sub}" {cor}];')

    # casais
    casais = {}
    for _, r in pf.iterrows():
        c = r["cpf_conjuge"]
        if isinstance(c, str) and c in cpfs:
            par = tuple(sorted((r["cpf"], c)))
            if par not in casais:
                casais[par] = f"u_{par[0]}_{par[1]}"
                a, b = par
                u = casais[par]
                linhas.append(f'"{u}" [shape=point, width=0.08, color="#f47230", label=""];')
                linhas.append(f'{{rank=same; "{a}"; "{u}"; "{b}";}}')
                linhas.append(f'"{a}" -> "{u}" [dir=none, style=dashed, color="#f47230"];')
                linhas.append(f'"{u}" -> "{b}" [dir=none, style=dashed, color="#f47230"];')

    # filhos: do nó do casal quando ambos os pais são o casal; senão, do pai/mãe
    pais_por_filho: dict[str, list[str]] = {}
    for _, e in v.iterrows():
        if e["tipo"] == "PAI_MAE" and e["cpf_origem"] in cpfs and e["cpf_destino"] in cpfs:
            pais_por_filho.setdefault(e["cpf_destino"], []).append(e["cpf_origem"])
    for filho, pais in pais_por_filho.items():
        par = tuple(sorted(pais))
        if len(par) == 2 and par in casais:
            linhas.append(f'"{casais[par]}" -> "{filho}";')
        else:
            for p in pais:
                linhas.append(f'"{p}" -> "{filho}";')
    linhas.append("}")
    return "\n".join(linhas)
