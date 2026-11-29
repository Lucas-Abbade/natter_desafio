import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from consultas import (
    Filtros,
    calcular_metricas_concentracao,
    carregar_metadados_filtros,
    consultar_corredores_uf_pais,
    consultar_crescimento_entidades,
    consultar_evolucao_anual,
    consultar_municipios,
    consultar_operacoes_detalhadas,
    consultar_paises,
    consultar_paises_por_ano,
    consultar_sazonalidade,
    consultar_ufs_por_ano,
    criar_engine_postgres,
    rotulo_uf,
)

st.set_page_config(
    page_title="Comércio Exterior Agro — Brasil",
    layout="wide",
    initial_sidebar_state="expanded",
)

CORES_PRODUTO = {
    "Soja": "#2E7D32",
    "Milho": "#F9A825",
    "Algodão": "#1565C0",
}
CORES_FLUXO = {
    "EXP": "#00897B",
    "IMP": "#D84315",
}
ROTULOS_FLUXO = {
    "AMBOS": "Ambos (EXP + IMP)",
    "EXP": "Exportação (EXP)",
    "IMP": "Importação (IMP)",
}
MESES_ABREV = {
    1: "Jan",
    2: "Fev",
    3: "Mar",
    4: "Abr",
    5: "Mai",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Set",
    10: "Out",
    11: "Nov",
    12: "Dez",
}


def fmt_numero_curto(valor: float, prefixo: str = "", sufixo: str = "") -> str:
    sinal = "-" if valor < 0 else ""
    v = abs(float(valor))
    if v >= 1e9:
        txt = f"{v / 1e9:,.2f} bi"
    elif v >= 1e6:
        txt = f"{v / 1e6:,.1f} mi"
    elif v >= 1e3:
        txt = f"{v / 1e3:,.1f} mil"
    else:
        txt = f"{v:,.0f}"
    txt_pt = txt.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}{prefixo}{txt_pt}{sufixo}"


def fmt_usd(valor: float) -> str:
    return fmt_numero_curto(valor, prefixo="US$ ")


def fmt_ton(valor: float) -> str:
    return fmt_numero_curto(valor, sufixo=" t")


def fmt_int(valor: int | float) -> str:
    return f"{int(round(valor)):,}".replace(",", ".")


def fmt_preco(valor: float) -> str:
    txt = f"{valor:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"US$ {txt}/t"


def classificar_hhi(hhi: float) -> str:
    if hhi < 1500:
        return "Baixa (< 1.500)"
    if hhi <= 2500:
        return "Moderada (1.500–2.500)"
    return "Alta (> 2.500)"


@st.cache_resource
def obter_engine():
    return criar_engine_postgres()


@st.cache_data(ttl=600)
def cache_metadados() -> dict:
    return carregar_metadados_filtros(obter_engine())


@st.cache_data(ttl=600)
def cache_evolucao(filtros: Filtros, ambos: bool = False) -> pd.DataFrame:
    return consultar_evolucao_anual(obter_engine(), filtros, forcar_ambos_fluxos=ambos)


@st.cache_data(ttl=600)
def cache_paises(filtros: Filtros) -> pd.DataFrame:
    return consultar_paises(obter_engine(), filtros)


@st.cache_data(ttl=600)
def cache_paises_ano(filtros: Filtros) -> pd.DataFrame:
    return consultar_paises_por_ano(obter_engine(), filtros)


@st.cache_data(ttl=600)
def cache_municipios(filtros: Filtros) -> pd.DataFrame:
    return consultar_municipios(obter_engine(), filtros)


@st.cache_data(ttl=600)
def cache_ufs_ano(filtros: Filtros) -> pd.DataFrame:
    return consultar_ufs_por_ano(obter_engine(), filtros)


@st.cache_data(ttl=600)
def cache_corredores(filtros: Filtros) -> pd.DataFrame:
    return consultar_corredores_uf_pais(obter_engine(), filtros)


@st.cache_data(ttl=600)
def cache_sazonalidade(filtros: Filtros) -> pd.DataFrame:
    return consultar_sazonalidade(obter_engine(), filtros)


@st.cache_data(ttl=600)
def cache_crescimento(
    filtros: Filtros, dimensao: str, ano_base: int, ano_comp: int
) -> pd.DataFrame:
    return consultar_crescimento_entidades(
        obter_engine(), filtros, dimensao, ano_base, ano_comp
    )


@st.cache_data(ttl=600)
def cache_detalhes(
    filtros: Filtros, busca: str, apenas_outliers: bool, limite: int
) -> pd.DataFrame:
    return consultar_operacoes_detalhadas(
        obter_engine(), filtros, busca=busca, apenas_outliers=apenas_outliers, limite=limite
    )


