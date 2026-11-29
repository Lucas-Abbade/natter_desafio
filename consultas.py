from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv
import pandas as pd
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

PASTA_BASE = Path(__file__).resolve().parent

FLUXOS_VALIDOS = {"AMBOS", "EXP", "IMP"}
ROTULOS_UF_ESPECIAIS = {
    "EX": "EX (Exterior)",
    "ND": "ND (Não Declarado)",
}


@dataclass(frozen=True)
class Filtros:
    ano_ini: int = 2010
    ano_fim: int = 2026
    meses: tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)
    produtos: tuple[str, ...] = ("Algodão", "Milho", "Soja")
    fluxo: str = "AMBOS"
    ufs: tuple[str, ...] = ()
    paises: tuple[str, ...] = ()


def rotulo_uf(sg_uf: str) -> str:
    return ROTULOS_UF_ESPECIAIS.get(sg_uf, sg_uf)


def criar_engine_postgres() -> Engine:
    load_dotenv(PASTA_BASE / ".env")
    host = os.getenv("POSTGRES_HOST", "localhost").strip() or "localhost"
    porta = os.getenv("POSTGRES_PORT", "5432").strip() or "5432"
    banco = os.getenv("POSTGRES_DB", "").strip()
    usuario = os.getenv("POSTGRES_USER", "").strip()
    senha = os.getenv("POSTGRES_PASSWORD", "")

    if not all((banco, usuario, senha)):
        raise RuntimeError(
            "Configure POSTGRES_DB, POSTGRES_USER e POSTGRES_PASSWORD no arquivo .env."
        )

    url = URL.create(
        drivername="postgresql+psycopg",
        username=usuario,
        password=senha,
        host=host,
        port=int(porta),
        database=banco,
    )
    return create_engine(url, pool_pre_ping=True)


def _executar_df(engine: Engine, sql: str, params: dict | None = None) -> pd.DataFrame:
    with engine.connect() as conn:
        res = conn.execute(text(sql), params or {})
        return pd.DataFrame(res.fetchall(), columns=list(res.keys()))


def _cte_base(filtros: Filtros, forcar_ambos_fluxos: bool = False) -> tuple[str, dict]:
    fluxo = "AMBOS" if forcar_ambos_fluxos else filtros.fluxo
    if fluxo not in FLUXOS_VALIDOS:
        raise ValueError(f"Fluxo inválido: {fluxo}")

    if not filtros.meses or not filtros.produtos or filtros.ano_ini > filtros.ano_fim:
        # Filtros obrigatórios vazios retornam esquema válido com zero linhas sem varrer tabelas.
        cte_vazia = """
        WITH base AS (
            SELECT
                ''::text AS fluxo, 0::smallint AS ano, 0::smallint AS mes,
                CURRENT_DATE AS data_ref, ''::varchar AS co_sh4, ''::varchar AS produto,
                ''::varchar AS co_mun, ''::varchar AS no_mun, ''::varchar AS sg_uf,
                ''::varchar AS co_pais, ''::varchar AS co_pais_isoa3, ''::varchar AS no_pais,
                0::bigint AS kg_liquido, 0::bigint AS vl_fob_usd
            WHERE FALSE
        )
        """
        return cte_vazia, {}

    params: dict = {
        "ano_ini": int(filtros.ano_ini),
        "ano_fim": int(filtros.ano_fim),
        "meses": [int(m) for m in filtros.meses],
        "produtos": list(filtros.produtos),
    }

    filtro_fato = "ano BETWEEN :ano_ini AND :ano_fim AND mes = ANY(:meses)"
    partes_fatos = []
    if fluxo in ("AMBOS", "EXP"):
        partes_fatos.append(
            f"SELECT 'EXP'::text AS fluxo, ano, mes, data_ref, co_sh4, co_mun, co_pais, kg_liquido, vl_fob_usd "
            f"FROM fato_exportacoes WHERE {filtro_fato}"
        )
    if fluxo in ("AMBOS", "IMP"):
        partes_fatos.append(
            f"SELECT 'IMP'::text AS fluxo, ano, mes, data_ref, co_sh4, co_mun, co_pais, kg_liquido, vl_fob_usd "
            f"FROM fato_importacoes WHERE {filtro_fato}"
        )

    condicoes = ["n.produto = ANY(:produtos)"]
    if filtros.ufs:
        condicoes.append("m.sg_uf = ANY(:ufs)")
        params["ufs"] = list(filtros.ufs)
    if filtros.paises:
        condicoes.append("f.co_pais = ANY(:paises)")
        params["paises"] = list(filtros.paises)

    where_extra = " AND ".join(condicoes)
    cte = f"""
    WITH fatos AS (
        {" UNION ALL ".join(partes_fatos)}
    ),
    base AS (
        SELECT
            f.fluxo,
            f.ano,
            f.mes,
            f.data_ref,
            f.co_sh4,
            n.produto,
            f.co_mun,
            m.no_mun,
            m.sg_uf,
            f.co_pais,
            p.co_pais_isoa3,
            p.no_pais,
            f.kg_liquido,
            f.vl_fob_usd
        FROM fatos f
        JOIN dim_ncm n ON n.co_sh4 = f.co_sh4
        JOIN dim_municipios m ON m.co_mun = f.co_mun
        JOIN dim_paises p ON p.co_pais = f.co_pais
        WHERE {where_extra}
    )
    """
    return cte, params


