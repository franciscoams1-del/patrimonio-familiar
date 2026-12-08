"""
Consolidação mensal do patrimônio e dos riscos do grupo familiar.

Regra para não contar duas vezes:
- O patrimônio líquido da FAMÍLIA soma, por pessoa física: aplicações + imóveis
  + participações em empresas (a valor de mercado) − dívidas − obrigações
  − contingências prováveis.
- Os ativos e dívidas das EMPRESAS aparecem no relatório (visão de risco), mas já
  estão refletidos no valor das participações; por isso não entram de novo na soma.
"""
from __future__ import annotations

import io
import json
from datetime import date, datetime

import pandas as pd

from core import db
from core.depreciacao import depreciacao_imovel
from core.utils import brl, fmt_data, fmt_doc, mes_ano, num, para_data

STATUS_ENCERRADOS = {"liquidado", "quitado", "pago", "encerrado"}
CONFORMIDADE_RUIM = {"pendente", "vencido", "irregular", "em andamento"}


def _ultimas_posicoes(docs: list[str], ref: date) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    pos = db.ler("posicoes", {"titular_doc": docs})
    if pos.empty:
        return pos
    pos["data_ref"] = pd.to_datetime(pos["data_ref"]).dt.date
    pos = pos[pos["data_ref"] <= ref]
    if pos.empty:
        return pos
    ult = pos.groupby("titular_doc")["data_ref"].transform("max")
    pos = pos[pos["data_ref"] == ult].copy()
    pos["valor"] = pos["valor_liquido"].fillna(pos["valor_bruto"]).fillna(0.0)
    pos["defasado"] = pos["data_ref"] < ref
    return pos


def _imoveis(docs: list[str], ref: date) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    im = db.ler("imoveis", {"titular_doc": docs})
    if im.empty:
        return im
    linhas = []
    for _, r in im.iterrows():
        dep = depreciacao_imovel(r["valor_aquisicao"], r["parcela_terreno"], r["vida_util_anos"],
                                 r["valor_residual_pct"], r["data_aquisicao"], ref,
                                 r["classificacao_contabil"], r["valor_laudo"])
        pct_prop = num(r["percentual_propriedade"], 100.0) / 100
        base = dep["valor_mercado"] if dep["valor_mercado"] else dep["valor_contabil"]
        linhas.append({**r.to_dict(), **dep, "valor_considerado": base * pct_prop,
                       "criterio": "Laudo de mercado" if dep["valor_mercado"] else "Valor contábil",
                       "custo_anual": num(r["iptu_anual"]) + num(r["condominio_anual"]) + num(r["outras_despesas_anual"])})
    return pd.DataFrame(linhas)


