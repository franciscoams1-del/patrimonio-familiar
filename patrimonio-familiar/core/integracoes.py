"""
Integrações contratadas (Serasa e JusBrasil / outros provedores jurídicos).

Serasa e JusBrasil exigem contrato comercial e fornecem a documentação da API
ao contratante. Por isso o conector é configurável pelos *secrets*: basta
informar o endereço (com {doc} no lugar do CPF/CNPJ), o token e o cabeçalho.
O conector lê a resposta JSON e procura automaticamente os campos usuais
(número do processo, tribunal, polo, valor da causa; score, negativação...).

Exemplo em .streamlit/secrets.toml:

[processos_api]
fonte    = "JusBrasil"
url      = "https://<endereço-da-api-contratada>/processos?documento={doc}"
token    = "SEU_TOKEN"
cabecalho = "Authorization"
prefixo  = "Bearer "
metodo   = "GET"          # ou POST
corpo    = '{"documento": "{doc}"}'   # usado se metodo = POST

[credito_api]
fonte    = "Serasa Experian"
url      = "https://<endereço-da-api-contratada>/score?documento={doc}"
token    = "SEU_TOKEN"
cabecalho = "Authorization"
prefixo  = "Bearer "
"""
from __future__ import annotations

import json
from datetime import date, datetime

import requests
import streamlit as st

from core.utils import num, para_data, so_digitos


def config_api(nome: str) -> dict | None:
    try:
        cfg = st.secrets.get(nome)
    except Exception:
        cfg = None
    if not cfg or not cfg.get("url"):
        return None
    return dict(cfg)


def _chamar(cfg: dict, doc: str):
    url = cfg["url"].replace("{doc}", so_digitos(doc))
    headers = {"Accept": "application/json"}
    if cfg.get("token"):
        headers[cfg.get("cabecalho", "Authorization")] = f"{cfg.get('prefixo', 'Bearer ')}{cfg['token']}"
    for k, v in (cfg.get("cabecalhos_extras") or {}).items():
        headers[k] = v
    if str(cfg.get("metodo", "GET")).upper() == "POST":
        corpo = (cfg.get("corpo") or '{"documento": "{doc}"}').replace("{doc}", so_digitos(doc))
        r = requests.post(url, headers={**headers, "Content-Type": "application/json"},
                          data=corpo.encode(), timeout=60)
    else:
        r = requests.get(url, headers=headers, timeout=60)
    r.raise_for_status()
    return r.json()


