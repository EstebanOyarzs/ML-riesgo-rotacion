"""
utils_evaluaciones.py
=====================
Funciones para cargar y procesar el archivo evaluacion_desempeño.xlsx.
Genera features de desempeño para el modelo de riesgo de rotación.

Regla temporal (evita data leakage):
  La evaluación del año N se aplica a partir del 1 enero del año N+1.
  Ej: eval 2022 → disponible desde período 202301 en adelante.
  Para períodos 2017-2022: sin evaluación → valores nulos (XGBoost los maneja).

Features generadas por empleado × período:
  nota_ultimo_eval    : nota del año de evaluación más reciente disponible
  nota_promedio_hist  : promedio de todas las evaluaciones disponibles
  nota_vs_empresa     : nota_ultimo - media global empresa (>0 = sobre promedio)
  variacion_nota_1a   : nota_ultimo - nota_penultima (tendencia reciente)
  tendencia_eval      : pendiente lineal de todas las notas disponibles
                        (+ = mejorando, - = bajando, 0 = estable o 1 sola nota)
  tiene_evaluacion    : 1 si tiene al menos una evaluación disponible, 0 si no
"""

import numpy as np
import pandas as pd
from pathlib import Path

from config import ARCHIVO_EVALUACIONES, COL_SAP


# =============================================================================
# CONSTANTES
# =============================================================================

# Valores de Nota ED que se tratan como "sin evaluación"
VALORES_SIN_NOTA = {"no aplica", "no evaluable", "nan", "none", ""}

# Año más antiguo de evaluación disponible
ANIO_INICIO_EVAL = 2022


# =============================================================================
# CARGA Y LIMPIEZA
# =============================================================================

