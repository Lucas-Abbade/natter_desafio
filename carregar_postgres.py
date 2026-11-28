import os
from pathlib import Path
import sys

import duckdb
from dotenv import load_dotenv
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    Connection,
    Date,
    Engine,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    create_engine,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

PASTA_BASE = Path(__file__).resolve().parent
PASTA_DADOS = PASTA_BASE / "dados"
BANCO_DUCKDB = PASTA_DADOS / "comex_agro.duckdb"
TAMANHO_LOTE = 4000  

metadata = MetaData()

dim_ncm = Table(
    "dim_ncm",
    metadata,
    Column("co_sh4", String(4), primary_key=True),
    Column("produto", String(20), nullable=False),
    Column("no_sh4_por", Text, nullable=False),
    Column("co_sh2", String(2), nullable=False),
    Column("no_sh2_por", Text, nullable=False),
    Column("co_secao", String(5), nullable=False),
    Column("no_sec_por", Text, nullable=False),
)

dim_municipios = Table(
    "dim_municipios",
    metadata,
    Column("co_mun", String(7), primary_key=True),
    Column("no_mun", String(120), nullable=False),
    Column("sg_uf", String(2), nullable=False),
)

dim_paises = Table(
    "dim_paises",
    metadata,
    Column("co_pais", String(3), primary_key=True),
    Column("co_pais_isoa3", String(3), nullable=False),
    Column("no_pais", String(120), nullable=False),
)


def criar_tabela_fato(nome: str) -> Table:
    return Table(
        nome,
        metadata,
        Column("ano", SmallInteger, primary_key=True),
        Column("mes", SmallInteger, primary_key=True),
        Column("co_sh4", String(4), ForeignKey("dim_ncm.co_sh4"), primary_key=True),
        Column("co_mun", String(7), ForeignKey("dim_municipios.co_mun"), primary_key=True),
        Column("co_pais", String(3), ForeignKey("dim_paises.co_pais"), primary_key=True),
        Column("data_ref", Date, nullable=False),
        Column("kg_liquido", BigInteger, nullable=False),
        Column("vl_fob_usd", BigInteger, nullable=False),
        CheckConstraint("ano >= 2010", name=f"ck_{nome}_ano"),
        CheckConstraint("mes BETWEEN 1 AND 12", name=f"ck_{nome}_mes"),
        CheckConstraint("kg_liquido > 0", name=f"ck_{nome}_kg"),
        CheckConstraint("vl_fob_usd > 0", name=f"ck_{nome}_vl"),
        Index(f"ix_{nome}_data_ref", "data_ref"),
        Index(f"ix_{nome}_sh4", "co_sh4"),
        Index(f"ix_{nome}_mun", "co_mun"),
        Index(f"ix_{nome}_pais", "co_pais"),
    )


fato_exportacoes = criar_tabela_fato("fato_exportacoes")
fato_importacoes = criar_tabela_fato("fato_importacoes")


def criar_engine_postgres() -> Engine:
    host = os.getenv("POSTGRES_HOST", "localhost").strip() or "localhost"
    porta = os.getenv("POSTGRES_PORT", "5432").strip() or "5432"
    banco = os.getenv("POSTGRES_DB", "").strip()
    usuario = os.getenv("POSTGRES_USER", "").strip()
    senha = os.getenv("POSTGRES_PASSWORD", "")

    if not all((banco, usuario, senha)):
        sys.exit("erro: Configure POSTGRES_DB, POSTGRES_USER e POSTGRES_PASSWORD no arquivo .env")

    url = URL.create(
        drivername="postgresql+psycopg",
        username=usuario,
        password=senha,
        host=host,
        port=int(porta),
        database=banco,
    )
    return create_engine(url)


