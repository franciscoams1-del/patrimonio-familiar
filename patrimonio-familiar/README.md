# Acompanhamento Patrimonial de Grupos Familiares

Sistema em **Streamlit + SQLite** para acompanhar, mês a mês, ativos, passivos e riscos de grupos familiares:
pessoas físicas (CPF), empresas (CNPJ), aplicações financeiras, participações societárias, imóveis, endividamento,
crédito (score e negativação) e processos judiciais, com relatório mensal para a família.

> **Chaves do banco:** toda informação está ligada a um **CPF** ou a um **CNPJ** (somente dígitos).
> Imóveis usam a chave **CPF/CNPJ + matrícula**.

---

## 1. O que o sistema faz

| Tela | Conteúdo |
|---|---|
| **Painel da família** | Árvore familiar (pais → filhos, cônjuges e regime de bens), membros com idade, profissão, nacionalidade; empresas e sócios; patrimônio consolidado e alertas |
| **Pessoas físicas (CPF)** | Cadastro completo, cônjuge com CPF, regime matrimonial, pais e filhos **selecionados entre CPFs já cadastrados** (ninguém é cadastrado duas vezes). Irmãos, avós e netos são deduzidos |
| **Empresas (CNPJ)** | Busca dos dados cadastrais na Receita Federal (dados abertos via BrasilAPI / CNPJá / ReceitaWS), quadro de sócios, link do comprovante oficial e registro das participações da família |
| **Ativos e participações** | Por CPF e CNPJ: posições de fechamento mensal, importação do relatório da corretora (PDF/Excel/CSV) e participações societárias com calculadora de valor a mercado (PL, PL ajustado da holding, EV/EBITDA, DCF, manual) |
| **Aplicações financeiras** | Renda fixa, renda variável, fundos, previdência, cripto e caixa: por classe, instituição, indexador, vencimentos, liquidez e evolução mensal |
| **Imóveis** | Matrícula, endereço, metragem, características, laudo, IPTU, condomínio, outras despesas, conformidade (Prefeitura, Estado, IBAMA, Vigilância Sanitária, Defesa Civil, Bombeiros), anexos em PDF/Excel e **depreciação CPC 27 / CPC 28** |
| **Balanço, DRE e valuation** | Balanço e DRE dos 3 últimos anos, balancete atual, projeção de 3 anos e **DCF pelo método Damodaran** |
| **Endividamento** | Contratos por CPF e CNPJ em linhas e colunas (credor, modalidade, indexador, taxa, prazos, garantias, covenants...), visão consolidada e outras obrigações |
| **Crédito e processos** | Score e negativação (Serasa) e processos no polo ativo e passivo (JusBrasil ou outro provedor via API), com avaliação de probabilidade de perda |
| **Relatório mensal** | Patrimônio, riscos e passivos do mês, fechamento mensal (histórico mês a mês) e exportação em HTML (para PDF) e Excel |
| **Administração** | Usuários e perfis, grupos familiares, backup/restauração, auditoria e premissas de mercado |

### Perfis de acesso

| Perfil | Pode |
|---|---|
| **Cliente** (família) | Consultar os grupos atribuídos a ele. Não edita nada |
| **Gestor da conta** (analista) | Cadastrar e editar os grupos atribuídos a ele |
| **Administrador** | Tudo, inclusive usuários, grupos, backup e configurações |

Ninguém altera o código pela tela. O código fica no GitHub e **só o administrador deve ter acesso ao repositório**.
Senhas são guardadas com hash (PBKDF2), a sessão expira em 60 minutos sem uso e 5 erros de senha bloqueiam o login
por 15 minutos. Todas as gravações ficam registradas na auditoria.

---

## 2. Publicar (GitHub + Streamlit Community Cloud) – passo a passo no Mac

### 2.1 Subir o código para o GitHub
1. Entre em **github.com** → **New repository** → nome `patrimonio-familiar` → marque **Private** → **Create repository**.
2. Na página do repositório vazio, clique em **uploading an existing file**.
3. Descompacte o arquivo `.zip` recebido. No Finder, aperte **⌘ + Shift + .** (ponto) para mostrar a pasta oculta
   `.streamlit` e os arquivos `.gitignore`.
4. Arraste **todo o conteúdo** da pasta (inclusive `.streamlit` e `.gitignore`) para a página do GitHub →
   **Commit changes**.
