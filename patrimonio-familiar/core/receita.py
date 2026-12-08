"""
Consulta de CNPJ com dados públicos da Receita Federal.

A Receita não oferece API gratuita aberta (o site oficial usa captcha; a API
oficial é paga via Serpro). Usamos serviços que redistribuem os dados abertos
do CNPJ, em ordem de tentativa:
  1. BrasilAPI        https://brasilapi.com.br/api/cnpj/v1/{cnpj}
  2. CNPJá (aberta)   https://open.cnpja.com/office/{cnpj}
  3. ReceitaWS        https://receitaws.com.br/v1/cnpj/{cnpj}   (limite de 3 consultas/min)
O link do comprovante oficial da Receita é exibido para conferência.
"""
from __future__ import annotations

import json

import requests

from core.utils import para_data, so_digitos

UA = {"User-Agent": "Mozilla/5.0 (Acompanhamento Patrimonial)"}
LINK_RECEITA = "https://solucoes.receita.fazenda.gov.br/Servicos/cnpjreva/Cnpjreva_Solicitacao.asp?cnpj={cnpj}"


def link_comprovante(cnpj: str) -> str:
    return LINK_RECEITA.format(cnpj=so_digitos(cnpj))


def _brasilapi(cnpj: str) -> dict:
    r = requests.get(f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}", headers=UA, timeout=20)
    r.raise_for_status()
    j = r.json()
    tel = " / ".join(x for x in [j.get("ddd_telefone_1"), j.get("ddd_telefone_2")] if x)
    qsa = [{
        "nome": s.get("nome_socio"),
        "documento": s.get("cnpj_cpf_do_socio"),
        "qualificacao": s.get("qualificacao_socio"),
        "data_entrada": s.get("data_entrada_sociedade"),
        "faixa_etaria": s.get("faixa_etaria"),
        "pais": s.get("pais"),
    } for s in j.get("qsa") or []]
    tipo_log = j.get("descricao_tipo_de_logradouro") or ""
    return {
        "razao_social": j.get("razao_social"),
        "nome_fantasia": j.get("nome_fantasia"),
        "situacao": j.get("descricao_situacao_cadastral"),
        "data_situacao": para_data(j.get("data_situacao_cadastral")),
        "data_abertura": para_data(j.get("data_inicio_atividade")),
        "natureza_juridica": j.get("natureza_juridica"),
        "porte": j.get("porte") or j.get("descricao_porte"),
        "capital_social": j.get("capital_social"),
        "cnae_principal": str(j.get("cnae_fiscal") or ""),
        "cnae_descricao": j.get("cnae_fiscal_descricao"),
        "cnaes_secundarios": [{"codigo": c.get("codigo"), "descricao": c.get("descricao")}
                              for c in j.get("cnaes_secundarios") or [] if c.get("codigo")],
        "logradouro": f"{tipo_log} {j.get('logradouro') or ''}".strip(),
        "numero": j.get("numero"),
        "complemento": j.get("complemento"),
        "bairro": j.get("bairro"),
        "municipio": j.get("municipio"),
        "uf": j.get("uf"),
        "cep": j.get("cep"),
        "email": j.get("email"),
        "telefone": tel,
        "opcao_simples": "Sim" if j.get("opcao_pelo_simples") else "Não" if j.get("opcao_pelo_simples") is False else None,
        "opcao_mei": "Sim" if j.get("opcao_pelo_mei") else "Não" if j.get("opcao_pelo_mei") is False else None,
        "qsa": qsa,
        "fonte": "BrasilAPI (dados abertos da Receita Federal)",
    }