def _participacoes(docs: list[str]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    pa = db.ler("participacoes", {"titular_doc": docs})
    if pa.empty:
        return pa
    pa["valor"] = pa["valor_mercado"].fillna(pa["valor_contabil"]).fillna(0.0)
    pa["criterio"] = pa.apply(lambda r: (r["metodo_valor"] or "Mercado") if pd.notna(r["valor_mercado"])
                              else ("Contábil" if pd.notna(r["valor_contabil"]) else "Sem valor"), axis=1)
    return pa


def _dividas(docs: list[str]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    dv = db.ler("dividas", {"devedor_doc": docs})
    if dv.empty:
        return dv
    dv = dv[~dv["status"].fillna("").str.lower().isin(STATUS_ENCERRADOS)].copy()
    dv["saldo_devedor"] = dv["saldo_devedor"].fillna(0.0)
    return dv


def _obrigacoes(docs: list[str]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    ob = db.ler("obrigacoes", {"doc": docs})
    if ob.empty:
        return ob
    ob = ob[~ob["status"].fillna("").str.lower().isin(STATUS_ENCERRADOS)].copy()
    ob["valor"] = ob["valor"].fillna(0.0)
    return ob


def _processos(docs: list[str]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    pr = db.ler("processos", {"doc": docs})
    if pr.empty:
        return pr
    pr = pr[~pr["status"].fillna("").str.lower().str.contains("arquiv|baixad|extint|encerr", regex=True)].copy()
    pr["contingencia"] = pr.apply(
        lambda r: num(r["provisao"]) if pd.notna(r["provisao"]) else
        (num(r["valor_causa"]) if r["polo"] == "PASSIVO" and str(r["prob_perda"]).startswith("Prov") else 0.0), axis=1)
    return pr


def _scores(docs: list[str]) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    sc = db.ler("scores", {"doc": docs}, ordem=["data_consulta"])
    if sc.empty:
        return sc
    return sc.groupby("doc").tail(1)


def _conformidade(docs: list[str], ref: date) -> pd.DataFrame:
    if not docs:
        return pd.DataFrame()
    cf = db.ler("conformidades", {"titular_doc": docs})
    if cf.empty:
        return cf
    cf["validade"] = cf["validade"].map(para_data)
    venc = cf["validade"].map(lambda d: d is not None and d < ref)
    ruim = cf["status"].fillna("").str.lower().isin(CONFORMIDADE_RUIM)
    return cf[(ruim | venc) & (cf["status"].fillna("") != "Não se aplica")]


def consolidar(gid: int, ref: date) -> dict:
    tit = db.titulares_do_grupo(gid)
    docs = tit["doc"].tolist()
    nomes = dict(zip(tit["doc"], tit["nome"]))
    tipos = dict(zip(tit["doc"], tit["tipo"]))

    pos = _ultimas_posicoes(docs, ref)
    im = _imoveis(docs, ref)
    pa = _participacoes(docs)
    dv = _dividas(docs)
    ob = _obrigacoes(docs)
    pr = _processos(docs)
    sc = _scores(docs)
    cf = _conformidade(docs, ref)

    def soma(df, col_doc, col_val, doc):
        if df is None or df.empty:
            return 0.0
        return float(df.loc[df[col_doc] == doc, col_val].sum())

    linhas = []
    for d in docs:
        ap = soma(pos, "titular_doc", "valor", d)
        imv = soma(im, "titular_doc", "valor_considerado", d)
        par = soma(pa, "titular_doc", "valor", d)
        div = soma(dv, "devedor_doc", "saldo_devedor", d)
        obr = soma(ob, "doc", "valor", d)
        con = soma(pr, "doc", "contingencia", d)
        linhas.append({"doc": d, "Titular": nomes[d], "Tipo": tipos[d], "Aplicações": ap, "Imóveis": imv,
                       "Participações": par, "Total de ativos": ap + imv + par, "Dívidas": div,
                       "Obrigações": obr, "Contingências prováveis": con,
                       "Patrimônio líquido": ap + imv + par - div - obr - con})
    por_titular = pd.DataFrame(linhas)
    pf = por_titular[por_titular["Tipo"] == "PF"] if not por_titular.empty else por_titular

    tot = lambda df, c: float(df[c].sum()) if not df.empty else 0.0  # noqa: E731
    resumo = {
        "data_ref": ref, "aplicacoes": tot(pf, "Aplicações"), "imoveis": tot(pf, "Imóveis"),
        "participacoes": tot(pf, "Participações"), "total_ativos": tot(pf, "Total de ativos"),
        "dividas": tot(pf, "Dívidas"), "obrigacoes": tot(pf, "Obrigações"),
        "contingencias": tot(pf, "Contingências prováveis"), "patrimonio_liquido": tot(pf, "Patrimônio líquido"),
        # visão de risco do grupo inteiro (PF + PJ)
        "dividas_grupo": float(dv["saldo_devedor"].sum()) if not dv.empty else 0.0,
        "obrigacoes_grupo": float(ob["valor"].sum()) if not ob.empty else 0.0,
        "processos_passivo_qtd": int((pr["polo"] == "PASSIVO").sum()) if not pr.empty else 0,
        "processos_passivo_valor": float(pr.loc[pr["polo"] == "PASSIVO", "valor_causa"].fillna(0).sum()) if not pr.empty else 0.0,
        "processos_ativo_qtd": int((pr["polo"] == "ATIVO").sum()) if not pr.empty else 0,
        "processos_ativo_valor": float(pr.loc[pr["polo"] == "ATIVO", "valor_causa"].fillna(0).sum()) if not pr.empty else 0.0,
        "contingencias_grupo": float(pr["contingencia"].sum()) if not pr.empty else 0.0,
        "negativados": int(sc["negativado"].fillna(False).astype(bool).sum()) if not sc.empty else 0,
        "pendencias_conformidade": len(cf),
        "posicoes_defasadas": sorted({nomes.get(x, x) for x in pos.loc[pos["defasado"], "titular_doc"]}) if not pos.empty else [],
        "participacoes_sem_valor": int((pa["criterio"] == "Sem valor").sum()) if not pa.empty else 0,
    }
    return {"resumo": resumo, "por_titular": por_titular, "posicoes": pos, "imoveis": im,
            "participacoes": pa, "dividas": dv, "obrigacoes": ob, "processos": pr, "scores": sc,
            "conformidade": cf, "nomes": nomes, "tipos": tipos}


def fechar_mes(gid: int, ref: date, usuario: str) -> dict:
    c = consolidar(gid, ref)
    r = c["resumo"]
    det = {k: v for k, v in r.items() if k not in ("data_ref",)}
    db.upsert("fechamentos", {
        "grupo_id": gid, "data_ref": ref, "aplicacoes": r["aplicacoes"], "participacoes": r["participacoes"],
        "imoveis": r["imoveis"], "total_ativos": r["total_ativos"], "dividas": r["dividas"],
        "obrigacoes": r["obrigacoes"], "contingencias": r["contingencias"],
        "patrimonio_liquido": r["patrimonio_liquido"], "detalhes": json.dumps(det, default=str, ensure_ascii=False),
        "gerado_em": datetime.now(), "gerado_por": usuario,
    })
    db.auditar(usuario, "fechamento_mensal", f"grupo {gid} {ref}")
    return c


# ---------------------------------------------------------------------------
# Exportação
# ---------------------------------------------------------------------------
def _fmt_tab(df: pd.DataFrame, moeda: list[str]) -> str:
    if df is None or df.empty:
        return "<p class='vazio'>Sem registros.</p>"
    d = df.copy()
    for c in d.columns:
        if c in moeda:
            d[c] = d[c].map(lambda v: brl(v) if pd.notna(v) else "—")
        elif d[c].map(lambda v: isinstance(v, (date, datetime))).any():
            d[c] = d[c].map(fmt_data)
    return d.to_html(index=False, border=0, classes="t", na_rep="—", escape=True)


def html_relatorio(c: dict, nome_grupo: str, historico: pd.DataFrame, graficos_html: list[str] | None = None) -> str:
    r = c["resumo"]
    ref = r["data_ref"]
    pt = c["por_titular"].drop(columns=["doc"]) if not c["por_titular"].empty else c["por_titular"]
    moeda = ["Aplicações", "Imóveis", "Participações", "Total de ativos", "Dívidas", "Obrigações",
             "Contingências prováveis", "Patrimônio líquido", "Saldo devedor", "Valor", "Valor da causa",
             "Valor considerado", "Patrimônio líquido (família)"]

    def kpi(rot, val):
        return f"<div class='kpi'><div class='r'>{rot}</div><div class='v'>{brl(val, 0)}</div></div>"

    hist_html = ""
    if historico is not None and not historico.empty:
        h = historico[["data_ref", "total_ativos", "dividas", "patrimonio_liquido"]].copy()
        h["data_ref"] = h["data_ref"].map(mes_ano)
        h.columns = ["Mês", "Total de ativos", "Dívidas", "Patrimônio líquido"]
        h["Variação PL"] = h["Patrimônio líquido"].diff()
        hist_html = _fmt_tab(h, ["Total de ativos", "Dívidas", "Patrimônio líquido", "Variação PL"])

    dv = c["dividas"]
    dv_tab = pd.DataFrame()
    if not dv.empty:
        dv_tab = pd.DataFrame({
            "Devedor": dv["devedor_doc"].map(c["nomes"]), "Credor": dv["credor"], "Modalidade": dv["modalidade"],
            "Indexador": dv["indexador"], "Taxa % a.a.": dv["taxa_aa"], "Vencimento": dv["vencimento_final"],
            "Saldo devedor": dv["saldo_devedor"], "Status": dv["status"]})
    pr = c["processos"]
    pr_tab = pd.DataFrame()
    if not pr.empty:
        pr_tab = pd.DataFrame({"Parte": pr["doc"].map(c["nomes"]), "Processo": pr["numero"], "Tribunal": pr["tribunal"],
                               "Polo": pr["polo"], "Probabilidade de perda": pr["prob_perda"],
                               "Valor da causa": pr["valor_causa"], "Status": pr["status"]})
    alertas = []
    if r["negativados"]:
        alertas.append(f"{r['negativados']} CPF/CNPJ com negativação na última consulta de crédito.")
    if r["pendencias_conformidade"]:
        alertas.append(f"{r['pendencias_conformidade']} pendência(s) de conformidade em imóveis.")
    if r["posicoes_defasadas"]:
        alertas.append("Posição financeira não atualizada no mês para: " + ", ".join(r["posicoes_defasadas"]) + ".")
    if r["participacoes_sem_valor"]:
        alertas.append(f"{r['participacoes_sem_valor']} participação(ões) societária(s) sem valor atribuído.")
    alertas_html = "".join(f"<li>{a}</li>" for a in alertas) or "<li>Nenhum alerta no período.</li>"

    graf = "".join(graficos_html or [])
    return f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Relatório patrimonial – {nome_grupo} – {mes_ano(ref)}</title>
<style>
body{{font-family:Inter,Segoe UI,Arial,sans-serif;color:#191919;margin:32px;max-width:1100px}}
h1{{margin-bottom:0}} h2{{margin-top:32px;border-bottom:2px solid #257de0;padding-bottom:4px;font-size:1.2rem}}
.sub{{color:#666;margin-top:4px}} .kpis{{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0}}
.kpi{{border:1px solid #e3e3e3;border-radius:8px;padding:10px 14px;min-width:170px}}
.kpi .r{{font-size:.8rem;color:#666}} .kpi .v{{font-size:1.25rem;font-weight:600}}
table.t{{border-collapse:collapse;width:100%;font-size:.85rem}} table.t th{{background:#f4f6f8;text-align:left;padding:6px}}
table.t td{{border-top:1px solid #eee;padding:6px}} .vazio{{color:#888}} .nota{{font-size:.8rem;color:#666}}
@media print{{body{{margin:12mm}} h2{{page-break-after:avoid}}}}
</style></head><body>
<h1>Relatório de acompanhamento patrimonial</h1>
<div class="sub">{nome_grupo} · posição de {fmt_data(ref)} · gerado em {datetime.now():%d/%m/%Y %H:%M}</div>
<div class="kpis">{kpi("Patrimônio líquido da família", r["patrimonio_liquido"])}{kpi("Ativos (pessoas físicas)", r["total_ativos"])}
{kpi("Dívidas (pessoas físicas)", r["dividas"])}{kpi("Dívidas do grupo (PF + PJ)", r["dividas_grupo"])}
{kpi("Contingências prováveis (grupo)", r["contingencias_grupo"])}</div>
<h2>Alertas</h2><ul>{alertas_html}</ul>
{graf}
<h2>Patrimônio por titular</h2>{_fmt_tab(pt, moeda)}
<p class="nota">O patrimônio líquido da família soma apenas as pessoas físicas; ativos e dívidas das empresas
já estão refletidos no valor das participações.</p>
<h2>Evolução mensal</h2>{hist_html or "<p class='vazio'>Ainda não há meses fechados.</p>"}
<h2>Endividamento</h2>{_fmt_tab(dv_tab, moeda)}
<h2>Processos judiciais</h2>
<p>Polo passivo: {r["processos_passivo_qtd"]} processo(s), {brl(r["processos_passivo_valor"])} em valor de causa ·
Polo ativo: {r["processos_ativo_qtd"]} processo(s), {brl(r["processos_ativo_valor"])}</p>{_fmt_tab(pr_tab, moeda)}
<p class="nota">Documento de uso restrito do grupo familiar. Valores de mercado dependem de laudos, valuations e
relatórios de corretora informados pela equipe.</p>
</body></html>"""


def excel_relatorio(c: dict, historico: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    r = c["resumo"]
    resumo = pd.DataFrame([
        ("Data de referência", fmt_data(r["data_ref"])),
        ("Patrimônio líquido da família", r["patrimonio_liquido"]),
        ("Aplicações (PF)", r["aplicacoes"]), ("Imóveis (PF)", r["imoveis"]),
        ("Participações (PF)", r["participacoes"]), ("Dívidas (PF)", r["dividas"]),
        ("Obrigações (PF)", r["obrigacoes"]), ("Contingências prováveis (PF)", r["contingencias"]),
        ("Dívidas do grupo (PF+PJ)", r["dividas_grupo"]), ("Contingências prováveis (grupo)", r["contingencias_grupo"]),
        ("Processos polo passivo (qtd)", r["processos_passivo_qtd"]),
        ("Processos polo passivo (valor)", r["processos_passivo_valor"]),
        ("CPFs/CNPJs negativados", r["negativados"]), ("Pendências de conformidade", r["pendencias_conformidade"]),
    ], columns=["Indicador", "Valor"])

    def limpa(df, drop=("arquivo",)):
        if df is None or df.empty:
            return pd.DataFrame({"": ["Sem registros"]})
        d = df.drop(columns=[x for x in drop if x in df.columns])
        for col in ("titular_doc", "doc", "devedor_doc"):
            if col in d.columns:
                d.insert(0, "Nome", d[col].map(c["nomes"]))
                d[col] = d[col].map(fmt_doc)
                break
        return d

    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        resumo.to_excel(w, sheet_name="Resumo", index=False)
        pt = c["por_titular"].copy()
        if not pt.empty:
            pt["doc"] = pt["doc"].map(fmt_doc)
            pt = pt.rename(columns={"doc": "CPF/CNPJ"})
        (pt if not pt.empty else limpa(pt)).to_excel(w, sheet_name="Por titular", index=False)
        limpa(historico).to_excel(w, sheet_name="Evolução", index=False)
        limpa(c["posicoes"]).to_excel(w, sheet_name="Aplicações", index=False)
        limpa(c["imoveis"]).to_excel(w, sheet_name="Imóveis", index=False)
        limpa(c["participacoes"]).to_excel(w, sheet_name="Participações", index=False)
        limpa(c["dividas"]).to_excel(w, sheet_name="Dívidas", index=False)
        limpa(c["obrigacoes"]).to_excel(w, sheet_name="Obrigações", index=False)
        limpa(c["processos"]).to_excel(w, sheet_name="Processos", index=False)
        limpa(c["scores"]).to_excel(w, sheet_name="Crédito", index=False)
        limpa(c["conformidade"]).to_excel(w, sheet_name="Conformidade", index=False)
        for ws in w.book.worksheets:
            for col in ws.columns:
                largura = max(len(str(cel.value or "")) for cel in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, largura + 2), 50)
    return buf.getvalue()
