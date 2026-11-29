Este documento descreve a resolução do desafio técnico do processo seletivo de estágio da Natter e traz as instruções para replicação.
# COMO REPLICAR O PROJETO

## 1. Pré-requisitos e Instalação
- **Python 3.11+** e **PostgreSQL** instalado e em execução.
- Crie e ative um ambiente virtual na pasta do projeto e instale as dependências:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Principais dependências (`requirements.txt`):
- `boto3`: envio dos arquivos CSV brutos para o Amazon S3.
- `duckdb`: leitura direta do S3 (`httpfs`), filtragem e tratamento analítico dos dados.
- `SQLAlchemy` e `psycopg[binary]`: modelagem relacional, carga via `UPSERT` e consultas parametrizadas no PostgreSQL.
- `python-dotenv`: leitura segura de variáveis de ambiente a partir do arquivo `.env`.
- `streamlit`, `plotly` e `pandas`: construção do painel interativo e dos gráficos.

## 2. Configuração da AWS e do PostgreSQL (`.env`)
1. No PostgreSQL, crie previamente um banco de dados vazio (as tabelas serão criadas automaticamente pelo script de carga):
```sql
CREATE DATABASE comex_agro;
```
2. Crie um arquivo `.env` na raiz do projeto (ele já está listado no `.gitignore` para não expor credenciais) seguindo o modelo abaixo:
```ini
# Credenciais e destino AWS S3
AWS_ACCESS_KEY_ID=sua_access_key
AWS_SECRET_ACCESS_KEY=sua_secret_key
AWS_SESSION_TOKEN=                  # opcional (apenas para credenciais temporárias)
AWS_DEFAULT_REGION=us-east-1
AWS_S3_BUCKET=nome-do-bucket
AWS_S3_PREFIX=seu-prefixo/comex

# Conexão PostgreSQL
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=comex_agro
POSTGRES_USER=postgres
POSTGRES_PASSWORD=sua_senha
```

## 3. Ordem de Execução dos Scripts
Execute os scripts na sequência abaixo a partir da raiz do projeto:

```bash
# 1. Baixa os CSV por município
python importar_dados.py

# 2. Envia os arquivos de ./dados para o bucket
python enviar_s3.py

# 3. Le os dados direto do S3 via DuckDB, aplica os tratamentos e gera ./dados/comex_agro.duckdb
python processar_dados.py

# 4. Cria o esquema no PostgreSQL e carrega os dados
python carregar_postgres.py

# 5. Inicia a aplicação interativa no navegador
streamlit run app.py
```
> **Observação:** mantenha a pasta `dados/` gerada no passo 1 até concluir o passo 4, pois `carregar_postgres.py` utiliza tanto o arquivo `dados/comex_agro.duckdb` quanto os CSVs mestres (`NCM_SH.csv`, `PAIS.csv` e `UF_MUN.csv`) para popular as dimensões completas.

---

# DESCRIÇÃO DAS ETAPAS E DECISÕES TÉCNICAS

## 1. Captura de Dados (`importar_dados.py`)
Primeiramente, estudei a fonte do Comex Stat (MDIC) para entender a diferença entre as bases (detalhada por município vs. por NCM) e o papel das tabelas auxiliares.

Implementei o script `importar_dados.py` para automatizar o download apenas da base detalhada por município (de 2010 até o ano mais recente) e dos cadastros mestres, funcionando em Windows, Linux e macOS. O script trata o certificado intermediário exigido pelo servidor do MDIC, grava em arquivo temporário `.part` para evitar arquivos corrompidos em oscilações de rede e pula arquivos já existentes em `dados/`.

## 2. Envio dos Arquivos Brutos para o S3 (`enviar_s3.py`)
Implementei o script `enviar_s3.py` para organizar e enviar os CSVs locais para o bucket S3 nas pastas `exportacoes/`, `importacoes/` e `dados_mestres/`, lendo as chaves da AWS via `.env` (ignorado pelo Git).

## 3. Tratamento com DuckDB (`processar_dados.py`)
Utilizei o DuckDB para ler os CSVs diretamente do S3 e consolidar apenas as operações de **soja (`1201`), milho (`1005`) e algodão (`5201`)** na tabela local `operacoes_agro`.