def renderizar_sidebar(meta: dict) -> tuple[Filtros, str, int, bool]:
    ano_min = meta["ano_min"]
    ano_max = meta["ano_max"]
    mes_max_ult = meta["mes_max_ultimo_ano"]
    mapa_paises = dict(meta["paises"])

    with st.sidebar:
        st.header("Filtros Globais")

        ano_ini, ano_fim = st.slider(
            "Período (anos)",
            min_value=ano_min,
            max_value=ano_max,
            value=(ano_min, ano_max),
        )

        modo_ytd = False
        if mes_max_ult < 12:
            modo_ytd = st.toggle(
                f"Comparar mesmo período (Jan–{MESES_ABREV[mes_max_ult]})",
                value=False,
                help=(
                    f"O ano {ano_max} possui dados até {MESES_ABREV[mes_max_ult]}. "
                    f"Ativar restringe todos os anos a Jan–{MESES_ABREV[mes_max_ult]} para comparação anual equivalente."
                ),
            )

        if modo_ytd:
            meses_sel = tuple(range(1, mes_max_ult + 1))
            st.caption(f"Meses ativos (YTD): Jan a {MESES_ABREV[mes_max_ult]}")
        else:
            meses_lista = st.multiselect(
                "Meses",
                options=list(range(1, 13)),
                default=list(range(1, 13)),
                format_func=lambda m: MESES_ABREV[m],
            )
            meses_sel = tuple(sorted(meses_lista))

        produtos_sel = tuple(
            st.multiselect(
                "Produtos (SH4)",
                options=meta["produtos"],
                default=meta["produtos"],
            )
        )

        fluxo_sel = st.radio(
            "Fluxo Comercial",
            options=["EXP", "IMP", "AMBOS"],
            index=0,
            format_func=lambda f: ROTULOS_FLUXO[f],
        )

        metrica_principal = st.radio(
            "Métrica principal nos gráficos",
            options=["vl_fob_usd", "toneladas"],
            format_func=lambda m: "Valor FOB (US$)" if m == "vl_fob_usd" else "Peso Líquido (toneladas)",
            horizontal=True,
        )

        top_n = st.slider("Top N nos rankings", min_value=5, max_value=25, value=10)

        with st.expander("Filtros Geográficos (UF e País)"):
            ufs_sel = tuple(
                st.multiselect(
                    "UF (vazio = todas)",
                    options=meta["ufs"],
                    format_func=rotulo_uf,
                )
            )
            paises_sel = tuple(
                st.multiselect(
                    "País (vazio = todos)",
                    options=[cod for cod, _ in meta["paises"]],
                    format_func=lambda cod: mapa_paises.get(cod, cod),
                )
            )

    filtros = Filtros(
        ano_ini=ano_ini,
        ano_fim=ano_fim,
        meses=meses_sel,
        produtos=produtos_sel,
        fluxo=fluxo_sel,
        ufs=ufs_sel,
        paises=paises_sel,
    )
    return filtros, metrica_principal, top_n, modo_ytd


def renderizar_kpis(
    df_anual: pd.DataFrame,
    df_anual_ambos: pd.DataFrame,
    filtros: Filtros,
    meta: dict,
    modo_ytd: bool,
) -> None:
    total_fob = float(df_anual["vl_fob_usd"].sum())
    total_ton = float(df_anual["toneladas"].sum())
    total_op = int(df_anual["operacoes"].sum())
    preco_medio = (total_fob / total_ton) if total_ton > 0 else 0.0

    exp_fob = float(
        df_anual_ambos.loc[df_anual_ambos["fluxo"] == "EXP", "vl_fob_usd"].sum()
    )
    imp_fob = float(
        df_anual_ambos.loc[df_anual_ambos["fluxo"] == "IMP", "vl_fob_usd"].sum()
    )
    saldo_fob = exp_fob - imp_fob

    por_ano = (
        df_anual.groupby("ano", as_index=False)[["vl_fob_usd", "toneladas"]]
        .sum()
        .sort_values("ano")
    )
    delta_fob_txt = None
    delta_ton_txt = None
    ano_max = meta["ano_max"]
    mes_max_ult = meta["mes_max_ultimo_ano"]
    ultimo_parcial = (
        filtros.ano_fim == ano_max
        and mes_max_ult < 12
        and not modo_ytd
        and any(m > mes_max_ult for m in filtros.meses)
    )

    if len(por_ano) >= 2:
        atual = por_ano.iloc[-1]
        ant = por_ano.iloc[-2]
        suf = " (parcial)" if (ultimo_parcial and int(atual["ano"]) == ano_max) else ""
        if ant["vl_fob_usd"] > 0:
            var_fob = (atual["vl_fob_usd"] / ant["vl_fob_usd"] - 1.0) * 100.0
            delta_fob_txt = f"{var_fob:+.1f}% ({int(atual['ano'])} vs {int(ant['ano'])}){suf}"
        if ant["toneladas"] > 0:
            var_ton = (atual["toneladas"] / ant["toneladas"] - 1.0) * 100.0
            delta_ton_txt = f"{var_ton:+.1f}% ({int(atual['ano'])} vs {int(ant['ano'])}){suf}"

    if ultimo_parcial:
        st.info(
            f"**Nota sobre {ano_max}:** a base atual contém registros até "
            f"**{MESES_ABREV[mes_max_ult]}/{ano_max}**. Para comparar anos sob a mesma janela "
            f"sazonal, ative *Comparar mesmo período (Jan–{MESES_ABREV[mes_max_ult]})* na barra lateral."
        )

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Valor FOB Total", fmt_usd(total_fob), delta=delta_fob_txt)
    c2.metric("Peso Líquido Total", fmt_ton(total_ton), delta=delta_ton_txt)
    c3.metric(
        "Saldo Comercial (EXP − IMP)",
        fmt_usd(saldo_fob),
        delta="Superávit" if saldo_fob >= 0 else "Déficit",
        delta_color="normal" if saldo_fob >= 0 else "inverse",
    )
    c4.metric("Preço Médio Ponderado", fmt_preco(preco_medio))
    c5.metric("Operações Agregadas", fmt_int(total_op))


