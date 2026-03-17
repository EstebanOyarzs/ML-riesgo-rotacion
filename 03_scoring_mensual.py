"""
03_scoring_mensual.py
=====================
Aplica el modelo entrenado al mes más reciente para generar
el score de riesgo de salida de cada empleado activo.

Pasos:
  1. Carga el modelo entrenado (joblib)
  2. Filtra los datos del último período disponible
  3. Predice la probabilidad de salida para cada empleado
  4. Clasifica el riesgo: Alto / Medio / Bajo
  5. Exporta la tabla de scores a CSV y Excel
"""

import pandas as pd
import numpy as np
import warnings
import joblib

warnings.filterwarnings("ignore")

from config import (
    ARCHIVO_PROCESADOS, ARCHIVO_MODELO, ARCHIVO_MODELOS_ENTIDAD, ARCHIVO_ENCODERS,
    ARCHIVO_SCORES, ARCHIVO_CARGOS,
    TARGET, COL_ID_EMPLEADO, COL_SAP, COL_FUNCION, COL_ANIO, COL_MES_NUM,
    COL_RUT, COL_NOMBRE_SUP, COL_ENTIDAD,
    UMBRAL_RIESGO_ALTO, UMBRAL_RIESGO_MEDIO,
    PCT_RIESGO_ALTO, PCT_RIESGO_MEDIO,
)

# Columnas informativas a incluir en el reporte de scores
COLUMNAS_REPORTE = [
    COL_ID_EMPLEADO,
    COL_SAP,
    COL_RUT,
    "Nombre del superior (GO)",    # jefe directo
    "Sociedad",                    # sociedad/empresa (filtro Power BI)
    "Gerencia",
    "Subgerencia",
    "Unidad organizativa",         # unidad organizativa (filtro Power BI)
    COL_FUNCION,
    "División de personal",
    "Área de personal",
    "Clase de contrato",
    "Grupo de personal",
    "antiguedad_anios",
    "edad_anios",
    "meses_en_empresa",
    "periodo",
]


# =============================================================================
# FUNCIONES
# =============================================================================

def cargar_modelos() -> dict:
    """
    Carga los modelos por entidad guardados por el script 02.
    Si no existen, intenta cargar el modelo global como fallback.
    """
    if ARCHIVO_MODELOS_ENTIDAD.exists():
        print(f"\nCargando modelos por entidad desde: {ARCHIVO_MODELOS_ENTIDAD}")
        datos = joblib.load(ARCHIVO_MODELOS_ENTIDAD)
        print(f"  Último período de entrenamiento: {datos.get('ultimo_periodo_train', 'N/D')}")
        for entidad, info in datos["modelos"].items():
            estado = f"fallback -> {info['fallback_de']}" if info["fallback"] else f"AUC-ROC: {info.get('auc_roc_prom', 'N/D')}"
            print(f"    {entidad:<30} | {estado}")
        return datos
    elif ARCHIVO_MODELO.exists():
        print(f"\n  Advertencia: modelos por entidad no encontrados.")
        print(f"  Cargando modelo global desde: {ARCHIVO_MODELO}")
        datos_global = joblib.load(ARCHIVO_MODELO)
        return {
            "modelos":    {"__global__": {"modelo": datos_global["modelo"], "fallback": False}},
            "features":   datos_global["features"],
            "col_entidad": COL_ENTIDAD,
            "ultimo_periodo_train": datos_global.get("ultimo_periodo_train"),
            "entidad_fallback": "__global__",
        }
    else:
        raise FileNotFoundError(
            f"No se encontró ningún modelo entrenado.\n"
            "Ejecute primero: py 02_modelo_predictivo.py"
        )


def cargar_datos_ultimo_periodo() -> pd.DataFrame:
    """
    Carga los datos del último período disponible desde el parquet procesado.
    Estos son los empleados activos en el mes más reciente.
    """
    print(f"\nCargando datos del período más reciente...")
    if not ARCHIVO_PROCESADOS.exists():
        raise FileNotFoundError(
            f"No se encontró {ARCHIVO_PROCESADOS}.\n"
            "Ejecute primero: python 01_preparacion_datos.py"
        )
    df_full = pd.read_parquet(ARCHIVO_PROCESADOS)
    ultimo_periodo = df_full["periodo"].max()

    df_ultimo = df_full[df_full["periodo"] == ultimo_periodo].copy()
    print(f"  Período más reciente: {ultimo_periodo}")
    print(f"  Empleados activos   : {len(df_ultimo):,}")
    return df_ultimo, ultimo_periodo


def clasificar_riesgo(probabilidad: float) -> str:
    """
    Clasifica el nivel de riesgo segun la probabilidad absoluta del modelo.
      >= UMBRAL_RIESGO_ALTO  (40%) -> 'Alto'
      >= UMBRAL_RIESGO_MEDIO (10%) -> 'Medio'
      <  UMBRAL_RIESGO_MEDIO       -> 'Bajo'
    """
    if probabilidad >= UMBRAL_RIESGO_ALTO:
        return "Alto"
    elif probabilidad >= UMBRAL_RIESGO_MEDIO:
        return "Medio"
    return "Bajo"