def carregar_metadados_filtros(engine: Engine) -> dict:
    with engine.connect() as conn:
        ano_min, ano_max = conn.execute(
            text(
                """
                SELECT MIN(ano), MAX(ano) FROM (
                    SELECT MIN(ano) AS ano FROM fato_exportacoes
                    UNION ALL
                    SELECT MAX(ano) AS ano FROM fato_exportacoes
                    UNION ALL
                    SELECT MIN(ano) AS ano FROM fato_importacoes
                    UNION ALL
                    SELECT MAX(ano) AS ano FROM fato_importacoes
                ) t
                """
            )
        ).one()

        mes_max_ultimo_ano = conn.execute(
            text(
                """
                SELECT COALESCE(MAX(mes), 12) FROM (
                    SELECT MAX(mes) AS mes FROM fato_exportacoes WHERE ano = :ano_max
                    UNION ALL
                    SELECT MAX(mes) AS mes FROM fato_importacoes WHERE ano = :ano_max
                ) t
                """
            ),
            {"ano_max": int(ano_max)},
        ).scalar_one()

        produtos = [
            r[0]
            for r in conn.execute(
                text("SELECT DISTINCT produto FROM dim_ncm ORDER BY produto")
            ).fetchall()
        ]

        ufs = [
            r[0]
            for r in conn.execute(
                text(
                    """
                    SELECT DISTINCT m.sg_uf
                    FROM (
                        SELECT DISTINCT co_mun FROM fato_exportacoes
                        UNION
                        SELECT DISTINCT co_mun FROM fato_importacoes
                    ) f
                    JOIN dim_municipios m ON m.co_mun = f.co_mun
                    ORDER BY m.sg_uf
                    """
                )
            ).fetchall()
        ]

        paises = [
            (r[0], r[1])
            for r in conn.execute(
                text(
                    """
                    SELECT p.co_pais, p.no_pais
                    FROM (
                        SELECT DISTINCT co_pais FROM fato_exportacoes
                        UNION
                        SELECT DISTINCT co_pais FROM fato_importacoes
                    ) f
                    JOIN dim_paises p ON p.co_pais = f.co_pais
                    ORDER BY p.no_pais
                    """
                )
            ).fetchall()
        ]

    return {
        "ano_min": int(ano_min),
        "ano_max": int(ano_max),
        "mes_max_ultimo_ano": int(mes_max_ultimo_ano),
        "produtos": produtos,
        "ufs": ufs,
        "paises": paises,
    }


def consultar_evolucao_anual(
    engine: Engine, filtros: Filtros, forcar_ambos_fluxos: bool = False
) -> pd.DataFrame:
    cte, params = _cte_base(filtros, forcar_ambos_fluxos=forcar_ambos_fluxos)
    sql = f"""
    {cte}
    SELECT
        ano::integer AS ano,
        fluxo,
        produto,
        COUNT(*)::bigint AS operacoes,
        COALESCE(SUM(kg_liquido), 0)::bigint AS kg_liquido,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd,
        CASE WHEN COALESCE(SUM(kg_liquido), 0) > 0
             THEN (SUM(vl_fob_usd) * 1000.0 / SUM(kg_liquido))::double precision
             ELSE 0.0
        END AS preco_usd_ton
    FROM base
    GROUP BY ano, fluxo, produto
    ORDER BY ano, fluxo, produto
    """
    return _executar_df(engine, sql, params)


def consultar_paises(engine: Engine, filtros: Filtros) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    sql = f"""
    {cte}
    SELECT
        fluxo,
        co_pais,
        co_pais_isoa3,
        no_pais,
        COUNT(*)::bigint AS operacoes,
        COALESCE(SUM(kg_liquido), 0)::bigint AS kg_liquido,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd,
        CASE WHEN COALESCE(SUM(kg_liquido), 0) > 0
             THEN (SUM(vl_fob_usd) * 1000.0 / SUM(kg_liquido))::double precision
             ELSE 0.0
        END AS preco_usd_ton
    FROM base
    GROUP BY fluxo, co_pais, co_pais_isoa3, no_pais
    ORDER BY vl_fob_usd DESC
    """
    return _executar_df(engine, sql, params)