def aba_visao_geral(df_anual: pd.DataFrame, metrica: str) -> None:
    rotulo_m = "Valor FOB (US$)" if metrica == "vl_fob_usd" else "Peso Líquido (t)"
    df_prod_ano = (
        df_anual.groupby(["ano", "produto"], as_index=False)[
            ["operacoes", "kg_liquido", "toneladas", "vl_fob_usd"]
        ]
        .sum()
        .sort_values(["ano", "produto"])
    )
    df_prod_ano["preco_usd_ton"] = df_prod_ano.apply(
        lambda r: (r["vl_fob_usd"] / r["toneladas"]) if r["toneladas"] > 0 else 0.0,
        axis=1,
    )

    col1, col2 = st.columns(2)
    with col1:
        fig_evol = px.bar(
            df_prod_ano,
            x="ano",
            y=metrica,
            color="produto",
            color_discrete_map=CORES_PRODUTO,
            title=f"Evolução Anual por Produto — {rotulo_m}",
            labels={"ano": "Ano", metrica: rotulo_m, "produto": "Produto"},
        )
        fig_evol.update_xaxes(dtick=1)
        fig_evol.update_layout(legend_orientation="h", legend_y=1.12, margin=dict(t=60, b=30))
        st.plotly_chart(fig_evol)

    with col2:
        ano_tot = df_prod_ano.groupby("ano", as_index=False)[["toneladas", "vl_fob_usd"]].sum()
        fig_pv = make_subplots(specs=[[{"secondary_y": True}]])
        fig_pv.add_trace(
            go.Bar(
                x=ano_tot["ano"],
                y=ano_tot["toneladas"],
                name="Volume Total (t)",
                marker_color="#B0BEC5",
                opacity=0.55,
            ),
            secondary_y=False,
        )
        for prod, df_p in df_prod_ano.groupby("produto"):
            fig_pv.add_trace(
                go.Scatter(
                    x=df_p["ano"],
                    y=df_p["preco_usd_ton"],
                    name=f"Preço {prod} (US$/t)",
                    mode="lines+markers",
                    line=dict(color=CORES_PRODUTO.get(prod, "#333"), width=2.5),
                ),
                secondary_y=True,
            )
        fig_pv.update_layout(
            title="Decomposição Volume Total (t) × Preço Médio Implícito (US$/t)",
            legend_orientation="h",
            legend_y=1.15,
            margin=dict(t=65, b=30),
        )
        fig_pv.update_xaxes(title_text="Ano", dtick=1)
        fig_pv.update_yaxes(title_text="Peso Líquido (t)", secondary_y=False)
        fig_pv.update_yaxes(title_text="Preço Ponderado (US$/t)", secondary_y=True)
        st.plotly_chart(fig_pv)

    col3, col4 = st.columns([1.15, 1])
    with col3:
        tot_ano = df_prod_ano.groupby("ano")[metrica].transform("sum")
        df_mix = df_prod_ano.copy()
        df_mix["participacao_pct"] = (df_mix[metrica] / tot_ano.where(tot_ano > 0, 1.0)) * 100.0
        fig_mix = px.area(
            df_mix,
            x="ano",
            y="participacao_pct",
            color="produto",
            color_discrete_map=CORES_PRODUTO,
            title=f"Evolução do Mix da Pauta Agropecuária (% sobre {rotulo_m})",
            labels={"ano": "Ano", "participacao_pct": "Participação (%)", "produto": "Produto"},
        )
        fig_mix.update_xaxes(dtick=1)
        fig_mix.update_yaxes(range=[0, 100])
        fig_mix.update_layout(legend_orientation="h", legend_y=1.12, margin=dict(t=60, b=30))
        st.plotly_chart(fig_mix)

    with col4:
        st.subheader("Resumo Acumulado por Produto")
        resumo_prod = (
            df_prod_ano.groupby("produto", as_index=False)[
                ["operacoes", "toneladas", "vl_fob_usd"]
            ]
            .sum()
            .sort_values("vl_fob_usd", ascending=False)
        )
        soma_fob = float(resumo_prod["vl_fob_usd"].sum()) or 1.0
        soma_ton = float(resumo_prod["toneladas"].sum()) or 1.0
        resumo_prod["share_fob_pct"] = resumo_prod["vl_fob_usd"] / soma_fob * 100.0
        resumo_prod["share_ton_pct"] = resumo_prod["toneladas"] / soma_ton * 100.0
        resumo_prod["preco_usd_ton"] = resumo_prod.apply(
            lambda r: (r["vl_fob_usd"] / r["toneladas"]) if r["toneladas"] > 0 else 0.0,
            axis=1,
        )
        st.dataframe(
            resumo_prod,
            hide_index=True,
            column_config={
                "produto": st.column_config.TextColumn("Produto"),
                "operacoes": st.column_config.NumberColumn("Operações", format="%d"),
                "toneladas": st.column_config.NumberColumn("Peso Líquido (t)", format="%.1f"),
                "vl_fob_usd": st.column_config.NumberColumn("Valor FOB (US$)", format="$%d"),
                "share_fob_pct": st.column_config.NumberColumn("% FOB", format="%.1f%%"),
                "share_ton_pct": st.column_config.NumberColumn("% Volume", format="%.1f%%"),
                "preco_usd_ton": st.column_config.NumberColumn("Preço Médio (US$/t)", format="$%.1f"),
            },
        )
        st.caption(
            "Observe a diferença entre **% FOB** e **% Volume**: o algodão possui menor peso físico, "
            "porém valor unitário por tonelada muito superior aos grãos."
        )