def semaforo_riesgo(nivel: str) -> str:
    """
    Convierte el nivel de riesgo en etiqueta descriptiva tipo semáforo.
    Complementa nivel_riesgo sin reemplazarlo.
      'Alto'  -> 'Riesgo Alto'
      'Medio' -> 'Riesgo Medio'
      'Bajo'  -> 'Riesgo Bajo'
    """
    return f"Riesgo {nivel}"


def predecir_scores(
    df_ultimo: pd.DataFrame,
    datos_modelos: dict,
) -> pd.DataFrame:
    """
    Aplica el modelo correspondiente a cada empleado según su entidad.
    Cada entidad compara a sus empleados solo entre sí.
    """
    print("\nAplicando modelos por entidad...")

    modelos_dict    = datos_modelos["modelos"]
    features        = datos_modelos["features"]
    col_entidad     = datos_modelos.get("col_entidad", COL_ENTIDAD)
    entidad_fallback = datos_modelos.get("entidad_fallback")

    # Asegurar que las features necesarias existen
    for f in features:
        if f not in df_ultimo.columns:
            print(f"  Advertencia: feature '{f}' no disponible -> se rellena con 0")
            df_ultimo[f] = 0

    df_scores = df_ultimo.copy()
    df_scores["prob_salida"] = np.nan
    df_scores["modelo_usado"] = ""

    entidades_presentes = df_scores[col_entidad].unique()

    for entidad in entidades_presentes:
        mask = df_scores[col_entidad] == entidad

        # Buscar modelo: propio -> fallback -> global
        info_modelo = modelos_dict.get(entidad)
        if info_modelo is None or info_modelo.get("modelo") is None:
            info_modelo = modelos_dict.get(entidad_fallback)
            nombre_modelo = f"fallback ({entidad_fallback})"
        else:
            nombre_modelo = entidad

        if info_modelo is None or info_modelo.get("modelo") is None:
            print(f"  Error: no se encontró modelo para '{entidad}' ni fallback. Saltando.")
            continue

        modelo  = info_modelo["modelo"]
        X_ent   = df_scores.loc[mask, features].fillna(0)
        probas  = modelo.predict_proba(X_ent)[:, 1]

        df_scores.loc[mask, "prob_salida"]  = probas
        df_scores.loc[mask, "modelo_usado"] = nombre_modelo
        print(f"  {entidad:<30} -> {mask.sum():>4} empleados  |  modelo: {nombre_modelo}")

    df_scores["score_pct"]       = (df_scores["prob_salida"] * 100).round(1)
    df_scores["nivel_riesgo"]    = df_scores["prob_salida"].apply(clasificar_riesgo)
    df_scores["semaforo_riesgo"] = df_scores["nivel_riesgo"].apply(semaforo_riesgo)

    # Ranking global por probabilidad
    df_scores = df_scores.sort_values("prob_salida", ascending=False).reset_index(drop=True)
    df_scores["ranking_riesgo"] = df_scores.index + 1

    # Resumen por entidad
    print(f"\n  Distribucion de riesgo por entidad (Alto >={int(UMBRAL_RIESGO_ALTO*100)}% / "
          f"Medio {int(UMBRAL_RIESGO_MEDIO*100)}-{int(UMBRAL_RIESGO_ALTO*100)-1}% / Bajo <{int(UMBRAL_RIESGO_MEDIO*100)}%):")
    for entidad, g in df_scores.groupby(col_entidad):
        n_alto  = (g["nivel_riesgo"] == "Alto").sum()
        n_medio = (g["nivel_riesgo"] == "Medio").sum()
        n_bajo  = (g["nivel_riesgo"] == "Bajo").sum()
        print(f"    {entidad:<30} | Alto:{n_alto:>4}  Medio:{n_medio:>4}  Bajo:{n_bajo:>4}")

    return df_scores


