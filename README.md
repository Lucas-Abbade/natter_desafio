!!! Este é um documento descritivo dos passos para a resolução do desafio proposto pelo processo seletivo de estágio da Natter.

# 1. IMPLEMENTAÇÃO E CAPTURA DE DADOS
## 1.1 ENTENDENDO O CONTEXO
Primeiramente, abri o link fonte, pesquisei e li sobre o que se tratavam os dados para entender o problema do desafio.
Busquei entender a diferença entre as bases de dados (detalhada por município e por NCM) e entender sobre os dados mestres e para que eles seriam úteis.

## 1.2 IMPLEMENTAÇÃO PARA DOWNLOAD
Foi feita a implementação do script em python para automatizar o download dos arquivos CSV. O script faz o download apenas dos dados detalhados por município, filtrando no intervalo dos anos de 2010 até os dados mais recentes.
Inicialmente o arquivo foi feito pensando em fazer o download dos arquivos em um diretório do Windows (sistema operacional da minha maquina pessoal). Porém, foram feitas alterações para o script possibilitar o download automático em outros sitemas (Linux e macOS).
O código possui retry para tentar executar o download novamente em caso de oscilação de rede ou arquivos com download incompleto e verificação de arquivos duplicados (caso o arquivo a ser baixado ja exista no diretório \dados, o download é pulado).

# 2. ENVIO DOS ARQUIVOS BRUTOS PARA O BUCKET

Foi feita a implementação de um segundo arquivo para enviar os dados baixados localmente para o bucket fornecido no desafio. Durante a criação desse script, foi adicionada as boas práticas de usar um ambiente virtual para não expor as chaves da AWS fornecidas (credenciais salvas em um arquivo .env, presente no .gitignore). 
O script foi executado com sucesso, enviando os dados para o bucket S3.

# 3. TRATAMENTO E BANCO RELACIONAL

## 3.1 SCRIPT DE LEITURA E DUCKDB

Antes de iniciar a implementação do terceiro script, eu nunca havia utilizado o DuckDB, então realizei pesquisas sobre sua funcionalidade, vantagens e desvantagens e aplicabilidade. 
Após entender o uso, foi feito o código para ler os dados do S3, filtrar e tratar as operações de soja, milho e algodão.

### Tratamentos aplicados:
1- Leitura das colunas como varchar para não perder zeros a esquerda.
2- Junção dos arquivos EXP e IMP em apenas uma estrutura.
3- Filtro pelo SH4 de milho, soja e algodão.
4- Deduplicação de SH4 (SELECT DISTINCT).
5- Remoção de espaços em branco em codigos e textos (TRIM).
6- Conversão de dados para inteiros (CO_ANO, CO_MES, KG_LIQUIDO e VL_FOB).
7- Criação de colunas derivadas:
    -> data_ref: gera uma coluna (DATE) que pode ser usada para gráficos.
    -> produto: traduz os codigos dos produtos filtrados para identificação.
    -> toneladas: converte KG_LIQUIDO para toneladas.

8- Remoção de zeros invalidos (registros sem valor: VL_FOB <= 0 ou com peso arredondado para 0kg).
9- Validação após os tratamentos em operacoes_agro (total maior que zero, nenhum municipio ou pais ficaram nulos apos o cruzamento e vazamento de codigo fora do filtro).

## 3.2 MODELAGEM E CARGA NO POSTGRESQL

Para a etapa do banco relacional, instalei e configurei o PostgreSQL localmente no Windows, mantendo os dados de conexão (host, porta, banco, usuário e senha) salvos no arquivo .env. Em seguida, implementei o script `carregar_postgres.py` utilizando SQLAlchemy para criar a estrutura das tabelas, fazer a inserção em lotes e rodar consultas de validação.

Os dados tratados foram organizados em um modelo estrela (fatos e dimensões):

### Estrutura das tabelas e tipos de dados:
1- Dimensões (`dim_ncm`, `dim_municipios` e `dim_paises`): armazenam os cadastros de referência sem repetição. Na `dim_ncm`, a chave primária usada foi o código `co_sh4` (4 dígitos), pois é a granularidade máxima de produto disponível na base detalhada por município. Todos os códigos identificadores (`co_sh4`, `co_mun`, `co_pais`) foram definidos como `VARCHAR` para preservar zeros à esquerda.
2- Fatos (`fato_exportacoes` e `fato_importacoes`): armazenam as operações separadas por fluxo, relacionando cada registro às três dimensões por chaves estrangeiras (`FOREIGN KEY`).
    -> `ano` e `mes`: definidos como `SMALLINT` e `data_ref` como `DATE`.
    -> `kg_liquido` e `vl_fob_usd`: definidos como `BIGINT` (64 bits) para evitar estouro numérico nas somas agregadas e erros de arredondamento.
    -> Chave primária composta por `(ano, mes, co_sh4, co_mun, co_pais)`, que identifica cada operação de forma única.

### Consistência e comportamento em reexecuções:
1- Consistência dos dados: as tabelas possuem restrições `NOT NULL`, chaves estrangeiras obrigatórias (impedindo operações sem produto, município ou país cadastrado) e travas `CHECK` (`ano >= 2010`, `mes` entre 1 e 12, `kg_liquido > 0` e `vl_fob_usd > 0`). Toda a carga roda dentro de uma única transação (fazendo rollback automático em caso de erro) e, ao final, consultas via SQLAlchemy conferem se a contagem de linhas e as somas de peso e valor FOB no PostgreSQL batem exatamente com os totais do DuckDB.
2- Comportamento em reexecuções: a inserção utiliza `UPSERT` (`INSERT ... ON CONFLICT DO UPDATE`). Caso o script seja executado novamente, a estrutura existente é mantida (`create_all`) e nenhuma linha é duplicada: registros com a mesma chave primária têm seus valores atualizados (cobrindo eventuais retificações do MDIC) e apenas operações novas são inseridas.