def aba_exp_vs_imp(df_anual_ambos: pd.DataFrame, metrica: str) -> None:
    st.caption(
        "Esta aba exibe sempre **Exportações (EXP)** e **Importações (IMP)** simultaneamente "
        "para permitir o confronto direto e o cálculo da balança comercial no período filtrado."
    )
    if df_anual_ambos.empty:
        st.warning("Sem dados para comparar Exportações e Importações neste filtro.")
        return

    rotulo_m = "Valor FOB (US$)" if metrica == "vl_fob_usd" else "Peso Líquido (t)"
    escala_log = st.toggle(
        "Usar escala logarítmica no comparativo anual (compensa a assimetria ~80× entre EXP e IMP)",
        value=False,
    )

    df_fluxo_ano = (
        df_anual_ambos.groupby(["ano", "fluxo"], as_index=False)[
            ["operacoes", "toneladas", "vl_fob_usd"]
        ]
        .sum()
        .sort_values(["ano", "fluxo"])
    )

    col1, col2 = st.columns(2)
    with col1:
        fig_comp = px.bar(
            df_fluxo_ano,
            x="ano",
            y=metrica,
            color="fluxo",
            barmode="group",
            log_y=escala_log,
            color_discrete_map=CORES_FLUXO,
            title=f"Exportações vs Importações por Ano — {rotulo_m}",
            labels={"ano": "Ano", metrica: rotulo_m, "fluxo": "Fluxo"},
        )
        fig_comp.update_xaxes(dtick=1)
        fig_comp.update_layout(legend_orientation="h", legend_y=1.12, margin=dict(t=60, b=30))
        st.plotly_chart(fig_comp)

    with col2:
        df_imp_only = df_anual_ambos[df_anual_ambos["fluxo"] == "IMP"]
        if not df_imp_only.empty:
            fig_imp = px.bar(
                df_imp_only,
                x="ano",
                y=metrica,
                color="produto",
                color_discrete_map=CORES_PRODUTO,
                title=f"Zoom nas Importações por Produto — {rotulo_m}",
                labels={"ano": "Ano", metrica: rotulo_m, "produto": "Produto"},
            )
            fig_imp.update_xaxes(dtick=1)
            fig_imp.update_layout(legend_orientation="h", legend_y=1.12, margin=dict(t=60, b=30))
            st.plotly_chart(fig_imp)
        else:
            st.info("Não há operações de importação registradas para o recorte atual.")

    piv_prod = df_anual_ambos.pivot_table(
        index=["ano", "produto"],
        columns="fluxo",
        values="vl_fob_usd",
        aggfunc="sum",
        fill_value=0,
    ).reset_index()
    for col_f in ("EXP", "IMP"):
        if col_f not in piv_prod.columns:
            piv_prod[col_f] = 0
    piv_prod["saldo_usd"] = piv_prod["EXP"] - piv_prod["IMP"]

    col3, col4 = st.columns([1.1, 1])
    with col3:
        fig_saldo = px.bar(
            piv_prod,
            x="ano",
            y="saldo_usd",
            color="produto",
            color_discrete_map=CORES_PRODUTO,
            title="Saldo Comercial Anual (EXP − IMP em US$ FOB) por Produto",
            labels={"ano": "Ano", "saldo_usd": "Saldo FOB (US$)", "produto": "Produto"},
        )
        fig_saldo.add_hline(y=0, line_dash="dash", line_color="#555")
        fig_saldo.update_xaxes(dtick=1)
        fig_saldo.update_layout(legend_orientation="h", legend_y=1.12, margin=dict(t=60, b=30))
        st.plotly_chart(fig_saldo)

    with col4:
        st.subheader("Balança Comercial por Produto")
        tab_comp = df_anual_ambos.pivot_table(
            index="produto",
            columns="fluxo",
            values=["vl_fob_usd", "toneladas"],
            aggfunc="sum",
            fill_value=0.0,
        )
        linhas = []
        for prod in tab_comp.index:
            exp_v = float(tab_comp.loc[prod, ("vl_fob_usd", "EXP")]) if ("vl_fob_usd", "EXP") in tab_comp.columns else 0.0
            imp_v = float(tab_comp.loc[prod, ("vl_fob_usd", "IMP")]) if ("vl_fob_usd", "IMP") in tab_comp.columns else 0.0
            exp_t = float(tab_comp.loc[prod, ("toneladas", "EXP")]) if ("toneladas", "EXP") in tab_comp.columns else 0.0
            imp_t = float(tab_comp.loc[prod, ("toneladas", "IMP")]) if ("toneladas", "IMP") in tab_comp.columns else 0.0
            linhas.append(
                {
                    "produto": prod,
                    "exp_usd": exp_v,
                    "imp_usd": imp_v,
                    "saldo_usd": exp_v - imp_v,
                    "razao_exp_imp": (exp_v / imp_v) if imp_v > 0 else None,
                    "preco_exp": (exp_v / exp_t) if exp_t > 0 else 0.0,
                    "preco_imp": (imp_v / imp_t) if imp_t > 0 else 0.0,
                }
            )
        df_bal = pd.DataFrame(linhas).sort_values("saldo_usd", ascending=False)
        st.dataframe(
            df_bal,
            hide_index=True,
            column_config={
                "produto": st.column_config.TextColumn("Produto"),
                "exp_usd": st.column_config.NumberColumn("Exportações (US$)", format="$%d"),
                "imp_usd": st.column_config.NumberColumn("Importações (US$)", format="$%d"),
                "saldo_usd": st.column_config.NumberColumn("Saldo (US$)", format="$%d"),
                "razao_exp_imp": st.column_config.NumberColumn("Razão EXP/IMP (×)", format="%.1f×"),
                "preco_exp": st.column_config.NumberColumn("US$/t EXP", format="$%.1f"),
                "preco_imp": st.column_config.NumberColumn("US$/t IMP", format="$%.1f"),
            },
        )


