"""
validar_modelo.py
=================
Validación retrospectiva interpretable del modelo de riesgo de rotación.

Responde la pregunta de negocio:
  "De las personas que el modelo marcó como Riesgo Alto en un mes pasado,
   ¿cuántas efectivamente renunciaron en los meses siguientes?"

Dos análisis:
  1. Retrospectivo por período: score en un mes pasado → salidas reales posteriores
  2. Resumen de validación cruzada: los 14 folds en términos de negocio

Uso:
  py validar_modelo.py                  -> usa período de validación por defecto (202401)
  py validar_modelo.py --periodo 202307 -> valida desde julio 2023
  py validar_modelo.py --ventana 6      -> mira salidas en los 6 meses siguientes (default: 12)
"""

import sys
import warnings
import joblib
import pandas as pd
import numpy as np

warnings.filterwarnings("ignore")

from config import (
    ARCHIVO_PROCESADOS, ARCHIVO_MODELO, ARCHIVO_METRICAS,
    TARGET, TARGET_MODELO,
    UMBRAL_RIESGO_ALTO, UMBRAL_RIESGO_MEDIO,
    COL_ID_EMPLEADO, COL_FUNCION,
    DIR_OUTPUTS,
)


# =============================================================================
# PARÁMETROS
# =============================================================================

# Período de validación por defecto: enero 2024
# El modelo predice a partir de ese mes, y vemos qué pasó en los siguientes meses
PERIODO_VALIDACION_DEFAULT = 202401
VENTANA_MESES_DEFAULT      = 12     # cuántos meses hacia adelante mirar salidas


# =============================================================================
# ANÁLISIS 1 — RETROSPECTIVO POR PERÍODO
# =============================================================================