def _cnpja(cnpj: str) -> dict:
    r = requests.get(f"https://open.cnpja.com/office/{cnpj}", headers=UA, timeout=20)
    r.raise_for_status()
    j = r.json()
    emp = j.get("company") or {}
    end = j.get("address") or {}
    qsa = []
    for m in emp.get("members") or []:
        p = m.get("person") or {}
        qsa.append({"nome": p.get("name"), "documento": p.get("taxId"),
                    "qualificacao": (m.get("role") or {}).get("text"),
                    "data_entrada": m.get("since"), "faixa_etaria": p.get("age"), "pais": None})
    fones = " / ".join(f"({f.get('area')}) {f.get('number')}" for f in j.get("phones") or [])
    emails = ", ".join(e.get("address", "") for e in j.get("emails") or [])
    main = j.get("mainActivity") or {}
    return {
        "razao_social": emp.get("name"),
        "nome_fantasia": j.get("alias"),
        "situacao": (j.get("status") or {}).get("text"),
        "data_situacao": para_data(j.get("statusDate")),
        "data_abertura": para_data(j.get("founded")),
        "natureza_juridica": (emp.get("nature") or {}).get("text"),
        "porte": (emp.get("size") or {}).get("text"),
        "capital_social": emp.get("equity"),
        "cnae_principal": str(main.get("id") or ""),
        "cnae_descricao": main.get("text"),
        "cnaes_secundarios": [{"codigo": a.get("id"), "descricao": a.get("text")} for a in j.get("sideActivities") or []],
        "logradouro": end.get("street"),
        "numero": end.get("number"),
        "complemento": end.get("details"),
        "bairro": end.get("district"),
        "municipio": end.get("city"),
        "uf": end.get("state"),
        "cep": end.get("zip"),
        "email": emails,
        "telefone": fones,
        "opcao_simples": "Sim" if (emp.get("simples") or {}).get("optant") else "Não",
        "opcao_mei": "Sim" if (emp.get("simei") or {}).get("optant") else "Não",
        "qsa": qsa,
        "fonte": "CNPJá – API aberta (dados da Receita Federal)",
    }


def _receitaws(cnpj: str) -> dict:
    r = requests.get(f"https://receitaws.com.br/v1/cnpj/{cnpj}", headers=UA, timeout=20)
    r.raise_for_status()
    j = r.json()
    if j.get("status") == "ERROR":
        raise ValueError(j.get("message"))
    principal = (j.get("atividade_principal") or [{}])[0]
    cap = str(j.get("capital_social") or "0")
    return {
        "razao_social": j.get("nome"),
        "nome_fantasia": j.get("fantasia"),
        "situacao": j.get("situacao"),
        "data_situacao": para_data(j.get("data_situacao")),
        "data_abertura": para_data(j.get("abertura")),
        "natureza_juridica": j.get("natureza_juridica"),
        "porte": j.get("porte"),
        "capital_social": float(cap.replace(",", "")) if cap.replace(".", "").replace(",", "").isdigit() else None,
        "cnae_principal": so_digitos(principal.get("code")),
        "cnae_descricao": principal.get("text"),
        "cnaes_secundarios": [{"codigo": so_digitos(a.get("code")), "descricao": a.get("text")}
                              for a in j.get("atividades_secundarias") or []],
        "logradouro": j.get("logradouro"),
        "numero": j.get("numero"),
        "complemento": j.get("complemento"),
        "bairro": j.get("bairro"),
        "municipio": j.get("municipio"),
        "uf": j.get("uf"),
        "cep": j.get("cep"),
        "email": j.get("email"),
        "telefone": j.get("telefone"),
        "opcao_simples": "Sim" if (j.get("simples") or {}).get("optante") else "Não",
        "opcao_mei": "Sim" if (j.get("simei") or {}).get("optante") else "Não",
        "qsa": [{"nome": s.get("nome"), "documento": None, "qualificacao": s.get("qual"),
                 "data_entrada": None, "faixa_etaria": None, "pais": None} for s in j.get("qsa") or []],
        "fonte": "ReceitaWS (dados da Receita Federal)",
    }


def consultar_cnpj(cnpj: str) -> tuple[dict | None, list[str]]:
    """Retorna (dados normalizados, lista de erros por provedor)."""
    c = so_digitos(cnpj)
    erros = []
    for nome, fn in (("BrasilAPI", _brasilapi), ("CNPJá", _cnpja), ("ReceitaWS", _receitaws)):
        try:
            dados = fn(c)
            if dados.get("razao_social"):
                return dados, erros
            erros.append(f"{nome}: resposta sem razão social")
        except Exception as e:  # noqa: BLE001
            erros.append(f"{nome}: {type(e).__name__} {str(e)[:120]}")
    return None, erros


def para_registro(cnpj: str, dados: dict) -> dict:
    """Converte o resultado da consulta em linha da tabela pessoas_juridicas."""
    reg = {k: v for k, v in dados.items() if k not in ("qsa", "cnaes_secundarios")}
    reg["cnpj"] = so_digitos(cnpj)
    reg["cnaes_secundarios"] = json.dumps(dados.get("cnaes_secundarios") or [], ensure_ascii=False)
    reg["qsa_json"] = json.dumps(dados.get("qsa") or [], ensure_ascii=False, default=str)
    return reg