def aba_paises(filtros: Filtros, metrica: str, top_n: int) -> None:
    df_paises_raw = cache_paises(filtros)
    if df_paises_raw.empty:
        st.warning("Nenhum país encontrado para os filtros selecionados.")
        return

    rotulo_m = "Valor FOB (US$)" if metrica == "vl_fob_usd" else "Peso Líquido (t)"
    df_pais = (
        df_paises_raw.groupby(["co_pais", "co_pais_isoa3", "no_pais"], as_index=False)[
            ["operacoes", "toneladas", "vl_fob_usd"]
        ]
        .sum()
        .sort_values(metrica, ascending=False)
    )
    total_m = float(df_pais[metrica].sum()) or 1.0
    df_pais["share_pct"] = df_pais[metrica] / total_m * 100.0
    df_pais["preco_usd_ton"] = df_pais.apply(
        lambda r: (r["vl_fob_usd"] / r["toneladas"]) if r["toneladas"] > 0 else 0.0,
        axis=1,
    )

    fig_mapa = px.choropleth(
        df_pais,
        locations="co_pais_isoa3",
        locationmode="ISO-3",
        color=metrica,
        hover_name="no_pais",
        hover_data={
            "co_pais_isoa3": False,
            "vl_fob_usd": ":$,.0f",
            "toneladas": ":,.1f",
            "preco_usd_ton": ":$,.1f",
            "share_pct": ":.2f",
        },
        color_continuous_scale="YlGnBu",
        projection="natural earth",
        title=f"Distribuição Geográfica Global — {rotulo_m}",
        labels={
            metrica: rotulo_m,
            "vl_fob_usd": "Valor FOB (US$)",
            "toneladas": "Peso (t)",
            "preco_usd_ton": "Preço Médio (US$/t)",
            "share_pct": "Participação (%)",
        },
    )
    fig_mapa.update_layout(margin=dict(t=50, b=10, l=0, r=0), height=430)
    st.plotly_chart(fig_mapa)

    col1, col2 = st.columns(2)
    with col1:
        top_df = df_pais.head(top_n).sort_values(metrica, ascending=True)
        fig_top = px.bar(
            top_df,
            x=metrica,
            y="no_pais",
            orientation="h",
            text=top_df["share_pct"].map(lambda v: f"{v:.1f}%"),
            title=f"Top {top_n} Países — {rotulo_m}",
            labels={metrica: rotulo_m, "no_pais": "País"},
            color_discrete_sequence=["#1E88E5"],
        )
        fig_top.update_traces(textposition="outside", cliponaxis=False)
        fig_top.update_layout(margin=dict(t=55, b=30, r=50))
        st.plotly_chart(fig_top)

    with col2:
        df_pais_ano = cache_paises_ano(filtros)
        top5_nomes = df_pais.head(5)["no_pais"].tolist()
        df_top5_ano = df_pais_ano[df_pais_ano["no_pais"].isin(top5_nomes)]
        fig_evol_p = px.line(
            df_top5_ano,
            x="ano",
            y=metrica,
            color="no_pais",
            markers=True,
            title=f"Evolução Anual dos Top 5 Países — {rotulo_m}",
            labels={"ano": "Ano", metrica: rotulo_m, "no_pais": "País"},
        )
        fig_evol_p.update_xaxes(dtick=1)
        fig_evol_p.update_layout(legend_orientation="h", legend_y=1.15, margin=dict(t=65, b=30))
        st.plotly_chart(fig_evol_p)

    st.divider()
    st.subheader("Concentração de Mercado e Dependência Comercial (Países)")
    conc = calcular_metricas_concentracao(df_pais[metrica])
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Participação Top 1 País", f"{conc['top1_pct']:.1f}%")
    k2.metric("Participação Top 3 Países", f"{conc['top3_pct']:.1f}%")
    k3.metric("Índice HHI (Países)", f"{conc['hhi']:,.0f}".replace(",", "."), delta=classificar_hhi(conc["hhi"]), delta_color="off")
    k4.metric("Países p/ 80% do Total (Pareto)", f"{conc['qtd_80_pct']} de {len(df_pais)}")

    c_par, c_hhi = st.columns(2)
    with c_par:
        df_pareto = df_pais.head(20).copy()
        df_pareto["acumulado_pct"] = (df_pareto[metrica].cumsum() / total_m) * 100.0
        fig_par = make_subplots(specs=[[{"secondary_y": True}]])
        fig_par.add_trace(
            go.Bar(x=df_pareto["no_pais"], y=df_pareto[metrica], name=rotulo_m, marker_color="#43A047"),
            secondary_y=False,
        )
        fig_par.add_trace(
            go.Scatter(
                x=df_pareto["no_pais"],
                y=df_pareto["acumulado_pct"],
                name="% Acumulado",
                mode="lines+markers",
                line=dict(color="#E53935", width=2.5),
            ),
            secondary_y=True,
        )
        fig_par.add_hline(y=80, line_dash="dot", line_color="#E53935", secondary_y=True)
        fig_par.update_yaxes(range=[0, 105], title_text="% Acumulado", secondary_y=True)
        fig_par.update_yaxes(title_text=rotulo_m, secondary_y=False)
        fig_par.update_layout(
            title="Curva de Pareto — Top 20 Países (Linha de 80%)",
            legend_orientation="h",
            legend_y=1.14,
            margin=dict(t=60, b=40),
        )
        st.plotly_chart(fig_par)

    with c_hhi:
        linhas_conc_ano = []
        for ano, grp in df_pais_ano.groupby("ano"):
            m_ano = calcular_metricas_concentracao(grp[metrica])
            linhas_conc_ano.append(
                {"ano": int(ano), "top3_pct": m_ano["top3_pct"], "hhi": m_ano["hhi"]}
            )
        df_conc_ano = pd.DataFrame(linhas_conc_ano).sort_values("ano")
        fig_hhi = make_subplots(specs=[[{"secondary_y": True}]])
        fig_hhi.add_trace(
            go.Scatter(
                x=df_conc_ano["ano"],
                y=df_conc_ano["top3_pct"],
                name="Share Top 3 (%)",
                mode="lines+markers",
                line=dict(color="#1E88E5", width=2.5),
            ),
            secondary_y=False,
        )
        fig_hhi.add_trace(
            go.Scatter(
                x=df_conc_ano["ano"],
                y=df_conc_ano["hhi"],
                name="Índice HHI",
                mode="lines+markers",
                line=dict(color="#FB8C00", width=2, dash="dot"),
            ),
            secondary_y=True,
        )
        fig_hhi.update_xaxes(dtick=1, title_text="Ano")
        fig_hhi.update_yaxes(title_text="Top 3 Países (%)", secondary_y=False)
        fig_hhi.update_yaxes(title_text="HHI (0–10.000)", secondary_y=True)
        fig_hhi.update_layout(
            title="Evolução da Concentração Geográfica por Ano",
            legend_orientation="h",
            legend_y=1.14,
            margin=dict(t=60, b=40),
        )
        st.plotly_chart(fig_hhi)