def validacion_retrospectiva(
    df_full: pd.DataFrame,
    modelo,
    features: list,
    periodo_inicio: int,
    ventana_meses: int,
) -> None:
    """
    Aplica el modelo sobre los empleados activos en `periodo_inicio`,
    y compara con quienes realmente salieron voluntariamente en los
    `ventana_meses` meses siguientes.

    Nota de honestidad: el modelo actual fue entrenado con datos que
    incluyen períodos posteriores a `periodo_inicio`. Por eso también
    se muestran los resultados de la validación cruzada walk-forward,
    que sí es temporalmente limpia.
    """
    print(f"\n{'=' * 65}")
    print(f"  VALIDACION RETROSPECTIVA — Período base: {periodo_inicio}")
    print(f"  Ventana de observación: {ventana_meses} meses posteriores")
    print(f"{'=' * 65}")

    # Calcular período final de observación
    anio_ini  = periodo_inicio // 100
    mes_ini   = periodo_inicio % 100
    # Avanzar ventana_meses meses
    mes_fin_total = mes_ini + ventana_meses - 1
    anio_fin  = anio_ini + (mes_fin_total - 1) // 12
    mes_fin   = ((mes_fin_total - 1) % 12) + 1
    periodo_fin = anio_fin * 100 + mes_fin

    print(f"  Ventana de salidas observadas: {periodo_inicio} - {periodo_fin}")

    # ── Paso 1: empleados activos en el período base ──────────────────────────
    df_base = df_full[df_full["periodo"] == periodo_inicio].copy()
    if len(df_base) == 0:
        print(f"\n  ERROR: no hay datos para el período {periodo_inicio}.")
        print(f"  Períodos disponibles: {df_full['periodo'].min()} - {df_full['periodo'].max()}")
        return

    print(f"\n  Empleados activos en {periodo_inicio}: {len(df_base):,}")

    # ── Paso 2: aplicar el modelo ─────────────────────────────────────────────
    features_ok = [f for f in features if f in df_base.columns]
    X = df_base[features_ok].fillna(0)
    probabilidades = modelo.predict_proba(X)[:, 1]
    df_base = df_base.copy()
    df_base["prob_predicha"] = probabilidades
    df_base["nivel_predicho"] = pd.cut(
        probabilidades,
        bins=[-0.001, UMBRAL_RIESGO_MEDIO, UMBRAL_RIESGO_ALTO, 1.001],
        labels=["Bajo", "Medio", "Alto"],
    )

    # ── Paso 3: quién salió voluntariamente DESPUÉS del período base ──────────
    col_salida = TARGET_MODELO if TARGET_MODELO in df_full.columns else TARGET

    # Obtener IDs de quienes salieron en la ventana de observación
    df_ventana = df_full[
        (df_full["periodo"] > periodo_inicio) &
        (df_full["periodo"] <= periodo_fin)
    ]
    ids_que_salieron = set(
        df_ventana.loc[df_ventana[col_salida] == 1, COL_ID_EMPLEADO].unique()
    )

    print(f"  Salidas voluntarias reales en esa ventana: {len(ids_que_salieron):,}")

    # Marcar en df_base si esa persona salió después
    df_base["salio_real"] = df_base[COL_ID_EMPLEADO].isin(ids_que_salieron).astype(int)

    # ── Paso 4: métricas de negocio ───────────────────────────────────────────
    n_alto  = (df_base["nivel_predicho"] == "Alto").sum()
    n_medio = (df_base["nivel_predicho"] == "Medio").sum()
    n_bajo  = (df_base["nivel_predicho"] == "Bajo").sum()

    def tasa_captura(nivel):
        mask = df_base["nivel_predicho"] == nivel
        n_nivel = mask.sum()
        if n_nivel == 0:
            return 0, 0, 0
        n_salidos_en_nivel = df_base.loc[mask, "salio_real"].sum()
        tasa = 100 * n_salidos_en_nivel / n_nivel
        return n_nivel, int(n_salidos_en_nivel), round(tasa, 1)

    n_alto,  s_alto,  pct_alto  = tasa_captura("Alto")
    n_medio, s_medio, pct_medio = tasa_captura("Medio")
    n_bajo,  s_bajo,  pct_bajo  = tasa_captura("Bajo")

    total_salidas = df_base["salio_real"].sum()
    captura_alto  = 100 * s_alto / max(total_salidas, 1)
    captura_alto_medio = 100 * (s_alto + s_medio) / max(total_salidas, 1)

    print(f"\n  RESULTADOS DE PREDICCION vs REALIDAD:")
    print(f"  {'Nivel':<8} {'Personas':>9} {'Renunciaron':>13} {'Tasa acierto':>14}")
    print(f"  {'-'*48}")
    print(f"  {'Alto':<8} {n_alto:>9,} {s_alto:>13,} {pct_alto:>13.1f}%")
    print(f"  {'Medio':<8} {n_medio:>9,} {s_medio:>13,} {pct_medio:>13.1f}%")
    print(f"  {'Bajo':<8} {n_bajo:>9,} {s_bajo:>13,} {pct_bajo:>13.1f}%")
    print(f"  {'-'*48}")
    print(f"  {'TOTAL':<8} {len(df_base):>9,} {int(total_salidas):>13,}")

    print(f"\n  CAPACIDAD DE CAPTURA DEL MODELO:")
    print(f"  El modelo habria identificado previamente como 'Riesgo Alto':")
    print(f"    {s_alto:,} de {int(total_salidas):,} personas que renunciaron "
          f"({captura_alto:.1f}% del total de renuncias)")
    print(f"  Sumando 'Riesgo Medio':")
    print(f"    {s_alto + s_medio:,} de {int(total_salidas):,} renuncias capturadas "
          f"({captura_alto_medio:.1f}% del total)")

    # ── Paso 5: casos reales donde el modelo acertó ───────────────────────────
    acertados = df_base[
        (df_base["nivel_predicho"] == "Alto") &
        (df_base["salio_real"] == 1)
    ].sort_values("prob_predicha", ascending=False)

    if len(acertados) > 0:
        print(f"\n  TOP 10 — Personas que el modelo identifico correctamente:")
        print(f"  (predicho como Alto Riesgo y efectivamente renunciaron)")
        cols = [COL_ID_EMPLEADO, COL_FUNCION, "Gerencia", "prob_predicha"]
        cols_ok = [c for c in cols if c in acertados.columns]
        print(acertados[cols_ok].head(10).to_string(index=False))

    # ── Paso 6: falsos negativos (renuncias no detectadas) ────────────────────
    no_detectados = df_base[
        (df_base["salio_real"] == 1) &
        (df_base["nivel_predicho"] == "Bajo")
    ].sort_values("prob_predicha", ascending=False)

    if len(no_detectados) > 0:
        print(f"\n  RENUNCIAS NO DETECTADAS (marcadas como Riesgo Bajo pero renunciaron):")
        print(f"  Cantidad: {len(no_detectados):,}")
        cols = [COL_ID_EMPLEADO, COL_FUNCION, "Gerencia", "prob_predicha"]
        cols_ok = [c for c in cols if c in no_detectados.columns]
        print(no_detectados[cols_ok].head(5).to_string(index=False))

    # ── Paso 7: guardar resultado detallado ───────────────────────────────────
    cols_export = [
        COL_ID_EMPLEADO, COL_FUNCION,
        "Gerencia", "Subgerencia",
        "antiguedad_anios", "edad_anios",
        "prob_predicha", "nivel_predicho", "salio_real",
    ]
    cols_export_ok = [c for c in cols_export if c in df_base.columns]
    ruta_out = DIR_OUTPUTS / f"validacion_retro_{periodo_inicio}.csv"
    df_base[cols_export_ok].to_csv(ruta_out, index=False, encoding="utf-8-sig")
    print(f"\n  Detalle completo guardado en: {ruta_out.name}")

    # ── Advertencia de honestidad ─────────────────────────────────────────────
    print(f"\n  NOTA IMPORTANTE:")
    print(f"  El modelo fue entrenado con datos que INCLUYEN el período {periodo_inicio}.")
    print(f"  Esto puede inflar los resultados anteriores (el modelo 'vio' parte de")
    print(f"  estos casos durante el entrenamiento).")
    print(f"  Para una validacion completamente limpia, consultar los resultados")
    print(f"  de la validacion cruzada walk-forward en la siguiente seccion.")


