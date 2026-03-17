"""
04_cargos_criticos.py
=====================
Clasifica los cargos (funciones) de la empresa en Críticos / No Críticos.

Índice de criticidad compuesto (4 dimensiones, suman 1.0):

  1. Tasa histórica de salida voluntaria         (peso 0.30)
     Probabilidad histórica de que el cargo quede vacante.

  2. Volatilidad del equipo                      (peso 0.15)
     Antigüedad promedio baja → equipos jóvenes son más inestables.

  3. Índice de reemplazabilidad                  (peso 0.45)
     Qué tan difícil es cubrir el puesto RAPIDAMENTE si alguien se va.
     Sub-índice (0 = fácil reemplazar, 1 = muy difícil):
       · Cobertura interna (55%): ¿hay personas en el mismo cargo con
         suficiente antigüedad para cubrir la vacante de inmediato?
         - headcount_actual <= 1 → nadie puede cubrir → riesgo = 1.0
         - headcount > 1 pero todos juniors → riesgo = pct_equipo_junior
       · Escasez externa (45%): si tampoco hay perfil en el mercado,
         contratar tampoco es rápido.
         - combina experiencia_requerida_anios y demanda_mercado

  4. Demanda laboral externa                     (peso 0.10)
     Cuántas empresas compiten por el mismo perfil → presión de fuga.
"""

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import warnings

warnings.filterwarnings("ignore")

from config import (
    ARCHIVO_PROCESADOS, ARCHIVO_CARGOS, ARCHIVO_MERCADO_LAB, ARCHIVO_PLOT_CARGOS,
    COL_FUNCION, COL_ID_EMPLEADO, COL_ANTIGUEDAD,
    TARGET, TARGET_MODELO,
    PESO_TASA_SALIDA, PESO_VOLATILIDAD_EQUIPO,
    PESO_REEMPLAZABILIDAD, PESO_DEMANDA_MERCADO,
    UMBRAL_ANTIGUEDAD_SUCESOR,
    PERCENTIL_CRITICO, PERCENTIL_MEDIA_CRITICIDAD,
)
from utils_cargos import cargar_descripcion_cargos, enriquecer_funciones


# =============================================================================
# FUNCIONES DE ANÁLISIS
# =============================================================================