def consultar_paises_por_ano(engine: Engine, filtros: Filtros) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    sql = f"""
    {cte}
    SELECT
        ano::integer AS ano,
        co_pais,
        no_pais,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd
    FROM base
    GROUP BY ano, co_pais, no_pais
    ORDER BY ano, vl_fob_usd DESC
    """
    return _executar_df(engine, sql, params)


def consultar_municipios(engine: Engine, filtros: Filtros) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    sql = f"""
    {cte}
    SELECT
        co_mun,
        no_mun,
        sg_uf,
        (no_mun || ' - ' || sg_uf) AS mun_uf,
        COUNT(*)::bigint AS operacoes,
        COALESCE(SUM(kg_liquido), 0)::bigint AS kg_liquido,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd,
        CASE WHEN COALESCE(SUM(kg_liquido), 0) > 0
             THEN (SUM(vl_fob_usd) * 1000.0 / SUM(kg_liquido))::double precision
             ELSE 0.0
        END AS preco_usd_ton
    FROM base
    GROUP BY co_mun, no_mun, sg_uf
    ORDER BY vl_fob_usd DESC
    """
    df = _executar_df(engine, sql, params)
    if not df.empty:
        df["uf_rotulo"] = df["sg_uf"].map(rotulo_uf)
    else:
        df["uf_rotulo"] = pd.Series(dtype="str")
    return df


def consultar_ufs_por_ano(engine: Engine, filtros: Filtros) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    sql = f"""
    {cte}
    SELECT
        ano::integer AS ano,
        sg_uf,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd
    FROM base
    GROUP BY ano, sg_uf
    ORDER BY ano, vl_fob_usd DESC
    """
    df = _executar_df(engine, sql, params)
    if not df.empty:
        df["uf_rotulo"] = df["sg_uf"].map(rotulo_uf)
    else:
        df["uf_rotulo"] = pd.Series(dtype="str")
    return df


def consultar_corredores_uf_pais(engine: Engine, filtros: Filtros) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    sql = f"""
    {cte}
    SELECT
        sg_uf,
        no_pais,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd
    FROM base
    GROUP BY sg_uf, no_pais
    ORDER BY vl_fob_usd DESC
    """
    df = _executar_df(engine, sql, params)
    if not df.empty:
        df["uf_rotulo"] = df["sg_uf"].map(rotulo_uf)
    else:
        df["uf_rotulo"] = pd.Series(dtype="str")
    return df


def consultar_sazonalidade(engine: Engine, filtros: Filtros) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    sql = f"""
    {cte}
    SELECT
        ano::integer AS ano,
        mes::integer AS mes,
        produto,
        COUNT(*)::bigint AS operacoes,
        (COALESCE(SUM(kg_liquido), 0) / 1000.0)::double precision AS toneladas,
        COALESCE(SUM(vl_fob_usd), 0)::bigint AS vl_fob_usd,
        CASE WHEN COALESCE(SUM(kg_liquido), 0) > 0
             THEN (SUM(vl_fob_usd) * 1000.0 / SUM(kg_liquido))::double precision
             ELSE 0.0
        END AS preco_usd_ton
    FROM base
    GROUP BY ano, mes, produto
    ORDER BY ano, mes, produto
    """
    return _executar_df(engine, sql, params)


def consultar_crescimento_entidades(
    engine: Engine,
    filtros: Filtros,
    dimensao: str,
    ano_base: int,
    ano_comp: int,
) -> pd.DataFrame:
    mapa_colunas = {
        "pais": ("co_pais", "no_pais"),
        "municipio": ("co_mun", "(no_mun || ' - ' || sg_uf)"),
        "uf": ("sg_uf", "sg_uf"),
    }
    if dimensao not in mapa_colunas:
        raise ValueError(f"Dimensão inválida: {dimensao}")
    if ano_base >= ano_comp:
        return pd.DataFrame(
            columns=[
                "codigo",
                "entidade",
                "fob_base",
                "fob_comp",
                "ton_base",
                "ton_comp",
                "delta_fob",
                "cagr_pct",
            ]
        )

    col_id, expr_nome = mapa_colunas[dimensao]
    cte, params = _cte_base(filtros)
    params = {**params, "ano_b": int(ano_base), "ano_c": int(ano_comp)}
    anos_diff = ano_comp - ano_base

    sql = f"""
    {cte},
    agregado AS (
        SELECT
            {col_id} AS codigo,
            {expr_nome} AS entidade,
            COALESCE(SUM(vl_fob_usd) FILTER (WHERE ano = :ano_b), 0)::bigint AS fob_base,
            COALESCE(SUM(vl_fob_usd) FILTER (WHERE ano = :ano_c), 0)::bigint AS fob_comp,
            (COALESCE(SUM(kg_liquido) FILTER (WHERE ano = :ano_b), 0) / 1000.0)::double precision AS ton_base,
            (COALESCE(SUM(kg_liquido) FILTER (WHERE ano = :ano_c), 0) / 1000.0)::double precision AS ton_comp
        FROM base
        WHERE ano IN (:ano_b, :ano_c)
        GROUP BY {col_id}, {expr_nome}
    )
    SELECT
        codigo,
        entidade,
        fob_base,
        fob_comp,
        ton_base,
        ton_comp,
        (fob_comp - fob_base)::bigint AS delta_fob,
        CASE WHEN fob_base > 0 AND fob_comp > 0
             THEN ((POWER(fob_comp::double precision / fob_base::double precision, 1.0 / {int(anos_diff)}) - 1.0) * 100.0)::double precision
             ELSE NULL
        END AS cagr_pct
    FROM agregado
    WHERE fob_base > 0 OR fob_comp > 0
    ORDER BY delta_fob DESC
    """
    df = _executar_df(engine, sql, params)
    if dimensao == "uf" and not df.empty:
        df["entidade"] = df["entidade"].map(rotulo_uf)
    return df