### Tratamentos aplicados:
1. Leitura inicial como `VARCHAR` para preservar zeros à esquerda nos códigos.
2. União dos arquivos de exportação (`EXP`) e importação (`IMP`) e filtro pelos códigos SH4 alvo.
3. Deduplicação da tabela de SH4 (`SELECT DISTINCT`) e limpeza de espaços (`TRIM`).
4. Conversão explícita de tipos (`ano`, `mes`, `kg_liquido` e `vl_fob_usd`) e criação das colunas derivadas `data_ref` (`DATE`), `produto` e `toneladas`.
5. Remoção de registros inválidos (`vl_fob_usd <= 0` ou `kg_liquido <= 0`) e validação final garantindo ausência de códigos fora do escopo ou chaves órfãs.

## 4. Modelagem Estrela e Carga no PostgreSQL (`carregar_postgres.py`)
Adotei o **esquema estrela** para separar os eventos transacionais (fatos) dos cadastros descritivos (dimensões), evitando redundância de texto e acelerando agregações analíticas.

### Decisões de modelagem:
1. **Dimensões (`dim_ncm`, `dim_municipios` e `dim_paises`)**: armazenam os cadastros únicos. Na `dim_ncm`, a chave primária é `co_sh4` (4 dígitos), que é a granularidade máxima de produto na base municipal do MDIC. Códigos identificadores (`co_sh4`, `co_mun`, `co_pais`) usam `VARCHAR` para preservar zeros à esquerda.
2. **Fatos separadas por fluxo (`fato_exportacoes` e `fato_importacoes`)**: mantêm exportações e importações isoladas semanticamente e com tabelas/índices menores nas consultas por fluxo, podendo ser combinadas via `UNION ALL` quando necessário.
   - `ano` e `mes` como `SMALLINT`, e `data_ref` como `DATE`.
   - `kg_liquido` e `vl_fob_usd` como `BIGINT` (64 bits) para evitar estouro numérico em somas bilionárias e erros de ponto flutuante.
   - Chave primária composta `(ano, mes, co_sh4, co_mun, co_pais)` identificando cada agregação mensal de forma única.
   - Índices secundários em `data_ref`, `co_sh4`, `co_mun` e `co_pais` voltados à performance dos filtros do painel.
3. **Consistência e reexecução idempotente (`UPSERT`)**:
   - Chaves estrangeiras obrigatórias (`NOT NULL` + `FOREIGN KEY`) e restrições `CHECK` (`ano >= 2010`, `mes` entre 1 e 12, `kg_liquido > 0`, `vl_fob_usd > 0`).
   - Carga em lotes dentro de uma única transação usando `INSERT ... ON CONFLICT DO UPDATE`, permitindo reexecutar o script sem duplicar linhas e atualizando eventuais retificações do MDIC. Ao final, uma consulta confere se contagens e somas no PostgreSQL batem exatamente com o DuckDB.

## 5. Aplicação Interativa em Streamlit (`consultas.py` e `app.py`)
O painel consulta diretamente o PostgreSQL com SQL parametrizado e cache (`@st.cache_resource` e `@st.cache_data`), trazendo filtros globais (período, meses, modo YTD para comparar anos parciais no mesmo intervalo, produto, fluxo, UF e país), KPIs executivos e cinco abas:
1. **Visão Geral & Evolução**: série anual por produto, decomposição volume (t) × preço médio ponderado (`US$/t`) e mix da pauta.
2. **Exportação × Importação**: comparativo direto (com opção de escala logarítmica), zoom nas importações e saldo comercial (`EXP − IMP`).
3. **Países & Geografia**: mapa-múndi coroplético (ISO-3), Top N países, curva de Pareto (80%) e índice de concentração **HHI**.
4. **Estados & Municípios**: Top N municípios e UFs, treemap `UF → Município`, evolução das principais UFs e matriz `UF × País`.
5. **Sazonalidade, Crescimento & Explorador**: mapa de calor `Ano × Mês`, curva sazonal por cultura, taxa de crescimento (**CAGR**) e explorador detalhado com filtro de outliers de preço e exportação CSV.