def enriquecer_con_criticidad_cargo(df_reporte: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega al reporte de scores el nivel de criticidad del cargo de cada empleado.
    Join por COL_FUNCION (normalizado con strip + title, igual que en 04_cargos_criticos.py).
    Si no existe el archivo de cargos, agrega columnas vacías.
    """
    COLS_CRITICIDAD = [
        "nivel_criticidad_cargo",
        "clasificacion_cargo",
        "indice_criticidad_cargo",
        "rank_criticidad_cargo",
    ]

    if not ARCHIVO_CARGOS.exists():
        print(f"  Advertencia: {ARCHIVO_CARGOS.name} no encontrado. "
              "Columnas de criticidad de cargo quedarán vacías.")
        for col in COLS_CRITICIDAD:
            df_reporte[col] = None
        return df_reporte

    df_cargos = pd.read_csv(ARCHIVO_CARGOS, encoding="utf-8-sig")

    # Normalizar para el join usando columna temporal — sin modificar los valores originales
    _KEY = "_funcion_key"
    df_cargos[_KEY] = df_cargos[COL_FUNCION].astype(str).str.strip().str.title()
    df_reporte[_KEY] = df_reporte[COL_FUNCION].astype(str).str.strip().str.title()

    # Seleccionar solo las columnas necesarias del archivo de cargos
    df_lookup = df_cargos[[_KEY, "nivel_criticidad", "clasificacion",
                            "indice_criticidad", "rank_criticidad"]].copy()
    df_lookup = df_lookup.rename(columns={
        "nivel_criticidad":  "nivel_criticidad_cargo",
        "clasificacion":     "clasificacion_cargo",
        "indice_criticidad": "indice_criticidad_cargo",
        "rank_criticidad":   "rank_criticidad_cargo",
    })

    df_reporte = df_reporte.merge(df_lookup, on=_KEY, how="left")
    df_reporte = df_reporte.drop(columns=[_KEY])

    n_sin_cargo = df_reporte["nivel_criticidad_cargo"].isna().sum()
    if n_sin_cargo > 0:
        print(f"  Advertencia: {n_sin_cargo:,} empleados sin match en cargos_criticos "
              "(cargo no activo en el último período).")

    return df_reporte


def preparar_tabla_reporte(df_scores: pd.DataFrame, ultimo_periodo: int) -> pd.DataFrame:
    """
    Selecciona y renombra columnas para el reporte final de Power BI.
    """
    # Columnas informativas disponibles
    cols_info = [c for c in COLUMNAS_REPORTE if c in df_scores.columns]
    cols_resultado = ["prob_salida", "score_pct", "nivel_riesgo", "semaforo_riesgo", "ranking_riesgo"]

    df_reporte = df_scores[cols_info + cols_resultado].copy()

    # Formatear período
    anio = ultimo_periodo // 100
    mes  = ultimo_periodo % 100
    df_reporte["periodo_scoring"] = f"{anio}-{mes:02d}"

    # Redondear probabilidad a 4 decimales
    df_reporte["prob_salida"] = df_reporte["prob_salida"].round(4)

    return df_reporte


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 60)
    print("  SCORING MENSUAL — RIESGO DE SALIDA POR EMPLEADO")
    print("=" * 60)

    # 1. Cargar modelos por entidad
    datos_modelos = cargar_modelos()

    # 2. Cargar datos del último período
    df_ultimo, ultimo_periodo = cargar_datos_ultimo_periodo()

    # 3. Predecir probabilidades por entidad
    df_scores = predecir_scores(df_ultimo, datos_modelos)

    # 4. Preparar tabla de reporte
    df_reporte = preparar_tabla_reporte(df_scores, ultimo_periodo)

    # 4b. Enriquecer con criticidad del cargo
    print("\nAgregando nivel de criticidad de cargo...")
    df_reporte = enriquecer_con_criticidad_cargo(df_reporte)

    # 5. Guardar CSV
    df_reporte.to_csv(ARCHIVO_SCORES, index=False, encoding="utf-8-sig")
    print(f"\n  Scores guardados en: {ARCHIVO_SCORES}")

    # 6. Resumen ejecutivo por consola
    df_alto = df_reporte[df_reporte["nivel_riesgo"] == "Alto"]

    print(f"\n{'=' * 60}")
    print("RESUMEN EJECUTIVO — RIESGOS IDENTIFICADOS")
    print(f"{'=' * 60}")
    print(f"  Total empleados activos : {len(df_reporte):,}")
    print(f"  Riesgo Alto  (>={int(UMBRAL_RIESGO_ALTO*100)}%)  : {(df_reporte['nivel_riesgo']=='Alto').sum():,}")
    print(f"  Riesgo Medio ({int(UMBRAL_RIESGO_MEDIO*100)}-{int(UMBRAL_RIESGO_ALTO*100)-1}%) : {(df_reporte['nivel_riesgo']=='Medio').sum():,}")
    print(f"  Riesgo Bajo  (<{int(UMBRAL_RIESGO_MEDIO*100)}%)  : {(df_reporte['nivel_riesgo']=='Bajo').sum():,}")

    if len(df_alto) > 0:
        print(f"\n  Top 10 empleados con mayor riesgo:")
        cols_mostrar = [COL_ID_EMPLEADO, "Gerencia", COL_FUNCION, "score_pct"]
        cols_ok = [c for c in cols_mostrar if c in df_alto.columns]
        print(df_alto[cols_ok].head(10).to_string(index=False))

    print(f"\n  Scoring mensual completado exitosamente.")


if __name__ == "__main__":
    main()