def aba_municipios_ufs(filtros: Filtros, metrica: str, top_n: int) -> None:
    df_mun = cache_municipios(filtros)
    if df_mun.empty:
        st.warning("Nenhum município encontrado para os filtros selecionados.")
        return

    rotulo_m = "Valor FOB (US$)" if metrica == "vl_fob_usd" else "Peso Líquido (t)"
    df_mun = df_mun.sort_values(metrica, ascending=False).copy()
    total_m = float(df_mun[metrica].sum()) or 1.0
    df_mun["share_pct"] = df_mun[metrica] / total_m * 100.0

    df_uf = (
        df_mun.groupby(["sg_uf", "uf_rotulo"], as_index=False)[
            ["operacoes", "toneladas", "vl_fob_usd"]
        ]
        .sum()
        .sort_values(metrica, ascending=False)
    )
    df_uf["share_pct"] = df_uf[metrica] / total_m * 100.0

    conc_mun = calcular_metricas_concentracao(df_mun[metrica])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Municípios Ativos", fmt_int(len(df_mun)))
    m2.metric("Participação Top 5 Municípios", f"{conc_mun['top5_pct']:.1f}%")
    m3.metric("Municípios p/ 80% do Total", f"{conc_mun['qtd_80_pct']} de {len(df_mun)}")
    m4.metric("Índice HHI Municipal", f"{conc_mun['hhi']:,.0f}".replace(",", "."), delta=classificar_hhi(conc_mun["hhi"]), delta_color="off")

    col1, col2 = st.columns(2)
    with col1:
        top_m = df_mun.head(top_n).sort_values(metrica, ascending=True)
        fig_mun = px.bar(
            top_m,
            x=metrica,
            y="mun_uf",
            orientation="h",
            text=top_m["share_pct"].map(lambda v: f"{v:.1f}%"),
            title=f"Top {top_n} Municípios — {rotulo_m}",
            labels={metrica: rotulo_m, "mun_uf": "Município - UF"},
            color_discrete_sequence=["#2E7D32"],
        )
        fig_mun.update_traces(textposition="outside", cliponaxis=False)
        fig_mun.update_layout(margin=dict(t=55, b=30, r=50))
        st.plotly_chart(fig_mun)

    with col2:
        top_u = df_uf.head(top_n).sort_values(metrica, ascending=True)
        fig_uf = px.bar(
            top_u,
            x=metrica,
            y="uf_rotulo",
            orientation="h",
            text=top_u["share_pct"].map(lambda v: f"{v:.1f}%"),
            title=f"Top {min(top_n, len(df_uf))} Estados (UF) — {rotulo_m}",
            labels={metrica: rotulo_m, "uf_rotulo": "UF"},
            color_discrete_sequence=["#558B2F"],
        )
        fig_uf.update_traces(textposition="outside", cliponaxis=False)
        fig_uf.update_layout(margin=dict(t=55, b=30, r=50))
        st.plotly_chart(fig_uf)

    col3, col4 = st.columns(2)
    with col3:
        df_tree = df_mun[df_mun[metrica] > 0].head(150).copy()
        if not df_tree.empty:
            fig_tree = px.treemap(
                df_tree,
                path=["uf_rotulo", "no_mun"],
                values=metrica,
                color="preco_usd_ton",
                color_continuous_scale="Viridis",
                title=f"Hierarquia UF → Município (Top 150 por {rotulo_m}, cor = US$/t)",
                labels={metrica: rotulo_m, "preco_usd_ton": "US$/t"},
            )
            fig_tree.update_layout(margin=dict(t=50, b=10, l=10, r=10))
            st.plotly_chart(fig_tree)

    with col4:
        df_ufs_ano = cache_ufs_ano(filtros)
        top7_ufs = df_uf.head(7)["uf_rotulo"].tolist()
        df_ufs_top = df_ufs_ano[df_ufs_ano["uf_rotulo"].isin(top7_ufs)]
        fig_uf_evol = px.line(
            df_ufs_top,
            x="ano",
            y=metrica,
            color="uf_rotulo",
            markers=True,
            title=f"Fronteira Agrícola: Evolução das Top 7 UFs — {rotulo_m}",
            labels={"ano": "Ano", metrica: rotulo_m, "uf_rotulo": "UF"},
        )
        fig_uf_evol.update_xaxes(dtick=1)
        fig_uf_evol.update_layout(legend_orientation="h", legend_y=1.15, margin=dict(t=65, b=30))
        st.plotly_chart(fig_uf_evol)

    df_corr = cache_corredores(filtros)
    if not df_corr.empty:
        ufs_c = df_uf.head(10)["uf_rotulo"].tolist()
        paises_c = (
            df_corr.groupby("no_pais", as_index=False)[metrica]
            .sum()
            .sort_values(metrica, ascending=False)
            .head(10)["no_pais"]
            .tolist()
        )
        sub_c = df_corr[
            df_corr["uf_rotulo"].isin(ufs_c) & df_corr["no_pais"].isin(paises_c)
        ]
        if not sub_c.empty:
            matriz = sub_c.pivot_table(
                index="uf_rotulo",
                columns="no_pais",
                values=metrica,
                aggfunc="sum",
                fill_value=0.0,
            )
            matriz = matriz.reindex(index=[u for u in ufs_c if u in matriz.index])
            matriz = matriz.reindex(columns=[p for p in paises_c if p in matriz.columns])
            fig_corr = px.imshow(
                matriz,
                aspect="auto",
                color_continuous_scale="Greens",
                title=f"Corredores Comerciais: Top 10 UFs × Top 10 Países — {rotulo_m}",
                labels={"x": "País Parceiro", "y": "UF", "color": rotulo_m},
            )
            fig_corr.update_layout(margin=dict(t=55, b=30))
            st.plotly_chart(fig_corr)


