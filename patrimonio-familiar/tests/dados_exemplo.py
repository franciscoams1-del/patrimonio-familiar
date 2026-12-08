"""
Carrega um grupo familiar FICTÍCIO para testes locais (não usar em produção).
Uso:  DATABASE_URL=sqlite:////tmp/teste.db python tests/dados_exemplo.py
"""
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import db, financeiro, mercado  # noqa: E402
from core.auth import hash_senha  # noqa: E402
from core.utils import fim_mes_anterior  # noqa: E402


def gerar_cpf(base9: str) -> str:
    d = [int(x) for x in base9]
    for i in (9, 10):
        s = sum(d[j] * ((i + 1) - j) for j in range(i))
        d.append((s * 10) % 11 % 10)
    return "".join(map(str, d))


def gerar_cnpj(base12: str) -> str:
    d = [int(x) for x in base12]
    for pesos in ([5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]):
        s = sum(a * b for a, b in zip(d, pesos))
        r = s % 11
        d.append(0 if r < 2 else 11 - r)
    return "".join(map(str, d))


def carregar():
    db.init_db()
    if db.um("grupos", {"nome": "Família Exemplo (fictícia)"}):
        print("Dados de exemplo já existem.")
        return
    gid = db.inserir("grupos", {"nome": "Família Exemplo (fictícia)", "descricao": "Dados de teste", "criado_em": datetime.now()})
    pai, mae, f1, f2, nora, neto = (gerar_cpf(x) for x in ("100000001", "100000002", "100000003", "100000004",
                                                         "100000005", "100000006"))
    pessoas = [
        (pai, "Antônio Exemplo", date(1955, 3, 10), "Engenheiro", "Casado(a)", "Comunhão universal de bens", mae),
        (mae, "Beatriz Exemplo", date(1958, 7, 22), "Médica", "Casado(a)", "Comunhão universal de bens", pai),
        (f1, "Carlos Exemplo", date(1982, 1, 5), "Administrador", "Casado(a)", "Separação convencional de bens", nora),
        (f2, "Daniela Exemplo", date(1986, 11, 30), "Advogada", "Solteiro(a)", None, None),
        (nora, "Elisa Exemplo", date(1984, 5, 14), "Arquiteta", "Casado(a)", "Separação convencional de bens", f1),
        (neto, "Felipe Exemplo", date(2012, 9, 1), "Estudante", "Solteiro(a)", None, None),
    ]
    for cpf, nome, nasc, prof, ec, reg, conj in pessoas:
        db.inserir("pessoas_fisicas", {"cpf": cpf, "grupo_id": gid, "nome": nome, "data_nascimento": nasc,
                                       "profissao": prof, "estado_civil": ec, "regime_bens": reg, "cpf_conjuge": conj,
                                       "nacionalidade": "Brasileira", "atualizado_em": datetime.now()})
    for o, d in [(pai, f1), (mae, f1), (pai, f2), (mae, f2), (f1, neto), (nora, neto)]:
        db.inserir("vinculos", {"cpf_origem": o, "cpf_destino": d, "tipo": "PAI_MAE"})

    holding, industria = "11222333000181", gerar_cnpj("987654320001")
    db.inserir("pessoas_juridicas", {"cnpj": holding, "grupo_id": gid, "razao_social": "Exemplo Participações Ltda",
                                     "situacao": "ATIVA", "natureza_juridica": "Sociedade Empresária Limitada",
                                     "cnae_descricao": "Holdings de instituições não-financeiras", "municipio": "São Paulo",
                                     "uf": "SP", "capital_social": 5_000_000, "regime_tributario": "Lucro Presumido"})
    db.inserir("pessoas_juridicas", {"cnpj": industria, "grupo_id": gid, "razao_social": "Indústria Exemplo S.A.",
                                     "situacao": "ATIVA", "natureza_juridica": "Sociedade Anônima Fechada",
                                     "cnae_descricao": "Fabricação de embalagens plásticas", "municipio": "Campinas",
                                     "uf": "SP", "capital_social": 20_000_000, "regime_tributario": "Lucro Real"})
    for t, tt, cn, nome, pct in [(pai, "PF", holding, "Exemplo Participações Ltda", 50),
                                 (mae, "PF", holding, "Exemplo Participações Ltda", 50),
                                 (holding, "PJ", industria, "Indústria Exemplo S.A.", 80),
                                 (f1, "PF", industria, "Indústria Exemplo S.A.", 10)]:
        db.inserir("participacoes", {"titular_doc": t, "titular_tipo": tt, "cnpj_investida": cn, "nome_investida": nome,
                                     "percentual": pct})

    ano = date.today().year
    base = {"receita_bruta": 60e6, "deducoes": 9e6, "custos": 33e6, "despesas_vendas": 3e6,
            "despesas_administrativas": 5e6, "outras_receitas_despesas": 0.2e6, "depreciacao_amortizacao": 2e6,
            "receitas_financeiras": 0.6e6, "despesas_financeiras": 2.4e6, "ir_csll": 2.5e6,
            "caixa": 3e6, "aplicacoes_financeiras": 2e6, "contas_receber": 9e6, "estoques": 7e6,
            "outros_ativos_circulantes": 1e6, "realizavel_lp": 1e6, "investimentos": 0, "imobilizado": 25e6,
            "intangivel": 2e6, "fornecedores": 5e6, "emprestimos_cp": 6e6, "obrigacoes_fiscais_trabalhistas": 2e6,
            "outros_passivos_circulantes": 1e6, "emprestimos_lp": 12e6, "outros_passivos_nao_circulantes": 1e6}
    for i, a in enumerate([ano - 3, ano - 2, ano - 1]):
        f = 1 + 0.1 * i
        v = {k: x * f for k, x in base.items()}
        ativo = sum(v[k] for k in ("caixa", "aplicacoes_financeiras", "contas_receber", "estoques",
                                   "outros_ativos_circulantes", "realizavel_lp", "investimentos", "imobilizado", "intangivel"))
        passivo = sum(v[k] for k in ("fornecedores", "emprestimos_cp", "obrigacoes_fiscais_trabalhistas",
                                     "outros_passivos_circulantes", "emprestimos_lp", "outros_passivos_nao_circulantes"))
        v["patrimonio_liquido"] = ativo - passivo
        financeiro.salvar_periodo(industria, "REALIZADO", a, v, 12)
    m = 10
    v = {k: x * 1.25 * (m / 12 if k in ("receita_bruta", "deducoes", "custos", "despesas_vendas",
                                        "despesas_administrativas", "outras_receitas_despesas",
                                        "depreciacao_amortizacao", "receitas_financeiras", "despesas_financeiras",
                                        "ir_csll") else 1) for k, x in base.items()}
    ativo = sum(v[k] for k in ("caixa", "aplicacoes_financeiras", "contas_receber", "estoques",
                               "outros_ativos_circulantes", "realizavel_lp", "investimentos", "imobilizado", "intangivel"))
    passivo = sum(v[k] for k in ("fornecedores", "emprestimos_cp", "obrigacoes_fiscais_trabalhistas",
                                 "outros_passivos_circulantes", "emprestimos_lp", "outros_passivos_nao_circulantes"))
    v["patrimonio_liquido"] = ativo - passivo
    financeiro.salvar_periodo(industria, "BALANCETE", ano, v, m)
    rl = 51e6 * 1.25
    for k, a in enumerate([ano + 1, ano + 2, ano + 3], 1):
        r = rl * 1.07 ** k
        financeiro.salvar_periodo(industria, "PROJECAO", a, {
            "receita_liquida": r, "custos": r * 0.55, "despesas_operacionais": r * 0.15,
            "depreciacao_amortizacao": r * 0.04, "capex": r * 0.05, "variacao_capital_giro": r * 0.01}, 12)

    ref = fim_mes_anterior(date.today())
    ref_ant = fim_mes_anterior(ref)
    for d_ref, fator in ((ref_ant, 0.98), (ref, 1.0)):
        for tit, itens in {pai: [("Renda fixa", "CDB", "CDB Banco A 110% CDI", 2_500_000, "% CDI", date(ano + 2, 6, 1), 0),
                                 ("Renda fixa", "Tesouro IPCA+", "Tesouro IPCA+ 2035", 1_800_000, "IPCA", date(2035, 5, 15), 1),
                                 ("Renda variável", "Ações", "Carteira de ações", 3_200_000, None, None, 2),
                                 ("Fundos", "Multimercado", "Fundo Multimercado X", 1_000_000, None, None, 30)],
                           mae: [("Renda fixa", "LCI", "LCI Banco B", 900_000, "% CDI", date(ano + 1, 3, 1), 90),
                                 ("Previdência", "VGBL", "VGBL Seguradora C", 1_500_000, None, None, 5)],
                           holding: [("Caixa / conta corrente", "Conta", "Saldo em conta", 300_000, None, None, 0)]}.items():
            tipo = "PJ" if len(tit) == 14 else "PF"
            for classe, sub, nome, val, idx, venc, liq in itens:
                db.inserir("posicoes", {"titular_doc": tit, "titular_tipo": tipo, "data_ref": d_ref, "classe": classe,
                                        "subclasse": sub, "ativo": nome, "instituicao": "Corretora Exemplo",
                                        "valor_bruto": val * fator, "valor_liquido": val * fator * 0.99, "indexador": idx,
                                        "vencimento": venc, "liquidez_dias": liq})

    for tit, tt, mat, tipo, aq, ter, laudo, d_aq in [
        (pai, "PF", "45.123", "Residencial", 2_000_000, 800_000, 4_500_000, date(2008, 5, 1)),
        (holding, "PJ", "88.456", "Galpão / industrial", 6_000_000, 2_000_000, 9_000_000, date(2015, 1, 10)),
    ]:
        db.inserir("imoveis", {"titular_doc": tit, "titular_tipo": tt, "matricula": mat, "tipo": tipo,
                               "cartorio": "1º RI de São Paulo", "endereco": "Rua Exemplo, 100", "municipio": "São Paulo",
                               "uf": "SP", "area_construida": 450, "valor_aquisicao": aq, "parcela_terreno": ter,
                               "vida_util_anos": 25, "valor_residual_pct": 0, "valor_laudo": laudo,
                               "data_laudo": date(ano - 1, 8, 1), "data_aquisicao": d_aq, "iptu_anual": 18_000,
                               "condominio_anual": 0, "outras_despesas_anual": 6_000, "percentual_propriedade": 100,
                               "classificacao_contabil": "Imobilizado – custo (CPC 27)",
                               "receita_aluguel_mensal": 45_000 if tt == "PJ" else 0})
        for orgao, st_ in [("Prefeitura", "Conforme"), ("Estado", "Não se aplica"), ("IBAMA", "Não se aplica"),
                           ("Vigilância Sanitária", "Não se aplica"), ("Defesa Civil", "Conforme"),
                           ("Corpo de Bombeiros", "Pendente" if tt == "PJ" else "Conforme")]:
            db.inserir("conformidades", {"titular_doc": tit, "matricula": mat, "orgao": orgao, "status": st_,
                                         "validade": date(ano + 1, 1, 31)})

    for dev, tt, cred, mod, saldo, idx, taxa, venc, status in [
        (industria, "PJ", "Banco A", "Capital de giro", 6_000_000, "CDI", 2.5, date(ano + 2, 12, 15), "Adimplente"),
        (industria, "PJ", "BNDES", "BNDES / repasse", 12_000_000, "IPCA", 4.0, date(ano + 6, 6, 15), "Adimplente"),
        (pai, "PF", "Banco B", "Financiamento imobiliário", 450_000, "TR", 9.5, date(ano + 10, 1, 10), "Adimplente"),
    ]:
        db.inserir("dividas", {"devedor_doc": dev, "devedor_tipo": tt, "credor": cred, "modalidade": mod,
                               "saldo_devedor": saldo, "valor_original": saldo * 1.3, "indexador": idx, "taxa_aa": taxa,
                               "vencimento_final": venc, "status": status, "data_ref": ref, "sistema_amortizacao": "SAC"})
    db.inserir("obrigacoes", {"doc": holding, "tipo_doc": "PJ", "tipo": "Parcelamento fiscal", "descricao": "PERT",
                              "valor": 120_000, "status": "Parcelado", "vencimento": date(ano + 1, 12, 31)})
    for doc, tt, num, polo, val, prob in [
        (industria, "PJ", "1000001-11.2024.5.02.0001", "PASSIVO", 350_000, "Provável"),
        (industria, "PJ", "1000002-22.2023.8.26.0100", "PASSIVO", 1_200_000, "Possível"),
        (pai, "PF", "1000003-33.2022.8.26.0100", "ATIVO", 200_000, "Não avaliado"),
    ]:
        db.inserir("processos", {"doc": doc, "tipo_doc": tt, "numero": num, "tribunal": "TJSP" if "8.26" in num else "TRT2",
                                 "polo": polo, "valor_causa": val, "prob_perda": prob, "status": "Em andamento",
                                 "fonte": "Manual", "atualizado_em": datetime.now()})
    for doc, tt, score, neg in [(pai, "PF", 920, False), (mae, "PF", 880, False), (industria, "PJ", 610, True)]:
        db.inserir("scores", {"doc": doc, "tipo_doc": tt, "data_consulta": date.today(), "fonte": "Serasa Experian",
                              "score": score, "negativado": neg, "qtd_pendencias": 1 if neg else 0,
                              "valor_pendencias": 18_500 if neg else 0})

    hoje = date.today().isoformat()
    for k, v in {"treasury_5y": 0.041, "embi_brasil": 0.019, "inflacao_eua": 0.024, "inflacao_brasil": 0.041,
                 "cdi": 0.13, "crp_damodaran": 0.031}.items():
        mercado.salvar(k, v, hoje, "valor de teste")

    for u, papel in (("gestor1", "gestor"), ("cliente1", "cliente")):
        db.inserir("usuarios", {"username": u, "nome": u.title(), "papel": papel,
                                "senha_hash": hash_senha("SenhaTeste123"), "ativo": True, "trocar_senha": False,
                                "tentativas": 0, "criado_em": datetime.now()})
        db.inserir("usuario_grupo", {"username": u, "grupo_id": gid})
    print(f"Grupo {gid} criado com dados fictícios.")


if __name__ == "__main__":
    carregar()
