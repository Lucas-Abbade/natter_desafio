!!!a Este é um documento descritivo dos passos para a resolução do desafio proposto pelo processo seletivo de estágio da Natter.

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