def calcular_tasa_salida_por_funcion(df_hist: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula la tasa histórica de salida voluntaria por función.
    Usa salio_voluntario si está disponible (más preciso); si no, usa TARGET.
    Solo usa datos históricos (excluye el último período donde TARGET es ambiguo).
    """
    # Usar target mejorado si existe (excluye despidos, jubilaciones, etc.)
    col_salida = TARGET_MODELO if TARGET_MODELO in df_hist.columns else TARGET

    # Para calcular tasa, excluir registros marcados para exclusión
    if "excluir_training" in df_hist.columns:
        df_para_tasa = df_hist[df_hist["excluir_training"] == 0].copy()
    else:
        df_para_tasa = df_hist.copy()

    grp = df_para_tasa.groupby(COL_FUNCION).agg(
        total_registros=(col_salida, "count"),
        total_salidas   =(col_salida, "sum"),
    ).reset_index()

    grp["tasa_salida"] = grp["total_salidas"] / grp["total_registros"].clip(lower=1)
    return grp


def calcular_antiguedad_equipo(df_hist: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula la antigüedad promedio y mediana del equipo por función,
    usando todos los registros históricos disponibles.
    """
    grp = df_hist.groupby(COL_FUNCION).agg(
        antiguedad_promedio=("antiguedad_anios", "mean"),
        antiguedad_mediana =("antiguedad_anios", "median"),
    ).reset_index()
    return grp


def calcular_headcount(df_full: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula el headcount actual (último período) y el headcount máximo histórico
    por función.
    """
    ultimo_periodo = df_full["periodo"].max()

    # Headcount en el período más reciente
    df_ultimo = df_full[df_full["periodo"] == ultimo_periodo]
    hc_actual = df_ultimo.groupby(COL_FUNCION).agg(
        headcount_actual=(COL_ID_EMPLEADO, "nunique"),
    ).reset_index()

    # Headcount máximo histórico (pico de dotación)
    hc_historico = df_full.groupby([COL_FUNCION, "periodo"]).agg(
        n=(COL_ID_EMPLEADO, "nunique")
    ).reset_index()
    hc_max = hc_historico.groupby(COL_FUNCION)["n"].max().reset_index()
    hc_max.columns = [COL_FUNCION, "headcount_maximo_historico"]

    # Empleados únicos que alguna vez ocuparon el cargo
    hc_unicos = df_full.groupby(COL_FUNCION).agg(
        empleados_unicos_historicos=(COL_ID_EMPLEADO, "nunique"),
    ).reset_index()

    df_hc = hc_actual.merge(hc_max,    on=COL_FUNCION, how="left")
    df_hc = df_hc.merge(hc_unicos, on=COL_FUNCION, how="left")
    return df_hc


def calcular_reemplazabilidad_interna(df_full: pd.DataFrame) -> pd.DataFrame:
    """
    Analiza el equipo activo en el último período para determinar
    qué tan fácil es reemplazar internamente a alguien que se va.

    Para cada función calcula:
      n_potenciales_sucesores : personas con >= UMBRAL_ANTIGUEDAD_SUCESOR años
                                (tienen experiencia suficiente para cubrir la vacante)
      pct_equipo_junior       : % del equipo activo por debajo del umbral
                                (no están listos para cubrir)
      tiene_sucesor_interno   : 1 si headcount >= 2 y al menos 1 es sucesor viable

    Nota: se evalúa sobre el ÚLTIMO período (equipo activo hoy), no el histórico.
    """
    ultimo = df_full["periodo"].max()
    df_act = df_full[df_full["periodo"] == ultimo].copy()

    def metricas_por_funcion(g):
        n = len(g)
        n_suc = int((g["antiguedad_anios"] >= UMBRAL_ANTIGUEDAD_SUCESOR).sum())
        pct_junior = round(1 - n_suc / max(n, 1), 4)
        return pd.Series({
            "n_potenciales_sucesores": n_suc,
            "pct_equipo_junior":       pct_junior,
            # Sucesor viable: hay al menos 2 personas Y al menos 1 es senior
            "tiene_sucesor_interno":   int(n >= 2 and n_suc >= 1),
        })

    df_rep = (
        df_act.groupby(COL_FUNCION)
        .apply(metricas_por_funcion)
        .reset_index()
    )
    return df_rep


def normalizar_columna(serie: pd.Series) -> pd.Series:
    """Normaliza una serie numérica al rango [0, 1] usando min-max scaling."""
    rango = serie.max() - serie.min()
    if rango == 0:
        return pd.Series(np.zeros(len(serie)), index=serie.index)
    return (serie - serie.min()) / rango


def agregar_demanda_mercado(df_cargos: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega el índice de demanda laboral externa desde mercado_laboral.csv.
    Join por 'familia_cargo' (previamente asignada por enriquecer_con_descripcion).
    Si no existe el archivo o la familia, usa 0.5 (valor neutral).
    """
    if not ARCHIVO_MERCADO_LAB.exists():
        print(f"  Advertencia: {ARCHIVO_MERCADO_LAB.name} no encontrado. "
              "demanda_mercado = 0.5")
        df_cargos["demanda_mercado"] = 0.5
        return df_cargos

    df_mkt = pd.read_csv(ARCHIVO_MERCADO_LAB)
    lookup  = df_mkt.set_index("familia_cargo")["indice_demanda"].to_dict()
    default = lookup.get("Otro", 0.5)

    df_cargos["demanda_mercado"] = (
        df_cargos.get("familia_cargo", pd.Series("Otro", index=df_cargos.index))
        .map(lookup)
        .fillna(default)
        .astype(float)
    )
    print(f"  demanda_mercado: rango [{df_cargos['demanda_mercado'].min():.2f}, "
          f"{df_cargos['demanda_mercado'].max():.2f}]")
    return df_cargos


def enriquecer_con_descripcion(df_cargos: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega al DataFrame de cargos los datos de Descripcion_cargos.xlsx:
      - experiencia_requerida_anios : años de experiencia del cargo
      - familia_cargo               : familia del cargo (TI, Legal, Eléctrico, etc.)
    """
    df_desc = cargar_descripcion_cargos()

    if df_desc.empty:
        df_cargos["experiencia_requerida_anios"] = 3
        df_cargos["familia_cargo"]               = "Otro"
        return df_cargos

    df_enriq = enriquecer_funciones(df_cargos[COL_FUNCION], df_desc)
    df_cargos["experiencia_requerida_anios"] = df_enriq["experiencia_anios"].values
    df_cargos["familia_cargo"]               = df_enriq["familia_cargo"].values

    n_match = (df_enriq["match_tipo"] != "sin_match").sum()
    print(f"  Cargos con match en Descripcion_cargos: {n_match:,} "
          f"de {len(df_cargos):,} ({100*n_match/len(df_cargos):.1f}%)")

    return df_cargos


def calcular_indice_criticidad(df_cargos: pd.DataFrame) -> pd.DataFrame:
    """
    Calcula el índice de criticidad compuesto (0-1) para cada cargo.

    Fórmula:
      indice = PESO_TASA_SALIDA        * tasa_salida_norm
             + PESO_VOLATILIDAD_EQUIPO * (1 - antiguedad_norm)
             + PESO_REEMPLAZABILIDAD   * indice_reemplazabilidad
             + PESO_DEMANDA_MERCADO    * demanda_mercado_norm

    indice_reemplazabilidad (sub-índice 0-1):
      = 0.55 * riesgo_cobertura_interna  (¿hay alguien que pueda cubrir?)
      + 0.45 * riesgo_escasez_externa    (¿es difícil contratar externamente?)

    riesgo_cobertura_interna:
      - headcount_actual <= 1  → 1.0 (nadie puede cubrir si sale el único)
      - headcount_actual >= 2  → pct_equipo_junior (% que son demasiado juniors)

    riesgo_escasez_externa:
      - 0.60 * experiencia_requerida_norm  (más años → más difícil contratar)
      + 0.40 * demanda_mercado_norm        (más demanda → más competencia al contratar)
    """
    # ── Componentes base ─────────────────────────────────────────────────────
    df_cargos["tasa_salida_norm"]  = normalizar_columna(df_cargos["tasa_salida"])
    df_cargos["antiguedad_norm"]   = normalizar_columna(df_cargos["antiguedad_promedio"])
    df_cargos["demanda_mercado_norm"] = normalizar_columna(
        df_cargos["demanda_mercado"].fillna(0.5)
    )

    # ── Sub-índice de reemplazabilidad ────────────────────────────────────────

    # Riesgo de cobertura interna: ¿hay alguien que pueda cubrir de inmediato?
    sin_cobertura = df_cargos["headcount_actual"].fillna(0) <= 1
    riesgo_interno = np.where(
        sin_cobertura,
        1.0,                                           # nadie puede cubrir
        df_cargos["pct_equipo_junior"].fillna(1.0),    # % sin experiencia suficiente
    )

    # Riesgo de escasez externa: ¿es difícil contratar el perfil en el mercado?
    exp_norm = normalizar_columna(
        df_cargos["experiencia_requerida_anios"].fillna(3)
    )
    riesgo_externo = 0.60 * exp_norm + 0.40 * df_cargos["demanda_mercado_norm"]

    # Sub-índice combinado (0 = fácil reemplazar, 1 = muy difícil)
    df_cargos["indice_reemplazabilidad"] = (
        0.55 * pd.Series(riesgo_interno, index=df_cargos.index)
        + 0.45 * riesgo_externo
    ).round(4)

    # ── Índice de criticidad final ────────────────────────────────────────────
    df_cargos["indice_criticidad"] = (
          PESO_TASA_SALIDA        * df_cargos["tasa_salida_norm"]
        + PESO_VOLATILIDAD_EQUIPO * (1 - df_cargos["antiguedad_norm"])
        + PESO_REEMPLAZABILIDAD   * df_cargos["indice_reemplazabilidad"]
        + PESO_DEMANDA_MERCADO    * df_cargos["demanda_mercado_norm"]
    ).round(4)

    # ── Clasificación y semáforo ──────────────────────────────────────────────
    umbral_alto  = np.percentile(df_cargos["indice_criticidad"], PERCENTIL_CRITICO)
    umbral_medio = np.percentile(df_cargos["indice_criticidad"], PERCENTIL_MEDIA_CRITICIDAD)

    df_cargos["clasificacion"] = df_cargos["indice_criticidad"].apply(
        lambda x: "Critico" if x >= umbral_alto else "No Critico"
    )

    def asignar_nivel(x):
        if x >= umbral_alto:
            return "Alta criticidad"
        elif x >= umbral_medio:
            return "Media criticidad"
        return "Baja criticidad"

    df_cargos["nivel_criticidad"]      = df_cargos["indice_criticidad"].apply(asignar_nivel)
    df_cargos["umbral_criticidad_p75"] = round(umbral_alto, 4)
    df_cargos["umbral_criticidad_p50"] = round(umbral_medio, 4)

    return df_cargos


def generar_grafico_criticidad(df_cargos: pd.DataFrame) -> None:
    """
    Genera un scatter plot: tasa de salida vs antigüedad promedio,
    coloreado por clasificación y con tamaño proporcional al headcount.
    """
    fig, ax = plt.subplots(figsize=(12, 7))

    colores = {"Critico": "#DC2626", "No Critico": "#16A34A"}

    for clasificacion, grupo in df_cargos.groupby("clasificacion"):
        tamanio = (grupo["headcount_actual"].fillna(1) * 20).clip(20, 500)
        col_tasa = "tasa_salida_pct" if "tasa_salida_pct" in grupo.columns else "tasa_salida"
        ax.scatter(
            grupo["antiguedad_promedio"],
            grupo[col_tasa],
            s=tamanio,
            c=colores.get(clasificacion, "#6B7280"),
            alpha=0.7,
            label=clasificacion,
            edgecolors="white",
            linewidths=0.5,
        )

    # Anotar los 10 cargos más críticos
    top10 = df_cargos.nlargest(10, "indice_criticidad")
    col_tasa = "tasa_salida_pct" if "tasa_salida_pct" in df_cargos.columns else "tasa_salida"
    for _, row in top10.iterrows():
        ax.annotate(
            str(row[COL_FUNCION])[:25],
            (row["antiguedad_promedio"], row[col_tasa]),
            fontsize=7,
            xytext=(5, 3),
            textcoords="offset points",
            color="#DC2626",
        )

    ax.set_xlabel("Antigüedad Promedio del Equipo (años)", fontsize=11)
    ax.set_ylabel("Tasa Histórica de Salida (%)", fontsize=11)
    ax.set_title("Mapa de Criticidad de Cargos\n"
                 "(tamaño del punto = headcount actual)", fontsize=12)
    ax.legend(title="Clasificación")
    plt.tight_layout()

    ruta_grafico = ARCHIVO_PLOT_CARGOS
    fig.savefig(ruta_grafico, dpi=150)
    plt.close()
    print(f"  Gráfico guardado en: {ruta_grafico}")


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 60)
    print("  ANÁLISIS DE CARGOS CRÍTICOS")
    print("=" * 60)

    # 1. Cargar datos procesados
    print(f"\nPASO 1 — Cargando datos desde {ARCHIVO_PROCESADOS.name}")
    if not ARCHIVO_PROCESADOS.exists():
        raise FileNotFoundError(
            f"No se encontró {ARCHIVO_PROCESADOS}.\n"
            "Ejecute primero: python 01_preparacion_datos.py"
        )
    df_full = pd.read_parquet(ARCHIVO_PROCESADOS)

    # Normalizar nombre de función: strip + título para evitar duplicados por capitalización
    # Ej: "Obras DX Clientes" y "Obras Dx Clientes" → ambos quedan igual
    df_full[COL_FUNCION] = df_full[COL_FUNCION].str.strip().str.title()

    # Datos históricos (excluir último período para cálculo de tasa de salida)
    ultimo_periodo = df_full["periodo"].max()
    df_hist = df_full[df_full["periodo"] < ultimo_periodo].copy()

    print(f"  Total registros      : {len(df_full):,}")
    print(f"  Registros históricos : {len(df_hist):,}")
    print(f"  Funciones únicas     : {df_full[COL_FUNCION].nunique():,}")

    # 2. Tasa de salida por función
    print("\nPASO 2 — Calculando tasa histórica de salida por función")
    df_tasa = calcular_tasa_salida_por_funcion(df_hist)

    # 3. Antigüedad promedio
    print("PASO 3 — Calculando antigüedad del equipo por función")
    df_antig = calcular_antiguedad_equipo(df_hist)

    # 4. Headcount
    print("PASO 4 — Calculando headcount por función")
    df_hc = calcular_headcount(df_full)

    # 5. Combinar todo
    df_cargos = df_tasa \
        .merge(df_antig, on=COL_FUNCION, how="left") \
        .merge(df_hc,    on=COL_FUNCION, how="left")

    # Rellenar NAs
    df_cargos["headcount_actual"]            = df_cargos["headcount_actual"].fillna(0).astype(int)
    df_cargos["headcount_maximo_historico"]  = df_cargos["headcount_maximo_historico"].fillna(0).astype(int)
    df_cargos["empleados_unicos_historicos"] = df_cargos["empleados_unicos_historicos"].fillna(0).astype(int)

    # 5b. Reemplazabilidad interna: sucesores potenciales en el equipo activo
    print("PASO 5b — Calculando reemplazabilidad interna del equipo activo")
    print(f"  Umbral antiguedad sucesor: >= {UMBRAL_ANTIGUEDAD_SUCESOR} años")
    df_rep = calcular_reemplazabilidad_interna(df_full)
    df_cargos = df_cargos.merge(df_rep, on=COL_FUNCION, how="left")
    df_cargos["n_potenciales_sucesores"] = df_cargos["n_potenciales_sucesores"].fillna(0).astype(int)
    df_cargos["pct_equipo_junior"]       = df_cargos["pct_equipo_junior"].fillna(1.0)
    df_cargos["tiene_sucesor_interno"]   = df_cargos["tiene_sucesor_interno"].fillna(0).astype(int)

    sin_sucesor = (df_cargos["tiene_sucesor_interno"] == 0).sum()
    print(f"  Cargos sin sucesor interno viable  : {sin_sucesor:,} "
          f"({100 * sin_sucesor / len(df_cargos):.0f}%)")

    # 5c. Enriquecer con datos de Descripcion_cargos (experiencia requerida, familia)
    print("PASO 5c — Enriqueciendo con descripcion de cargos")
    df_cargos = enriquecer_con_descripcion(df_cargos)

    # 5d. Agregar demanda de mercado laboral externo por familia
    print("PASO 5d — Agregando demanda de mercado laboral externo")
    df_cargos = agregar_demanda_mercado(df_cargos)

    # 6. Filtrar solo cargos con personal activo en el último período
    print("PASO 6 — Filtrando cargos con personal activo en el período más reciente")
    n_antes = len(df_cargos)
    df_cargos = df_cargos[df_cargos["headcount_actual"] > 0].copy()
    print(f"  Cargos eliminados (headcount=0): {n_antes - len(df_cargos):,}")
    print(f"  Cargos activos restantes       : {len(df_cargos):,}")

    # 6b. Calcular índice de criticidad
    print("PASO 6b — Calculando indice de criticidad y sub-indice de reemplazabilidad")
    df_cargos = calcular_indice_criticidad(df_cargos)

    # Ordenar por índice de criticidad descendente
    df_cargos = df_cargos.sort_values("indice_criticidad", ascending=False).reset_index(drop=True)
    df_cargos["rank_criticidad"] = df_cargos.index + 1

    # Redondear columnas numéricas
    df_cargos["tasa_salida"]         = (df_cargos["tasa_salida"] * 100).round(2)
    df_cargos["antiguedad_promedio"] = df_cargos["antiguedad_promedio"].round(1)
    df_cargos["antiguedad_mediana"]  = df_cargos["antiguedad_mediana"].round(1)

    # Renombrar para claridad
    df_cargos = df_cargos.rename(columns={
        "tasa_salida":         "tasa_salida_pct",
        "total_salidas":       "n_salidas_historicas",
        "total_registros":     "n_registros_historicos",
    })

    # 7. Guardar CSV
    df_cargos.to_csv(ARCHIVO_CARGOS, index=False, encoding="utf-8-sig")
    print(f"\n  Cargos críticos guardados en: {ARCHIVO_CARGOS}")

    # 8. Gráfico
    print("  Generando gráfico de criticidad...")
    generar_grafico_criticidad(df_cargos)

    # 9. Resumen
    n_criticos    = (df_cargos["clasificacion"] == "Critico").sum()
    n_no_criticos = (df_cargos["clasificacion"] == "No Critico").sum()
    n_alta  = (df_cargos["nivel_criticidad"] == "Alta criticidad").sum()
    n_media = (df_cargos["nivel_criticidad"] == "Media criticidad").sum()
    n_baja  = (df_cargos["nivel_criticidad"] == "Baja criticidad").sum()

    print(f"\n{'=' * 60}")
    print("RESUMEN CARGOS CRITICOS")
    print(f"{'=' * 60}")
    print(f"  Total funciones          : {len(df_cargos):,}")
    print(f"  Clasificacion binaria:")
    print(f"    Critico                : {n_criticos}")
    print(f"    No Critico             : {n_no_criticos}")
    print(f"  Semaforo de criticidad:")
    print(f"    Alta criticidad  (>= p{PERCENTIL_CRITICO}) : {n_alta}")
    print(f"    Media criticidad (p{PERCENTIL_MEDIA_CRITICIDAD}-p{PERCENTIL_CRITICO})  : {n_media}")
    print(f"    Baja criticidad  (<  p{PERCENTIL_MEDIA_CRITICIDAD}) : {n_baja}")
    print(f"  Umbral p{PERCENTIL_CRITICO} : {df_cargos['umbral_criticidad_p75'].iloc[0]:.4f}")
    print(f"  Umbral p{PERCENTIL_MEDIA_CRITICIDAD} : {df_cargos['umbral_criticidad_p50'].iloc[0]:.4f}")

    n_sin_sucesor = (df_cargos["tiene_sucesor_interno"] == 0).sum()
    print(f"  Sin sucesor interno viable : {n_sin_sucesor:,} cargos")
    print(f"  Sub-indice reemplazabilidad: rango [{df_cargos['indice_reemplazabilidad'].min():.3f}, "
          f"{df_cargos['indice_reemplazabilidad'].max():.3f}]")

    print(f"\n  Top 10 cargos mas criticos:")
    cols_mostrar = [
        "rank_criticidad", COL_FUNCION, "familia_cargo",
        "headcount_actual", "n_potenciales_sucesores", "pct_equipo_junior",
        "tasa_salida_pct", "experiencia_requerida_anios", "demanda_mercado",
        "indice_reemplazabilidad", "indice_criticidad",
        "nivel_criticidad",
    ]
    cols_ok = [c for c in cols_mostrar if c in df_cargos.columns]
    print(df_cargos[cols_ok].head(10).to_string(index=False))

    print(f"\n  Análisis de cargos críticos completado exitosamente.")


if __name__ == "__main__":
    main()