def consultar_dicts(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    rel = con.sql(sql)
    colunas = rel.columns
    return [dict(zip(colunas, linha)) for linha in rel.fetchall()]


def extrair_dados() -> tuple[dict[str, list[dict]], dict[str, tuple[int, int, int]]]:
    arquivos_necessarios = (
        BANCO_DUCKDB,
        PASTA_DADOS / "NCM_SH.csv",
        PASTA_DADOS / "UF_MUN.csv",
        PASTA_DADOS / "PAIS.csv",
    )
    faltantes = [arq.name for arq in arquivos_necessarios if not arq.exists()]
    if faltantes:
        sys.exit(f"erro: Arquivo(s) não encontrado(s) em {PASTA_DADOS}: {', '.join(faltantes)}")

    with duckdb.connect(str(BANCO_DUCKDB), read_only=True) as con:
        ncm = consultar_dicts(
            con,
            f"""
            SELECT DISTINCT
                TRIM(CO_SH4) AS co_sh4,
                CASE TRIM(CO_SH4)
                    WHEN '1201' THEN 'Soja'
                    WHEN '1005' THEN 'Milho'
                    WHEN '5201' THEN 'Algodão'
                END AS produto,
                TRIM(NO_SH4_POR) AS no_sh4_por,
                TRIM(CO_SH2) AS co_sh2,
                TRIM(NO_SH2_POR) AS no_sh2_por,
                TRIM(CO_NCM_SECROM) AS co_secao,
                TRIM(NO_SEC_POR) AS no_sec_por
            FROM read_csv(
                '{(PASTA_DADOS / "NCM_SH.csv").as_posix()}',
                delim=';', header=true, quote='"', escape='"',
                encoding='latin-1', strict_mode=false, all_varchar=true
            )
            WHERE TRIM(CO_SH4) IN ('1005', '1201', '5201')
            ORDER BY co_sh4
            """,
        )
        municipios = consultar_dicts(
            con,
            f"""
            SELECT
                TRIM(CO_MUN_GEO) AS co_mun,
                TRIM(NO_MUN_MIN) AS no_mun,
                TRIM(SG_UF) AS sg_uf
            FROM read_csv(
                '{(PASTA_DADOS / "UF_MUN.csv").as_posix()}',
                delim=';', header=true, quote='"', escape='"',
                encoding='latin-1', strict_mode=false, all_varchar=true
            )
            ORDER BY co_mun
            """,
        )
        paises = consultar_dicts(
            con,
            f"""
            SELECT
                TRIM(CO_PAIS) AS co_pais,
                TRIM(CO_PAIS_ISOA3) AS co_pais_isoa3,
                TRIM(NO_PAIS) AS no_pais
            FROM read_csv(
                '{(PASTA_DADOS / "PAIS.csv").as_posix()}',
                delim=';', header=true, quote='"', escape='"',
                encoding='latin-1', strict_mode=false, all_varchar=true
            )
            ORDER BY co_pais
            """,
        )
        exportacoes = consultar_dicts(
            con,
            """
            SELECT ano, mes, sh4 AS co_sh4, co_mun, co_pais, data_ref, kg_liquido, vl_fob_usd
            FROM operacoes_agro
            WHERE fluxo = 'EXP'
            """,
        )
        importacoes = consultar_dicts(
            con,
            """
            SELECT ano, mes, sh4 AS co_sh4, co_mun, co_pais, data_ref, kg_liquido, vl_fob_usd
            FROM operacoes_agro
            WHERE fluxo = 'IMP'
            """,
        )
        esperado = {
            fluxo: (int(qtd), int(kg), int(usd))
            for fluxo, qtd, kg, usd in con.sql(
                """
                SELECT fluxo, COUNT(*), SUM(kg_liquido), SUM(vl_fob_usd)
                FROM operacoes_agro
                GROUP BY fluxo
                """
            ).fetchall()
        }

    carga = {
        "dim_ncm": ncm,
        "dim_municipios": municipios,
        "dim_paises": paises,
        "fato_exportacoes": exportacoes,
        "fato_importacoes": importacoes,
    }
    return carga, esperado


def upsert_em_lotes(conn: Connection, tabela: Table, registros: list[dict]) -> None:
    pks = [col.name for col in tabela.primary_key.columns]
    nao_pks = [col.name for col in tabela.columns if col.name not in pks]

    for inicio in range(0, len(registros), TAMANHO_LOTE):
        lote = registros[inicio : inicio + TAMANHO_LOTE]
        stmt = pg_insert(tabela).values(lote)
        stmt = stmt.on_conflict_do_update(
            index_elements=pks,
            set_={col: getattr(stmt.excluded, col) for col in nao_pks},
        )
        conn.execute(stmt)


def validar_consistencia(conn: Connection, esperado: dict[str, tuple[int, int, int]]) -> list[tuple]:
    pares_fato = (("EXP", fato_exportacoes), ("IMP", fato_importacoes))
    resumo = []

    for fluxo, tabela_fato in pares_fato:
        # O INNER JOIN com as 3 dimensões garante que todas as FKs existem e batem com os totais de origem.
        qtd, soma_kg, soma_usd = conn.execute(
            select(
                func.count(),
                func.coalesce(func.sum(tabela_fato.c.kg_liquido), 0),
                func.coalesce(func.sum(tabela_fato.c.vl_fob_usd), 0),
            )
            .select_from(tabela_fato)
            .join(dim_ncm, tabela_fato.c.co_sh4 == dim_ncm.c.co_sh4)
            .join(dim_municipios, tabela_fato.c.co_mun == dim_municipios.c.co_mun)
            .join(dim_paises, tabela_fato.c.co_pais == dim_paises.c.co_pais)
        ).one()

        obtido = (int(qtd), int(soma_kg), int(soma_usd))
        assert obtido == esperado[fluxo], f"Divergência em {tabela_fato.name}: PG={obtido} != DuckDB={esperado[fluxo]}"

        linhas_produto = conn.execute(
            select(
                dim_ncm.c.produto,
                func.count(),
                func.sum(tabela_fato.c.kg_liquido),
                func.sum(tabela_fato.c.vl_fob_usd),
            )
            .select_from(tabela_fato)
            .join(dim_ncm, tabela_fato.c.co_sh4 == dim_ncm.c.co_sh4)
            .group_by(dim_ncm.c.produto)
            .order_by(dim_ncm.c.produto)
        ).all()

        for produto, op, kg, usd in linhas_produto:
            resumo.append((tabela_fato.name, produto, int(op), int(kg) / 1000.0, int(usd)))

    return resumo


def main() -> None:
    load_dotenv(PASTA_BASE / ".env")
    engine = criar_engine_postgres()
    carga, esperado = extrair_dados()

    ordem_tabelas = (dim_ncm, dim_municipios, dim_paises, fato_exportacoes, fato_importacoes)

    try:
        metadata.create_all(engine)
        with engine.begin() as conn:
            for tabela in ordem_tabelas:
                registros = carga[tabela.name]
                print(f"Carregando {tabela.name} ({len(registros):,} registros)...")
                upsert_em_lotes(conn, tabela, registros)

            resumo = validar_consistencia(conn, esperado)
    except SQLAlchemyError as exc:
        sys.exit(f"[ERRO] Falha no PostgreSQL: {exc}")
    finally:
        engine.dispose()

    print("\nCarga e validação concluídas com sucesso no PostgreSQL:\n")
    for nome_fato, produto, op, ton, usd in resumo:
        print(f"  {nome_fato:<17} | {produto:<8} | {op:>7} op. | {ton:>14,.1f} t | US$ {usd:>15,}")


if __name__ == "__main__":
    main()