# =============================================================================
# ANÁLISIS 2 — WALK-FORWARD CV EN TÉRMINOS DE NEGOCIO
# =============================================================================

def resumen_cv_negocio(df_metricas: pd.DataFrame) -> None:
    """
    Presenta los resultados del walk-forward CV en términos
    comprensibles para negocio, no solo métricas estadísticas.
    """
    print(f"\n{'=' * 65}")
    print(f"  VALIDACION CRUZADA WALK-FORWARD — Resumen en terminos de negocio")
    print(f"  (Esta es la validacion temporalmente limpia: el modelo NUNCA")
    print(f"   vio el futuro al predecir cada fold)")
    print(f"{'=' * 65}")

    print(f"\n  Folds evaluados: {len(df_metricas)}")
    print(f"  Cada fold entrena hasta cierto mes y valida los 6 meses siguientes\n")

    print(f"  {'Fold':>4} {'Train hasta':>12} {'Valida':>16} "
          f"{'AUC-ROC':>9} {'Avg Prec':>9} {'Recall':>8} {'F1':>7}")
    print(f"  {'-'*68}")

    for _, row in df_metricas.iterrows():
        auc_bar = "#" * int(row["auc_roc"] * 20)
        print(f"  {int(row['fold']):>4}  "
              f"{int(row['periodo_train_fin']):>12}  "
              f"{int(row['periodo_test_inicio'])}-{int(row['periodo_test_fin']):<10}  "
              f"{row['auc_roc']:>8.4f}  "
              f"{row['avg_precision']:>8.4f}  "
              f"{row['recall']:>7.4f}  "
              f"{row['f1']:>6.4f}")

    print(f"\n  PROMEDIOS:")
    print(f"    AUC-ROC promedio      : {df_metricas['auc_roc'].mean():.4f}  "
          f"+/- {df_metricas['auc_roc'].std():.4f}")
    print(f"    Average Precision     : {df_metricas['avg_precision'].mean():.4f}  "
          f"+/- {df_metricas['avg_precision'].std():.4f}")
    print(f"    Recall promedio       : {df_metricas['recall'].mean():.4f}")
    print(f"    F1 promedio           : {df_metricas['f1'].mean():.4f}")

    # Interpretación en lenguaje de negocio
    auc_mean = df_metricas["auc_roc"].mean()
    print(f"\n  QUE SIGNIFICA AUC-ROC = {auc_mean:.2f}:")
    if auc_mean >= 0.75:
        nivel_auc = "BUENO"
        desc_auc  = "El modelo separa bien a quienes renuncian de quienes se quedan."
    elif auc_mean >= 0.65:
        nivel_auc = "ACEPTABLE"
        desc_auc  = "El modelo tiene capacidad predictiva util, aunque no perfecta."
    elif auc_mean >= 0.55:
        nivel_auc = "MODERADO"
        desc_auc  = "El modelo mejora sobre el azar pero con margen de mejora."
    else:
        nivel_auc = "BAJO"
        desc_auc  = "El modelo apenas supera el azar. Revisar datos de entrenamiento."

    print(f"    Nivel: {nivel_auc}")
    print(f"    {desc_auc}")
    print(f"\n  Interpretacion practica:")
    print(f"    Si se ordenaran aleatoriamente 2 personas (una que renuncia y una")
    print(f"    que se queda), el modelo asigna mayor probabilidad a la que renuncia")
    print(f"    en el {auc_mean*100:.0f}% de los casos.")

    # Folds por año para ver evolución
    df_metricas = df_metricas.copy()
    df_metricas["anio_test"] = df_metricas["periodo_test_inicio"].astype(str).str[:4]
    por_anio = df_metricas.groupby("anio_test")[["auc_roc", "avg_precision"]].mean()
    print(f"\n  RENDIMIENTO POR AÑO DE VALIDACION:")
    print(f"  {'Año':>6} {'AUC-ROC':>10} {'Avg Prec':>10}")
    print(f"  {'-'*28}")
    for anio, row in por_anio.iterrows():
        print(f"  {anio:>6} {row['auc_roc']:>10.4f} {row['avg_precision']:>10.4f}")