def consultar_operacoes_detalhadas(
    engine: Engine,
    filtros: Filtros,
    busca: str = "",
    apenas_outliers: bool = False,
    limite: int = 1000,
) -> pd.DataFrame:
    cte, params = _cte_base(filtros)
    busca_limpa = busca.strip()
    filtro_busca = ""
    if busca_limpa:
        params["busca"] = f"%{busca_limpa}%"
        filtro_busca = "AND (no_mun ILIKE :busca OR no_pais ILIKE :busca OR sg_uf ILIKE :busca)"

    params["limite"] = max(1, min(int(limite), 10000))
    # Preço ponderado médio do produto/fluxo como referência rápida (1 única passagem via window function, sem re-escanear CTE).
    filtro_outlier = (
        "WHERE (ref_preco_ton > 0 AND (preco_usd_ton > ref_preco_ton * 3.0 OR preco_usd_ton < ref_preco_ton / 3.0))"
        if apenas_outliers
        else ""
    )
    ordem = "preco_usd_ton DESC" if apenas_outliers else "vl_fob_usd DESC"

    sql = f"""
    {cte},
    enriquecida AS (
        SELECT
            data_ref,
            ano::integer AS ano,
            mes::integer AS mes,
            fluxo,
            produto,
            co_sh4,
            sg_uf,
            no_mun,
            no_pais,
            kg_liquido,
            ROUND((kg_liquido / 1000.0)::numeric, 3)::double precision AS toneladas,
            vl_fob_usd,
            ROUND((vl_fob_usd * 1000.0 / kg_liquido)::numeric, 2)::double precision AS preco_usd_ton,
            ROUND(
                (SUM(vl_fob_usd) OVER (PARTITION BY fluxo, produto) * 1000.0
                 / NULLIF(SUM(kg_liquido) OVER (PARTITION BY fluxo, produto), 0))::numeric,
                2
            )::double precision AS ref_preco_ton
        FROM base
        WHERE 1=1 {filtro_busca}
    )
    SELECT
        data_ref, ano, mes, fluxo, produto, co_sh4, sg_uf, no_mun, no_pais,
        kg_liquido, toneladas, vl_fob_usd, preco_usd_ton, ref_preco_ton AS mediana_preco
    FROM enriquecida
    {filtro_outlier}
    ORDER BY {ordem}
    LIMIT :limite
    """
    return _executar_df(engine, sql, params)


def calcular_metricas_concentracao(serie_valores: pd.Series) -> dict[str, float | int]:
    valores = serie_valores[serie_valores > 0].sort_values(ascending=False)
    total = float(valores.sum())
    if total <= 0 or valores.empty:
        return {"top1_pct": 0.0, "top3_pct": 0.0, "top5_pct": 0.0, "hhi": 0.0, "qtd_80_pct": 0}

    shares = valores / total
    acumulado = shares.cumsum()
    # Quantidade mínima de entidades para atingir >= 80% do valor total (Curva de Pareto).
    qtd_80 = int((acumulado < 0.80).sum()) + 1
    qtd_80 = min(qtd_80, len(valores))

    return {
        "top1_pct": float(shares.iloc[:1].sum() * 100.0),
        "top3_pct": float(shares.iloc[:3].sum() * 100.0),
        "top5_pct": float(shares.iloc[:5].sum() * 100.0),
        "hhi": float((shares.pow(2).sum()) * 10000.0),
        "qtd_80_pct": qtd_80,
    }