def cargar_evaluaciones() -> pd.DataFrame:
    """
    Carga evaluacion_desempeño.xlsx y retorna tabla limpia con columnas:
      - sap_str   : ID SAP del empleado como string normalizado
      - anio      : año de la evaluación (int)
      - nota      : nota numérica (float); NaN si no aplica

    Excluye registros con 'No aplica', 'No Evaluable' o NaN en la nota.
    Deduplica por (sap_str, anio) conservando la primera fila.
    """
    if not ARCHIVO_EVALUACIONES.exists():
        print(f"  Advertencia: {ARCHIVO_EVALUACIONES.name} no encontrado.")
        return pd.DataFrame(columns=["sap_str", "anio", "nota"])

    df = pd.read_excel(ARCHIVO_EVALUACIONES, engine="calamine", dtype=str)
    df.columns = df.columns.str.strip()

    # Detectar columnas por nombre parcial (tolerante a variaciones de encoding)
    # "Nº pers." → columna 0
    # "Nota ED"  → columna 2 (contiene "nota")
    # "Año desempeño" → columna 3 (contiene "desem")
    col_sap  = next((c for c in df.columns if "pers" in c.lower()), df.columns[0])
    col_nota = next((c for c in df.columns if "nota" in c.lower()), df.columns[2])
    col_anio = next((c for c in df.columns if "desem" in c.lower()), df.columns[3])

    # Normalizar SAP: strip + quitar ".0"
    df["sap_str"] = (
        df[col_sap].astype(str).str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    # Año como entero
    df["anio"] = pd.to_numeric(df[col_anio], errors="coerce")
    df = df.dropna(subset=["anio"])
    df["anio"] = df["anio"].astype(int)

    # Nota: filtrar valores no numéricos
    nota_str = df[col_nota].astype(str).str.strip().str.lower()
    mask_sin_nota = nota_str.isin(VALORES_SIN_NOTA) | df[col_nota].isna()
    df["nota"] = pd.to_numeric(df[col_nota], errors="coerce")
    df.loc[mask_sin_nota, "nota"] = np.nan

    # Conservar solo filas con nota válida
    df = df.dropna(subset=["nota"]).copy()
    df["nota"] = df["nota"].clip(1.0, 5.0)  # rango válido de la escala

    # Deduplicar (sap, año): conservar primera fila
    df = df.drop_duplicates(subset=["sap_str", "anio"], keep="first")
    df = df[["sap_str", "anio", "nota"]].reset_index(drop=True)

    print(f"  Evaluaciones cargadas: {len(df):,} registros "
          f"({df['sap_str'].nunique():,} empleados, "
          f"años {df['anio'].min()}-{df['anio'].max()})")
    print(f"  Nota media global: {df['nota'].mean():.3f}  "
          f"(rango {df['nota'].min():.2f}-{df['nota'].max():.2f})")

    return df


# =============================================================================
# CÁLCULO DE FEATURES POR (SAP, CORTE)
# =============================================================================

def _pendiente_lineal(notas: list, anios: list) -> float:
    """
    Calcula la pendiente lineal (puntos/año) sobre 2 o más observaciones.
    Con 2 puntos: (nota2 - nota1) / (anio2 - anio1).
    Con 3+ puntos: regresión lineal por mínimos cuadrados.
    Retorna 0.0 si no hay suficientes datos.
    """
    if len(notas) < 2:
        return 0.0
    anios_rel = [a - anios[0] for a in anios]   # años relativos al primero
    if len(set(anios_rel)) < 2:
        return 0.0
    try:
        coef = np.polyfit(anios_rel, notas, 1)
        return float(coef[0])
    except Exception:
        return 0.0


def precomputar_features_evaluacion(
    df_eval: pd.DataFrame,
    media_empresa: float,
) -> pd.DataFrame:
    """
    Para cada (sap_str, corte_anio), calcula todas las features de evaluación
    usando sólo datos con anio <= corte_anio.

    corte_anio representa el último año de evaluación disponible para un período.
    Ejemplo: período 2025-03 → corte_anio = 2024 (eval 2024 ya fue publicada)
             período 2023-07 → corte_anio = 2022
             período 2022-11 → corte_anio = NaN (sin evaluación)

    Retorna DataFrame con índice (sap_str, corte_anio) y columnas de features.
    """
    anios_disponibles = sorted(df_eval["anio"].unique())
    registros = []

    for sap, grupo in df_eval.groupby("sap_str"):
        grupo = grupo.sort_values("anio")

        for corte in anios_disponibles:
            disp = grupo[grupo["anio"] <= corte]
            if disp.empty:
                continue

            notas = disp["nota"].tolist()
            anios = disp["anio"].tolist()
            nota_ultimo  = notas[-1]
            nota_prom    = float(np.mean(notas))
            nota_vs_emp  = nota_ultimo - media_empresa
            variacion_1a = (notas[-1] - notas[-2]) if len(notas) >= 2 else np.nan
            tendencia    = _pendiente_lineal(notas, anios) if len(notas) >= 2 else np.nan

            registros.append({
                "sap_str":          sap,
                "corte_anio":       corte,
                "nota_ultimo_eval": round(nota_ultimo,  3),
                "nota_promedio_hist": round(nota_prom,  3),
                "nota_vs_empresa":  round(nota_vs_emp,  3),
                "variacion_nota_1a": round(variacion_1a, 3) if not np.isnan(variacion_1a) else np.nan,
                "tendencia_eval":   round(tendencia, 4)     if not np.isnan(tendencia)    else np.nan,
                "tiene_evaluacion": 1,
            })

    return pd.DataFrame(registros)


# =============================================================================
# FUNCIÓN PRINCIPAL DE ENRIQUECIMIENTO
# =============================================================================

def enriquecer_con_evaluaciones(df: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega features de desempeño al DataFrame del historial.

    Join:
      historial[COL_SAP] (normalizado) ↔ evaluaciones[sap_str]
      + corte_anio = Año - 1  (eval año N disponible desde año N+1)
        → cap en el año máximo de evaluación disponible

    Features agregadas:
      nota_ultimo_eval    : nota más reciente disponible (NaN antes de 2023)
      nota_promedio_hist  : promedio histórico de notas disponibles
      nota_vs_empresa     : diferencia vs media global (+ = sobre promedio)
      variacion_nota_1a   : cambio respecto a la evaluación anterior
      tendencia_eval      : pendiente lineal de todas las notas disponibles
      tiene_evaluacion    : 0/1 — indica si hay al menos una evaluación
      desempenio_alto_sin_aumento : 1 si nota > media_empresa Y meses_sin_aumento > 6
    """
    print("\nPASO 4g — Creando features de evaluacion de desempenio")

    df_eval = cargar_evaluaciones()

    # Inicializar features con valores por defecto (sin evaluación)
    df["nota_ultimo_eval"]    = np.nan
    df["nota_promedio_hist"]  = np.nan
    df["nota_vs_empresa"]     = np.nan
    df["variacion_nota_1a"]   = np.nan
    df["tendencia_eval"]      = np.nan
    df["tiene_evaluacion"]    = np.int8(0)

    if df_eval.empty:
        print("  Sin datos de evaluacion: features en NaN / 0.")
        df["desempenio_alto_sin_aumento"] = np.int8(0)
        return df

    # Media global de la empresa (sobre todos los años y empleados)
    media_empresa = df_eval["nota"].mean()
    anio_max_eval = df_eval["anio"].max()

    print(f"  Media global empresa  : {media_empresa:.3f}")
    print(f"  Ultimo anio de eval   : {anio_max_eval}")

    # Precomputar features por (sap, corte)
    df_features = precomputar_features_evaluacion(df_eval, media_empresa)

    # -------------------------------------------------------------------------
    # Preparar clave de join en el historial
    # -------------------------------------------------------------------------
    # Normalizar SAP del historial (mismo proceso que Ceses)
    if COL_SAP in df.columns:
        df["_sap_str"] = (
            df[COL_SAP].astype(str).str.strip()
            .str.replace(r"\.0$", "", regex=True)
        )
    else:
        print("  Advertencia: columna SAP no encontrada. "
              "features evaluacion = NaN.")
        df["desempenio_alto_sin_aumento"] = np.int8(0)
        return df

    # corte_anio = año del período - 1 (la eval del año pasado es lo que se sabe)
    # Limitar al año máximo de evaluaciones disponibles
    df["_corte_anio"] = (df["Año"].astype(int) - 1).clip(upper=anio_max_eval)

    # Solo aplica cortes >= año mínimo de evaluación (antes no hay datos)
    mask_con_eval = df["_corte_anio"] >= ANIO_INICIO_EVAL

    # -------------------------------------------------------------------------
    # Join por (sap, corte_anio)
    # -------------------------------------------------------------------------
    cols_feat = [
        "sap_str", "corte_anio",
        "nota_ultimo_eval", "nota_promedio_hist", "nota_vs_empresa",
        "variacion_nota_1a", "tendencia_eval", "tiene_evaluacion",
    ]

    df_merge = df.loc[mask_con_eval, ["_sap_str", "_corte_anio"]].copy()
    df_merge = df_merge.merge(
        df_features[cols_feat],
        left_on=["_sap_str", "_corte_anio"],
        right_on=["sap_str", "corte_anio"],
        how="left",
    )

    # Asignar al dataframe principal (sólo filas con rango válido)
    for col in ["nota_ultimo_eval", "nota_promedio_hist", "nota_vs_empresa",
                "variacion_nota_1a", "tendencia_eval", "tiene_evaluacion"]:
        df.loc[mask_con_eval, col] = df_merge[col].values

    df["tiene_evaluacion"] = df["tiene_evaluacion"].fillna(0).astype(np.int8)

    # -------------------------------------------------------------------------
    # Feature combinada: desempeño alto + salario estancado
    # Señal clave: buen rendimiento no recompensado → alta probabilidad de renuncia
    # -------------------------------------------------------------------------
    if "meses_sin_aumento" in df.columns:
        mask_alto  = df["nota_vs_empresa"].fillna(0) > 0          # sobre promedio empresa
        mask_estanc = df["meses_sin_aumento"].fillna(0) > 6       # más de 6 meses sin aumento
        df["desempenio_alto_sin_aumento"] = (mask_alto & mask_estanc).astype(np.int8)
    else:
        df["desempenio_alto_sin_aumento"] = np.int8(0)

    # -------------------------------------------------------------------------
    # Resumen
    # -------------------------------------------------------------------------
    n_con = df["tiene_evaluacion"].sum()
    n_tot = len(df)
    pct   = 100 * n_con / n_tot
    print(f"  Registros con evaluacion disponible : {n_con:,} ({pct:.1f}%)")
    print(f"  Registros sin evaluacion (NaN)      : {n_tot - n_con:,} "
          f"({100 - pct:.1f}%) - periodos 2017-2022")

    con_eval = df[df["tiene_evaluacion"] == 1]
    if len(con_eval) > 0:
        print(f"  Nota promedio (registros con eval)  : "
              f"{con_eval['nota_ultimo_eval'].mean():.3f}")
        n_sobre = (con_eval["nota_vs_empresa"] > 0).sum()
        n_bajo  = (con_eval["nota_vs_empresa"] < 0).sum()
        print(f"  Sobre promedio empresa : {n_sobre:,}  | "
              f"Bajo promedio: {n_bajo:,}")
        n_comb = df["desempenio_alto_sin_aumento"].sum()
        print(f"  Alto desempenio + sin aumento: {n_comb:,} registros "
              f"(riesgo latente de fuga)")

    df = df.drop(columns=["_sap_str", "_corte_anio"], errors="ignore")
    return df