5. Confira se **não** existe o arquivo `.streamlit/secrets.toml` no GitHub (apenas o `secrets.toml.example`).

### 2.2 Publicar no Streamlit
1. Entre em **share.streamlit.io** com a conta do GitHub → **Create app** → escolha implantar a partir de um repositório do GitHub.
2. Repositório: `seu-usuario/patrimonio-familiar` · Branch: `main` · Main file path: `app.py`.
3. **Advanced settings** → Python **3.12** → em **Secrets**, cole (trocando a senha):
   ```toml
   ADMIN_USER = "admin"
   ADMIN_PASSWORD = "uma-senha-forte-com-letras-e-numeros"
   ```
4. **Deploy**. Em 2–3 minutos o app abre na tela de login.

### 2.3 Primeiro acesso
1. Entre com o `ADMIN_USER` e `ADMIN_PASSWORD` definidos nos Secrets.
2. **Administração → Grupos familiares**: crie o grupo (ex.: “Família Silva”).
3. **Administração → Usuários**: crie o gestor da conta e os clientes, escolhendo os grupos de cada um.
   O sistema mostra uma **senha temporária**, que a pessoa troca no primeiro acesso.
4. Comece por **Pessoas físicas** → **Empresas** → **Ativos** → **Imóveis** → **Endividamento** →
   **Crédito e processos** e, no fim do mês, **Relatório mensal → Fechar mês**.

### 2.4 Acesso restrito
- O login do próprio sistema já protege os dados (sem usuário e senha não se vê nada).
- Camada extra opcional: em **Manage app → Settings → Sharing**, escolha “Only specific people can view this app” e
  convide os e-mails autorizados. Atenção: o plano gratuito do Streamlit permite **apenas um app privado** por conta.

---

## 3. ⚠️ Onde os dados ficam guardados (importante)

O banco padrão é **SQLite** (arquivo `data/patrimonio.db`). No **Streamlit Community Cloud, arquivos criados pelo
app são apagados sempre que o app reinicia** (atualização de código, reinício manual ou hibernação por inatividade).

Escolha uma das opções:

**A. Banco persistente (recomendado para uso real)** – crie um banco PostgreSQL gratuito (ex.: Supabase ou Neon),
copie a *connection string* e acrescente nos Secrets:
```toml
DATABASE_URL = "postgresql://usuario:senha@host:5432/postgres"
```
O sistema cria as tabelas sozinho. Nenhuma linha de código precisa mudar.

**B. Manter SQLite** – use em um servidor próprio ou no seu Mac (item 6), ou faça **backup** frequente em
**Administração → Backup e restauração** (baixar `.db`) e restaure quando o app reiniciar.

O Streamlit Community Cloud é um serviço gratuito sem garantias de nível empresarial. Para dados de clientes, avalie
também hospedar o app em um servidor da empresa.

---

## 4. Integrações

| Dado | Fonte | Precisa de contrato/chave? |
|---|---|---|
| CNPJ (cadastro, QSA, CNAE, endereço) | BrasilAPI → CNPJá (aberta) → ReceitaWS, com link do comprovante oficial da Receita | Não |
| Treasury 5 anos e inflação implícita EUA | FRED (St. Louis Fed); alternativa: U.S. Treasury | Não |
| EMBI+ Risco-Brasil | Ipeadata (série JPM366_EMBI366) | Não |
| IPCA esperado | Banco Central – Focus (API Olinda) | Não |
| CDI | Banco Central – SGS 4389 | Não |
| Betas setoriais e risco-país | Planilhas do Prof. Damodaran (`betaemerg.xls`, `betas.xls`, `betaGlobal.xls`, `ctryprem.xlsx`) | Não |
| Score / negativação | **Serasa Experian** | **Sim** – configurar `[credito_api]` nos Secrets |
| Processos judiciais | **JusBrasil** (ou Escavador, Judit etc.) | **Sim** – configurar `[processos_api]` nos Secrets |

Sem a API contratada, as telas de crédito e processos funcionam com registro manual, anexo do relatório em PDF e
importação de planilha. O modelo de configuração está em `.streamlit/secrets.toml.example`. Se o formato da resposta
do provedor for muito diferente do usual, o ajuste fica em `core/integracoes.py`.

Se alguma fonte pública estiver fora do ar, o sistema usa o último valor salvo e permite digitar o valor.