# =============================================================================
# ANÁLISIS 3 — CALIBRACIÓN DEL UMBRAL
# =============================================================================

def analisis_umbral(
    df_full: pd.DataFrame,
    modelo,
    features: list,
    periodo_inicio: int,
    ventana_meses: int,
) -> None:
    """
    Muestra qué pasa si se cambian los umbrales de clasificación.
    Responde: ¿cuántas personas tendría que revisar RRHH para capturar
    el X% de las renuncias?
    """
    print(f"\n{'=' * 65}")
    print(f"  ANALISIS DE UMBRAL — Precision vs Cobertura")
    print(f"  ¿Cuantas personas debe revisar RRHH para capturar las renuncias?")
    print(f"{'=' * 65}")

    df_base = df_full[df_full["periodo"] == periodo_inicio].copy()
    if len(df_base) == 0:
        return

    col_salida = TARGET_MODELO if TARGET_MODELO in df_full.columns else TARGET

    # Calcular período final
    anio_ini = periodo_inicio // 100
    mes_ini  = periodo_inicio % 100
    mes_fin_total = mes_ini + ventana_meses - 1
    anio_fin = anio_ini + (mes_fin_total - 1) // 12
    mes_fin  = ((mes_fin_total - 1) % 12) + 1
    periodo_fin = anio_fin * 100 + mes_fin

    df_ventana = df_full[
        (df_full["periodo"] > periodo_inicio) &
        (df_full["periodo"] <= periodo_fin)
    ]
    ids_que_salieron = set(
        df_ventana.loc[df_ventana[col_salida] == 1, COL_ID_EMPLEADO].unique()
    )
    df_base["salio_real"] = df_base[COL_ID_EMPLEADO].isin(ids_que_salieron).astype(int)

    features_ok = [f for f in features if f in df_base.columns]
    X = df_base[features_ok].fillna(0)
    df_base["prob_predicha"] = modelo.predict_proba(X)[:, 1]

    total_renuncias = df_base["salio_real"].sum()
    total_personas  = len(df_base)

    print(f"\n  Base: {total_personas:,} empleados activos | "
          f"{int(total_renuncias):,} renuncias voluntarias en {ventana_meses} meses")
    print(f"\n  {'Umbral':>8} {'Alertados':>10} {'% dotacion':>12} "
          f"{'Renuncias capturadas':>22} {'Precision':>11}")
    print(f"  {'-'*68}")

    df_sorted = df_base.sort_values("prob_predicha", ascending=False)

    for umbral in [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50, 0.60]:
        alertados = (df_base["prob_predicha"] >= umbral).sum()
        capturadas = df_base.loc[
            df_base["prob_predicha"] >= umbral, "salio_real"
        ].sum()
        pct_dot    = 100 * alertados / total_personas
        pct_cap    = 100 * capturadas / max(total_renuncias, 1)
        precision  = 100 * capturadas / max(alertados, 1)
        marca = " <-- actual" if abs(umbral - UMBRAL_RIESGO_ALTO) < 0.01 else (
                " <-- medio"  if abs(umbral - UMBRAL_RIESGO_MEDIO) < 0.01 else "")
        print(f"  {umbral:>7.0%} {alertados:>10,} {pct_dot:>11.1f}%  "
              f"{int(capturadas):>8,} ({pct_cap:5.1f}% renuncias)  "
              f"{precision:>9.1f}%{marca}")

    # Top N análisis
    print(f"\n  ANALISIS TOP-N (si RRHH solo puede revisar N personas por mes):")
    print(f"  {'Top N':>7} {'Renuncias en el top':>22} {'Cobertura':>11} {'Precision':>11}")
    print(f"  {'-'*54}")
    for top_n in [10, 20, 30, 50, 75, 100]:
        if top_n > total_personas:
            break
        top_salidas = df_sorted.head(top_n)["salio_real"].sum()
        cobertura   = 100 * top_salidas / max(total_renuncias, 1)
        precision   = 100 * top_salidas / top_n
        print(f"  {top_n:>7,} {int(top_salidas):>10,} de {int(total_renuncias):,}  "
              f"{cobertura:>10.1f}%  {precision:>10.1f}%")


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 65)
    print("  VALIDACION INTERPRETABLE DEL MODELO DE ROTACION")
    print("=" * 65)

    # Parsear argumentos
    args = sys.argv[1:]
    periodo_inicio = PERIODO_VALIDACION_DEFAULT
    ventana_meses  = VENTANA_MESES_DEFAULT

    if "--periodo" in args:
        idx = args.index("--periodo")
        if idx + 1 < len(args):
            try:
                periodo_inicio = int(args[idx + 1])
            except ValueError:
                print(f"  Valor invalido para --periodo. Usando {PERIODO_VALIDACION_DEFAULT}.")

    if "--ventana" in args:
        idx = args.index("--ventana")
        if idx + 1 < len(args):
            try:
                ventana_meses = int(args[idx + 1])
            except ValueError:
                print(f"  Valor invalido para --ventana. Usando {VENTANA_MESES_DEFAULT}.")

    # Cargar datos
    print(f"\nCargando datos procesados...")
    df_full = pd.read_parquet(ARCHIVO_PROCESADOS)
    print(f"  {len(df_full):,} registros | "
          f"Periodos: {df_full['periodo'].min()} - {df_full['periodo'].max()}")

    # Cargar modelo
    print(f"Cargando modelo entrenado...")
    datos_modelo = joblib.load(ARCHIVO_MODELO)
    modelo   = datos_modelo["modelo"]
    features = datos_modelo["features"]
    print(f"  Ultimo periodo de entrenamiento: {datos_modelo.get('ultimo_periodo_train', 'N/D')}")
    print(f"  Features del modelo: {len(features)}")

    # Cargar métricas de CV
    df_metricas = pd.read_csv(ARCHIVO_METRICAS, encoding="utf-8-sig")

    # Análisis 1: Retrospectivo
    validacion_retrospectiva(df_full, modelo, features, periodo_inicio, ventana_meses)

    # Análisis 2: Walk-forward CV en términos de negocio
    resumen_cv_negocio(df_metricas)

    # Análisis 3: Calibración de umbral
    analisis_umbral(df_full, modelo, features, periodo_inicio, ventana_meses)

    print(f"\n{'=' * 65}")
    print(f"  Validacion completada.")
    print(f"  Archivo de detalle guardado en: outputs/validacion_retro_{periodo_inicio}.csv")
    print(f"{'=' * 65}\n")


if __name__ == "__main__":
    main()
