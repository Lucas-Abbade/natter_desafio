import os
from pathlib import Path
import sys

import duckdb
from dotenv import load_dotenv

PASTA_BASE = Path(__file__).resolve().parent
BANCO_SAIDA = PASTA_BASE / "dados" / "comex_agro.duckdb"

SQL_TRANSFORMACAO = """
CREATE OR REPLACE TABLE operacoes_agro AS
WITH operacoes_brutas AS (
    SELECT 'EXP' AS fluxo, *
    FROM read_csv($exp_uri, delim=';', header=true, quote='"', all_varchar=true)
    WHERE SH4 IN ('1005', '1201', '5201')
    UNION ALL
    SELECT 'IMP' AS fluxo, *
    FROM read_csv($imp_uri, delim=';', header=true, quote='"', all_varchar=true)
    WHERE SH4 IN ('1005', '1201', '5201')
),
sh4_mestre AS (
    SELECT DISTINCT
        TRIM(CO_SH4) AS co_sh4,
        TRIM(NO_SH4_POR) AS descricao_sh4
    FROM read_csv(
        $ncm_uri,
        delim=';', header=true, quote='"', escape='"',
        encoding='latin-1', strict_mode=false, all_varchar=true
    )
    WHERE TRIM(CO_SH4) IN ('1005', '1201', '5201')
),
paises AS (
    SELECT
        TRIM(CO_PAIS) AS co_pais,
        TRIM(NO_PAIS) AS pais,
        TRIM(CO_PAIS_ISOA3) AS pais_iso3
    FROM read_csv(
        $pais_uri,
        delim=';', header=true, quote='"', escape='"',
        encoding='latin-1', strict_mode=false, all_varchar=true
    )
),
municipios AS (
    SELECT
        TRIM(CO_MUN_GEO) AS co_mun,
        TRIM(NO_MUN_MIN) AS municipio,
        TRIM(SG_UF) AS uf
    FROM read_csv(
        $mun_uri,
        delim=';', header=true, quote='"', escape='"',
        encoding='latin-1', strict_mode=false, all_varchar=true
    )
)
SELECT
    o.fluxo,
    CAST(o.CO_ANO AS INTEGER) AS ano,
    CAST(o.CO_MES AS INTEGER) AS mes,
    make_date(CAST(o.CO_ANO AS INTEGER), CAST(o.CO_MES AS INTEGER), 1) AS data_ref,
    TRIM(o.SH4) AS sh4,
    CASE TRIM(o.SH4)
        WHEN '1201' THEN 'Soja'
        WHEN '1005' THEN 'Milho'
        WHEN '5201' THEN 'Algodão'
    END AS produto,
    s.descricao_sh4,
    COALESCE(m.uf, TRIM(o.SG_UF_MUN)) AS uf,
    TRIM(o.CO_MUN) AS co_mun,
    m.municipio,
    TRIM(o.CO_PAIS) AS co_pais,
    p.pais,
    p.pais_iso3,
    CAST(o.KG_LIQUIDO AS BIGINT) AS kg_liquido,
    ROUND(CAST(o.KG_LIQUIDO AS DOUBLE) / 1000.0, 3) AS toneladas,
    CAST(o.VL_FOB AS BIGINT) AS vl_fob_usd
FROM operacoes_brutas o
JOIN sh4_mestre s ON TRIM(o.SH4) = s.co_sh4
LEFT JOIN paises p ON TRIM(o.CO_PAIS) = p.co_pais
LEFT JOIN municipios m ON TRIM(o.CO_MUN) = m.co_mun
WHERE TRY_CAST(o.KG_LIQUIDO AS BIGINT) > 0
  AND TRY_CAST(o.VL_FOB AS BIGINT) > 0
ORDER BY ano, mes, fluxo, produto;
"""


def sql_literal(valor: str) -> str:
    
    return "'" + valor.replace("'", "''") + "'"


def configurar_s3(con: duckdb.DuckDBPyConnection) -> str:
    bucket = os.getenv("AWS_S3_BUCKET", "").strip()
    prefixo = os.getenv("AWS_S3_PREFIX", "").strip().strip("/")
    key_id = os.getenv("AWS_ACCESS_KEY_ID", "").strip()
    secret = os.getenv("AWS_SECRET_ACCESS_KEY", "").strip()
    regiao = os.getenv("AWS_DEFAULT_REGION", "us-east-1").strip() or "us-east-1"
    token = os.getenv("AWS_SESSION_TOKEN", "").strip()

    if not all((bucket, prefixo, key_id, secret)):
        sys.exit("[ERRO] Configure AWS_S3_BUCKET, AWS_S3_PREFIX, AWS_ACCESS_KEY_ID e AWS_SECRET_ACCESS_KEY no .env")

    con.execute("INSTALL httpfs; LOAD httpfs;")
    extra_token = f", SESSION_TOKEN {sql_literal(token)}" if token else ""
    con.execute(
        f"""
        CREATE OR REPLACE SECRET s3_natter (
            TYPE s3,
            KEY_ID {sql_literal(key_id)},
            SECRET {sql_literal(secret)},
            REGION {sql_literal(regiao)}
            {extra_token}
        );
        """
    )
    return f"s3://{bucket}/{prefixo}"


def executar_pipeline(con: duckdb.DuckDBPyConnection, base_uri: str) -> None:

    uris = {
        "exp_uri": f"{base_uri}/exportacoes/EXP_*_MUN.csv",
        "imp_uri": f"{base_uri}/importacoes/IMP_*_MUN.csv",
        "ncm_uri": f"{base_uri}/dados_mestres/NCM_SH.csv",
        "pais_uri": f"{base_uri}/dados_mestres/PAIS.csv",
        "mun_uri": f"{base_uri}/dados_mestres/UF_MUN.csv",
    }
    con.execute(SQL_TRANSFORMACAO, uris)

    total, invalidos, nulos = con.execute(
        """
        SELECT
            COUNT(*),
            COUNT(*) FILTER (WHERE sh4 NOT IN ('1005', '1201', '5201') OR kg_liquido <= 0 OR vl_fob_usd <= 0),
            COUNT(*) FILTER (WHERE produto IS NULL OR pais IS NULL OR municipio IS NULL)
        FROM operacoes_agro
        """
    ).fetchone()
    assert total > 0 and invalidos == 0 and nulos == 0, f"Falha na validação: total={total}, invalidos={invalidos}, nulos={nulos}"

def main() -> None:
    load_dotenv(PASTA_BASE / ".env")
    BANCO_SAIDA.parent.mkdir(parents=True, exist_ok=True)

    with duckdb.connect(str(BANCO_SAIDA)) as con:
        base_uri = configurar_s3(con)
        print(f"Lendo dados de {base_uri} e processando com DuckDB...")
        executar_pipeline(con, base_uri)

        resumo = con.execute(
            """
            SELECT produto, fluxo, COUNT(*) AS operacoes, ROUND(SUM(toneladas), 1) AS total_ton, SUM(vl_fob_usd) AS total_usd
            FROM operacoes_agro
            GROUP BY produto, fluxo
            ORDER BY produto, fluxo
            """
        ).fetchall()

    print(f"\nTabela 'operacoes_agro' salva em {BANCO_SAIDA}\n")
    for produto, fluxo, operacoes, total_ton, total_usd in resumo:
        print(f"  {produto:<8} | {fluxo} | {operacoes:>7} op. | {total_ton:>14,.1f} t | US$ {total_usd:>15,}")


if __name__ == "__main__":
    main()