def _primeira_lista_de_dicts(obj, chaves_sinal: tuple[str, ...]):
    """Busca recursiva pela primeira lista de objetos que contenha alguma das chaves-sinal."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        if any(any(s in k.lower() for s in chaves_sinal) for k in obj[0].keys()):
            return obj
    if isinstance(obj, dict):
        for v in obj.values():
            achou = _primeira_lista_de_dicts(v, chaves_sinal)
            if achou is not None:
                return achou
    if isinstance(obj, list):
        for v in obj:
            achou = _primeira_lista_de_dicts(v, chaves_sinal)
            if achou is not None:
                return achou
    return None


def _pega(d: dict, *candidatos, padrao=None):
    """Procura a primeira chave existente (sem diferenciar maiúsculas), inclusive aninhada com '.'."""
    baixo = {k.lower(): v for k, v in d.items()}
    for c in candidatos:
        if "." in c:
            atual = d
            ok = True
            for parte in c.split("."):
                if isinstance(atual, dict):
                    m = {k.lower(): v for k, v in atual.items()}
                    if parte.lower() in m:
                        atual = m[parte.lower()]
                        continue
                ok = False
                break
            if ok and atual not in (None, ""):
                return atual
        elif c.lower() in baixo and baixo[c.lower()] not in (None, ""):
            return baixo[c.lower()]
    return padrao


ATIVO = ("ativo", "active", "autor", "requerente", "exequente", "reclamante", "impetrante", "apelante", "embargante")
PASSIVO = ("passivo", "passive", "réu", "reu", "requerido", "executado", "reclamado", "impetrado", "apelado", "embargado")


def _polo(proc: dict, doc: str) -> str:
    direto = str(_pega(proc, "polo", "side", "lado", "posicao", "tipo_parte", padrao="")).lower()
    if any(p in direto for p in PASSIVO):
        return "PASSIVO"
    if any(p in direto for p in ATIVO):
        return "ATIVO"
    partes = _pega(proc, "partes", "parties", "envolvidos", "participants", padrao=[]) or []
    d = so_digitos(doc)
    for p in partes if isinstance(partes, list) else []:
        if not isinstance(p, dict):
            continue
        documento = so_digitos(_pega(p, "documento", "cpf_cnpj", "document", "main_document", "cpf", "cnpj", padrao=""))
        if documento and documento != d:
            continue
        lado = str(_pega(p, "polo", "side", "tipo", "person_type", "role", "papel", padrao="")).lower()
        if any(x in lado for x in PASSIVO):
            return "PASSIVO"
        if any(x in lado for x in ATIVO):
            return "ATIVO"
    return "OUTRO"


def consultar_processos(doc: str) -> list[dict]:
    cfg = config_api("processos_api")
    if not cfg:
        raise RuntimeError("API de processos não configurada (secrets [processos_api]).")
    js = _chamar(cfg, doc)
    lista = _primeira_lista_de_dicts(js, ("numero", "number", "cnj", "code", "lawsuit", "processo")) or []
    out = []
    for p in lista:
        numero = _pega(p, "numero_cnj", "numero", "number", "cnj", "code", "lawsuit_cnj", "numeroProcesso")
        if not numero:
            continue
        ult = _pega(p, "ultima_movimentacao", "last_step", "ultimoAndamento", "last_movement", "movimentacoes", "steps")
        if isinstance(ult, list) and ult:
            ult = ult[0]
        if isinstance(ult, dict):
            data_ult = para_data(_pega(ult, "data", "date", "step_date", "dataHora"))
            ult = _pega(ult, "conteudo", "content", "descricao", "description", "nome", "name", padrao=json.dumps(ult)[:300])
        else:
            data_ult = para_data(_pega(p, "data_ultima_movimentacao", "last_step_date", "updated_at"))
        out.append({
            "numero": str(numero),
            "tribunal": _pega(p, "tribunal", "court", "tribunal_sigla", "tribunal.sigla", "court.acronym", "origem"),
            "orgao_julgador": _pega(p, "orgao_julgador", "vara", "court_unit", "orgaoJulgador", "orgaoJulgador.nome"),
            "classe": _pega(p, "classe", "class", "classe.nome", "classification", "classe_processual"),
            "assunto": _pega(p, "assunto", "subject", "assuntos", "subjects", "assunto.nome"),
            "polo": _polo(p, doc),
            "parte_contraria": _pega(p, "parte_contraria", "outra_parte", "counterpart"),
            "valor_causa": num(_pega(p, "valor_causa", "valor", "amount", "valorCausa", "value"), None),
            "status": _pega(p, "status", "situacao", "situation", "status.nome"),
            "data_distribuicao": para_data(_pega(p, "data_distribuicao", "distribution_date", "dataAjuizamento", "data_inicio")),
            "ultima_movimentacao": str(ult)[:1000] if ult else None,
            "data_ultima_mov": data_ult,
            "fonte": cfg.get("fonte", "API de processos"),
            "atualizado_em": datetime.now(),
        })
    return out


def consultar_credito(doc: str) -> dict:
    cfg = config_api("credito_api")
    if not cfg:
        raise RuntimeError("API de crédito não configurada (secrets [credito_api]).")
    js = _chamar(cfg, doc)
    plano = js if isinstance(js, dict) else {"dados": js}
    score = _pega(plano, "score", "score.valor", "score.value", "pontuacao", "creditScore", "data.score")
    neg = _pega(plano, "negativado", "restricao", "hasNegative", "has_restrictions", "restricoes", "data.negativado")
    pend = _pega(plano, "pendencias", "negativeData", "debts", "pefin", "restricoes")
    qtd = len(pend) if isinstance(pend, list) else num(_pega(plano, "qtd_pendencias", "quantidade_pendencias"), None)
    valor = sum(num(_pega(x, "valor", "amount", "value")) for x in pend) if isinstance(pend, list) else \
        num(_pega(plano, "valor_pendencias", "valor_total_pendencias"), None)
    if isinstance(neg, list):
        neg = len(neg) > 0
    elif isinstance(neg, str):
        neg = neg.strip().lower() in ("s", "sim", "true", "1", "yes")
    return {
        "doc": so_digitos(doc), "data_consulta": date.today(),
        "fonte": cfg.get("fonte", "API de crédito"),
        "score": num(score, None), "negativado": bool(neg) if neg is not None else bool(qtd),
        "qtd_pendencias": int(qtd) if qtd not in (None, "") else None,
        "valor_pendencias": valor,
        "detalhes": json.dumps(js, ensure_ascii=False, default=str)[:20000],
    }
