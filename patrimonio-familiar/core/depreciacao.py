"""
Depreciação de imóveis.

Base normativa:
- CPC 27 / IAS 16 (Ativo Imobilizado): método linear, vida útil estimada,
  valor residual; terreno NÃO é depreciado (separar a parcela do terreno).
- CPC 28 / IAS 40 (Propriedade para Investimento): pode ser mensurada pelo
  custo (depreciação como no CPC 27) ou pelo valor justo (sem depreciação;
  variações do valor justo vão ao resultado).
- CPC 01 / IAS 36: se o valor recuperável (ex.: laudo) for menor que o valor
  contábil, há indicativo de perda por redução ao valor recuperável (impairment).
- Observação: o IFRS 18 trata da apresentação das demonstrações (substitui o
  IAS 1) e não altera a regra de depreciação.
"""
from __future__ import annotations

from datetime import date

from core.utils import meses_entre, num, para_data

CLASSIFICACOES = [
    "Imobilizado – custo (CPC 27)",
    "Propriedade para investimento – custo (CPC 28)",
    "Propriedade para investimento – valor justo (CPC 28)",
    "Uso próprio da pessoa física (gerencial)",
]


def depreciacao_imovel(valor_aquisicao, parcela_terreno, vida_util_anos, valor_residual_pct,
                       data_aquisicao, data_ref: date | None = None, classificacao: str | None = None,
                       valor_laudo=None) -> dict:
    data_ref = data_ref or date.today()
    aq = num(valor_aquisicao)
    terreno = min(num(parcela_terreno), aq)
    vida = num(vida_util_anos, 25.0)
    residual_pct = num(valor_residual_pct) / 100
    laudo = num(valor_laudo) if valor_laudo not in (None, "") else None
    inicio = para_data(data_aquisicao)

    valor_justo = bool(classificacao and "valor justo" in classificacao.lower())
    edificacao = max(aq - terreno, 0.0)
    residual = edificacao * residual_pct
    depreciavel = max(edificacao - residual, 0.0)
    meses_vida = vida * 12 if vida > 0 else 0

    if valor_justo or meses_vida == 0 or inicio is None:
        mensal = 0.0
        meses = meses_entre(inicio, data_ref) if inicio else 0
        meses_dep = 0
    else:
        mensal = depreciavel / meses_vida
        meses = meses_entre(inicio, data_ref)
        meses_dep = min(meses, int(meses_vida))

    acumulada = mensal * meses_dep
    contabil = aq - acumulada
    if valor_justo and laudo:
        contabil = laudo
    impairment = None
    if laudo is not None and not valor_justo and laudo < contabil:
        impairment = contabil - laudo
    return {
        "base_edificacao": edificacao,
        "valor_residual": residual,
        "valor_depreciavel": depreciavel,
        "depreciacao_mensal": mensal,
        "depreciacao_anual": mensal * 12,
        "taxa_anual": (1 / vida) if vida > 0 and not valor_justo else 0.0,
        "meses_decorridos": meses,
        "meses_depreciados": meses_dep,
        "meses_restantes": max(int(meses_vida) - meses_dep, 0) if not valor_justo else None,
        "depreciacao_acumulada": acumulada,
        "valor_contabil": contabil,
        "valor_mercado": laudo,
        "mais_valia": (laudo - contabil) if laudo is not None else None,
        "indicativo_impairment": impairment,
        "valor_justo": valor_justo,
    }