def aba_sazonalidade_crescimento_detalhe(
    filtros: Filtros, meta: dict, metrica: str, modo_ytd: bool
) -> None:
    rotulo_m = "Valor FOB (US$)" if metrica == "vl_fob_usd" else "Peso Líquido (t)"
    df_saz = cache_sazonalidade(filtros)

    st.subheader("1. Sazonalidade Mensal e Calendário de Safra")
    if not df_saz.empty:
        col1, col2 = st.columns(2)
        with col1:
            piv_hm = df_saz.pivot_table(
                index="ano",
                columns="mes",
                values=metrica,
                aggfunc="sum",
                fill_value=0.0,
            ).sort_index(ascending=False)
            piv_hm.columns = [MESES_ABREV.get(int(c), str(c)) for c in piv_hm.columns]
            fig_hm = px.imshow(
                piv_hm,
                aspect="auto",
                color_continuous_scale="YlOrBr",
                title=f"Mapa de Calor Sazonal (Ano × Mês) — {rotulo_m}",
                labels={"x": "Mês", "y": "Ano", "color": rotulo_m},
            )
            fig_hm.update_yaxes(dtick=1)
            fig_hm.update_layout(margin=dict(t=55, b=25))
            st.plotly_chart(fig_hm)

        with col2:
            df_mes_prod = (
                df_saz.groupby(["produto", "mes"], as_index=False)[metrica]
                .mean()
                .sort_values(["produto", "mes"])
            )
            tot_p = df_mes_prod.groupby("produto")[metrica].transform("sum")
            df_mes_prod["share_mensal_pct"] = (
                df_mes_prod[metrica] / tot_p.where(tot_p > 0, 1.0)
            ) * 100.0
            df_mes_prod["mes_nome"] = df_mes_prod["mes"].map(MESES_ABREV)
            fig_saz_p = px.line(
                df_mes_prod,
                x="mes_nome",
                y="share_mensal_pct",
                color="produto",
                color_discrete_map=CORES_PRODUTO,
                markers=True,
                category_orders={"mes_nome": [MESES_ABREV[m] for m in range(1, 13)]},
                title="Perfil Sazonal Médio por Cultura (% da Média Anual em cada Mês)",
                labels={
                    "mes_nome": "Mês",
                    "share_mensal_pct": "% do Ano no Mês",
                    "produto": "Produto",
                },
            )
            fig_saz_p.update_layout(legend_orientation="h", legend_y=1.14, margin=dict(t=60, b=25))
            st.plotly_chart(fig_saz_p)

    st.divider()
    st.subheader("2. Dinâmica de Crescimento e Mercados Emergentes (CAGR)")
    anos_disp = list(range(filtros.ano_ini, filtros.ano_fim + 1))
    if len(anos_disp) < 2:
        st.info("Selecione um intervalo de pelo menos 2 anos na barra lateral para calcular CAGR.")
    else:
        ano_max_db = meta["ano_max"]
        mes_max_ult = meta["mes_max_ultimo_ano"]
        # Evita comparar ano cheio com o ano atual incompleto por padrão quando YTD está desligado.
        ano_comp_padrao = (
            filtros.ano_fim - 1
            if (
                filtros.ano_fim == ano_max_db
                and mes_max_ult < 12
                and not modo_ytd
                and (filtros.ano_fim - 1) >= filtros.ano_ini
            )
            else filtros.ano_fim
        )
        gc1, gc2, gc3, gc4 = st.columns(4)
        dim_cagr = gc1.selectbox(
            "Dimensão",
            options=["pais", "municipio", "uf"],
            format_func=lambda d: {"pais": "Países", "municipio": "Municípios", "uf": "Estados (UF)"}[d],
        )
        ano_b = gc2.selectbox("Ano Base", options=anos_disp[:-1], index=0)
        opcoes_comp = [a for a in anos_disp if a > ano_b]
        idx_comp = opcoes_comp.index(ano_comp_padrao) if ano_comp_padrao in opcoes_comp else len(opcoes_comp) - 1
        ano_c = gc3.selectbox("Ano Final", options=opcoes_comp, index=idx_comp)
        min_base_mi = gc4.number_input(
            "FOB mínimo no Ano Base (US$ mi)",
            min_value=0.0,
            max_value=500.0,
            value=1.0,
            step=1.0,
        )

        df_cagr = cache_crescimento(filtros, dim_cagr, int(ano_b), int(ano_c))
        df_cagr_f = df_cagr[df_cagr["fob_base"] >= (min_base_mi * 1e6)].copy()
        if df_cagr_f.empty:
            st.info("Nenhuma entidade atingiu o piso mínimo de valor FOB no ano base selecionado.")
        else:
            cc1, cc2 = st.columns([1, 1.15])
            with cc1:
                top_ganho = df_cagr_f.sort_values("delta_fob", ascending=False).head(10).sort_values("delta_fob", ascending=True)
                fig_ganho = px.bar(
                    top_ganho,
                    x="delta_fob",
                    y="entidade",
                    orientation="h",
                    title=f"Top 10 Maiores Expansões Absolutas em US$ FOB ({ano_b} → {ano_c})",
                    labels={"delta_fob": "Ganho Líquido FOB (US$)", "entidade": ""},
                    color_discrete_sequence=["#00897B"],
                )
                fig_ganho.update_layout(margin=dict(t=55, b=25))
                st.plotly_chart(fig_ganho)

            with cc2:
                df_cagr_ord = df_cagr_f.dropna(subset=["cagr_pct"]).sort_values("cagr_pct", ascending=False).head(25)
                st.dataframe(
                    df_cagr_ord[["entidade", "fob_base", "fob_comp", "delta_fob", "cagr_pct"]],
                    hide_index=True,
                    column_config={
                        "entidade": st.column_config.TextColumn("Entidade"),
                        "fob_base": st.column_config.NumberColumn(f"FOB {ano_b} (US$)", format="$%d"),
                        "fob_comp": st.column_config.NumberColumn(f"FOB {ano_c} (US$)", format="$%d"),
                        "delta_fob": st.column_config.NumberColumn("Variação (US$)", format="$%d"),
                        "cagr_pct": st.column_config.NumberColumn("CAGR (% a.a.)", format="%.1f%%"),
                    },
                )

    st.divider()
    st.subheader("3. Explorador de Operações, Detecção de Outliers e Exportação CSV")
    ec1, ec2, ec3 = st.columns([2, 1.4, 1])
    busca_txt = ec1.text_input("Buscar por Município, UF ou País", placeholder="Ex.: Sorriso, China, PR...")
    so_outliers = ec2.toggle(
        "Apenas outliers de preço unitário",
        value=False,
        help="Filtra operações com US$/t acima de 3× ou abaixo de 1/3 do preço médio ponderado do respectivo produto e fluxo (ex.: sementes certificadas ou amostras).",
    )
    limite_linhas = ec3.selectbox("Limite de registros", options=[500, 1000, 5000], index=1)

    df_det = cache_detalhes(filtros, busca_txt, so_outliers, int(limite_linhas))
    if df_det.empty:
        st.info("Nenhuma operação detalhada encontrada com esses critérios.")
    else:
        st.dataframe(
            df_det,
            hide_index=True,
            column_config={
                "data_ref": st.column_config.DateColumn("Data Ref."),
                "ano": st.column_config.NumberColumn("Ano", format="%d"),
                "mes": st.column_config.NumberColumn("Mês", format="%d"),
                "fluxo": st.column_config.TextColumn("Fluxo"),
                "produto": st.column_config.TextColumn("Produto"),
                "co_sh4": st.column_config.TextColumn("SH4"),
                "sg_uf": st.column_config.TextColumn("UF"),
                "no_mun": st.column_config.TextColumn("Município"),
                "no_pais": st.column_config.TextColumn("País"),
                "kg_liquido": st.column_config.NumberColumn("Peso Líquido (kg)", format="%d"),
                "toneladas": st.column_config.NumberColumn("Toneladas", format="%.3f"),
                "vl_fob_usd": st.column_config.NumberColumn("Valor FOB (US$)", format="$%d"),
                "preco_usd_ton": st.column_config.NumberColumn("Preço Unit. (US$/t)", format="$%.2f"),
                "mediana_preco": st.column_config.NumberColumn("Preço Ref. Produto (US$/t)", format="$%.2f"),
            },
        )
        csv_bytes = df_det.to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label=f"Baixar {len(df_det)} registros em CSV",
            data=csv_bytes,
            file_name="operacoes_comex_agro.csv",
            mime="text/csv",
        )