---

## 5. Metodologia

### 5.1 DCF – método Damodaran
- **Ano-base:** ano corrente **anualizado pelo balancete** mais recente (fluxos × 12/meses). O DCF parte da data do
  balancete, inclui o restante do ano corrente e os 3 anos projetados; opção de convenção de meio de período.
- **FCFF** = EBIT × (1 − t) + D&A − capex − Δ capital de giro.
- **Ke (US$)** = Rf + βL × ERP + CRP (+ prêmio opcional de porte/iliquidez)
  - **Rf** = Treasury de 5 anos (opção de descontar o spread de default dos EUA, como o Damodaran passou a fazer).
  - **βL** = βU × [1 + (1 − t) × D/E] (Hamada), com βU da tabela setorial do Damodaran
    (emergentes, EUA ou global; opção “ajustado para caixa”).
  - **CRP** = spread do risco-país (EMBI+, CDS 5 anos ou título soberano) × λ (volatilidade relativa ações/títulos),
    ou o prêmio de risco-país publicado pelo Damodaran. Opção de aplicar o CRP somado ou proporcional ao beta.
  - Conversão para R$: (1 + Ke US$) × (1 + inflação Brasil) / (1 + inflação EUA) − 1.
- **Kd** = despesa financeira ÷ endividamento total **ponderado no tempo**:
  Σ despesas financeiras ÷ Σ (dívida média do período × meses/12), usando os 3 anos e o balancete.
  Para comparação, o sistema mostra também a taxa média dos contratos cadastrados em Endividamento.
- **WACC** = E/(D+E) × Ke + D/(D+E) × Kd × (1 − t).
- **Perpetuidade:** Damodaran (reinvestimento = g/ROIC; padrão ROIC = WACC) ou Gordon.
- **Equity** = EV − dívida bruta + caixa ± ajustes; tabela de sensibilidade WACC × g. O resultado pode ser aplicado
  diretamente às participações da família.

### 5.2 Depreciação de imóveis
- **CPC 27 (IAS 16)** – método linear: (custo − terreno − valor residual) ÷ vida útil. Terreno não deprecia.
  Vida útil padrão de 25 anos (taxa fiscal de 4% a.a. para edificações), ajustável.
- **CPC 28 (IAS 40)** – propriedade para investimento pelo custo (como acima) ou pelo **valor justo** (sem
  depreciação; valor = laudo).
- **CPC 01 (IAS 36)** – alerta quando o laudo fica abaixo do valor contábil.
- Observação: o **IFRS 18** trata da apresentação das demonstrações financeiras (substitui o IAS 1) e não muda a
  regra de depreciação, que continua no CPC 27/28.

### 5.3 Consolidação do patrimônio
O **patrimônio líquido da família** soma as pessoas físicas: aplicações + imóveis (laudo ou valor contábil × % de
propriedade) + participações (valor de mercado) − dívidas − obrigações − contingências prováveis. Ativos e dívidas
das empresas aparecem na visão de risco do grupo, mas não são somados de novo (já estão no valor das participações).

---

## 6. Rodar no seu Mac (opcional)
```bash
cd patrimonio-familiar
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # edite a senha do admin
streamlit run app.py
```

Testes automáticos: `pip install pytest && python -m pytest tests -q`
(`tests/dados_exemplo.py` cria uma família **fictícia** só para teste; não use no banco de produção).

---

## 7. Estrutura
```
app.py                  login, perfis e navegação
core/db.py              tabelas (chaves CPF/CNPJ) e acesso ao banco
core/auth.py            senhas, sessão e permissões
core/valuation.py       DRE, balanço, Kd, WACC e DCF
core/depreciacao.py     CPC 27 / CPC 28
core/mercado.py         Treasury, EMBI+, IPCA, CDI, Damodaran
core/receita.py         consulta de CNPJ
core/integracoes.py     Serasa / JusBrasil (configuráveis)
core/importadores.py    relatório de corretora
core/relatorio.py       consolidação e relatório mensal
views/                  uma tela por arquivo
tests/                  testes e dados fictícios
```

## 8. LGPD
O sistema guarda dados pessoais (CPF, filiação, estado civil, patrimônio). Mantenha o repositório privado, use
senhas fortes, conceda acesso apenas a quem precisa, faça backups e registre a base legal e o consentimento da
família para o tratamento dos dados.