def main() -> None:
    st.title("Painel de Comércio Exterior do Agronegócio Brasileiro")
    st.caption(
        "Exploração interativa das operações tratadas no PostgreSQL (MDIC/Comex Stat — Soja, Milho e Algodão)."
    )

    try:
        meta = cache_metadados()
    except Exception as exc:
        st.error(f"Não foi possível conectar ao PostgreSQL: {exc}")
        st.stop()
        return

    filtros, metrica_principal, top_n, modo_ytd = renderizar_sidebar(meta)

    df_anual = cache_evolucao(filtros, ambos=False)
    df_anual_ambos = cache_evolucao(filtros, ambos=True)

    if df_anual.empty and df_anual_ambos.empty:
        st.warning(
            "Nenhuma operação encontrada para os filtros atuais. Ajuste o período, os meses ou os produtos na barra lateral."
        )
        st.stop()
        return

    renderizar_kpis(df_anual, df_anual_ambos, filtros, meta, modo_ytd)

    abas = st.tabs(
        [
            "Visão Geral & Evolução",
            "Exportação × Importação",
            "Países & Geografia",
            "Estados & Municípios",
            "Sazonalidade, Crescimento & Explorador",
        ]
    )

    with abas[0]:
        if df_anual.empty:
            st.info("Sem registros para o fluxo selecionado nesta visão.")
        else:
            aba_visao_geral(df_anual, metrica_principal)

    with abas[1]:
        aba_exp_vs_imp(df_anual_ambos, metrica_principal)

    with abas[2]:
        aba_paises(filtros, metrica_principal, top_n)

    with abas[3]:
        aba_municipios_ufs(filtros, metrica_principal, top_n)

    with abas[4]:
        aba_sazonalidade_crescimento_detalhe(filtros, meta, metrica_principal, modo_ytd)


if __name__ == "__main__":
    main()
