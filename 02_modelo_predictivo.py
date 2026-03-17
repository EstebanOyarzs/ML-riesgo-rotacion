"""
02_modelo_predictivo.py
=======================
Entrena el modelo de riesgo de rotación de personal.

Pasos:
  1. Carga datos procesados (parquet generado por script 01)
  2. Aplica validación cruzada TEMPORAL (walk-forward) — NO aleatoria
     porque los datos son series de tiempo
  3. Entrena modelo final XGBoost sobre todos los datos históricos
  4. Genera métricas de evaluación y gráficos
  5. Guarda modelo entrenado (joblib) para usar en scoring
"""

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")          # Sin GUI — funciona en servidor/headless Windows
import matplotlib.pyplot as plt
import seaborn as sns
import warnings
import joblib
import gc

from pathlib import Path
from sklearn.metrics import (
    roc_auc_score, average_precision_score,
    precision_score, recall_score, f1_score,
    classification_report, confusion_matrix,
)
from xgboost import XGBClassifier

warnings.filterwarnings("ignore")

from config import (
    ARCHIVO_PROCESADOS, ARCHIVO_MODELO, ARCHIVO_MODELOS_ENTIDAD, ARCHIVO_METRICAS,
    ARCHIVO_IMPORTANCIA, ARCHIVO_PLOT_IMPORTANCIA, ARCHIVO_PLOT_CV,
    TARGET, TARGET_MODELO, FEATURES_MODELO, FEATURES_NUMERICAS, FEATURES_CATEGORICAS_ENC,
    PARAMS_XGBOOST, RANDOM_STATE,
    MESES_TEST_POR_FOLD, MIN_MESES_ENTRENAMIENTO, MAX_MESES_TRAIN_CV,
    UMBRAL_RIESGO_ALTO, UMBRAL_RIESGO_MEDIO,
    COL_ID_EMPLEADO, COL_ENTIDAD,
    MIN_REGISTROS_ENTIDAD, MIN_SALIDAS_ENTIDAD, ENTIDAD_FALLBACK,
)


# =============================================================================
# UTILIDADES
# =============================================================================

def features_disponibles(df: pd.DataFrame) -> list:
    """Retorna solo las features del modelo que existen en el DataFrame."""
    disponibles = [f for f in FEATURES_MODELO if f in df.columns]
    faltantes   = [f for f in FEATURES_MODELO if f not in df.columns]
    if faltantes:
        print(f"  Advertencia: features no disponibles (se omiten): {faltantes}")
    return disponibles


def calcular_scale_pos_weight(y: pd.Series) -> float:
    """
    Calcula el parámetro scale_pos_weight de XGBoost para manejar
    el desbalanceo de clases (muchos 'se quedó' vs pocos 'salió').
    """
    n_neg = (y == 0).sum()
    n_pos = (y == 1).sum()
    if n_pos == 0:
        return 1.0
    return round(n_neg / n_pos, 2)


# =============================================================================
# VALIDACIÓN CRUZADA TEMPORAL (WALK-FORWARD)
# =============================================================================

def validacion_cruzada_temporal(df: pd.DataFrame, features: list) -> pd.DataFrame:
    """
    Validación cruzada walk-forward para series de tiempo:
      - Se entrena en todos los períodos hasta T
      - Se valida en los MESES_TEST_POR_FOLD meses siguientes
      - La ventana de entrenamiento crece con cada fold (expanding window)

    Esto evita el data leakage temporal que ocurriría con CV aleatoria.
    """
    print("\nPASO 2 — Validación cruzada temporal (walk-forward)")

    periodos   = sorted(df["periodo"].unique())
    n_periodos = len(periodos)

    # Mínimo de meses para el primer fold de entrenamiento
    n_min_train = MIN_MESES_ENTRENAMIENTO
    if n_min_train >= n_periodos:
        raise ValueError(
            f"No hay suficientes períodos ({n_periodos}) para validación temporal. "
            f"Se requieren al menos {n_min_train + MESES_TEST_POR_FOLD}."
        )

    resultados_folds = []
    fold_num = 0

    for i in range(n_min_train, n_periodos - MESES_TEST_POR_FOLD + 1, MESES_TEST_POR_FOLD):
        fold_num += 1

        periodos_test  = periodos[i : i + MESES_TEST_POR_FOLD]
        # Ventana deslizante: solo los últimos MAX_MESES_TRAIN_CV meses antes del test
        inicio_train   = max(0, i - MAX_MESES_TRAIN_CV)
        periodos_train = periodos[inicio_train:i]

        df_train_fold = df[df["periodo"].isin(periodos_train)]
        df_test_fold  = df[df["periodo"].isin(periodos_test)]

        X_train = df_train_fold[features]
        y_train = df_train_fold[TARGET]
        X_test  = df_test_fold[features]
        y_test  = df_test_fold[TARGET]

        # Sin varianza en test -> saltar fold
        if y_test.nunique() < 2:
            continue

        # Calcular scale_pos_weight para este fold
        spw = calcular_scale_pos_weight(y_train)

        # Entrenar modelo del fold — try/except para tolerar crashes de XGBoost
        # en Python 3.14 con datasets grandes en ciertos folds
        try:
            params_fold = {**PARAMS_XGBOOST, "scale_pos_weight": spw}
            modelo_fold = XGBClassifier(**params_fold)
            modelo_fold.fit(X_train, y_train, verbose=False)

            # Probabilidades de salida
            y_proba = modelo_fold.predict_proba(X_test)[:, 1]
            y_pred  = (y_proba >= UMBRAL_RIESGO_MEDIO).astype(int)

            # Métricas del fold
            auc_roc  = roc_auc_score(y_test, y_proba)
            avg_prec = average_precision_score(y_test, y_proba)
            prec     = precision_score(y_test, y_pred, zero_division=0)
            rec      = recall_score(y_test, y_pred, zero_division=0)
            f1       = f1_score(y_test, y_pred, zero_division=0)

            resultado = {
                "fold":                fold_num,
                "periodo_train_inicio": periodos_train[0],
                "periodo_train_fin":    periodos_train[-1],
                "periodo_test_inicio":  periodos_test[0],
                "periodo_test_fin":     periodos_test[-1],
                "n_train":             len(df_train_fold),
                "n_test":              len(df_test_fold),
                "n_salidas_test":      int(y_test.sum()),
                "auc_roc":             round(auc_roc, 4),
                "avg_precision":       round(avg_prec, 4),
                "precision":           round(prec, 4),
                "recall":              round(rec, 4),
                "f1":                  round(f1, 4),
                "scale_pos_weight":    spw,
            }
            resultados_folds.append(resultado)

            print(f"  Fold {fold_num:>2}  |  Train: {periodos_train[0]}-{periodos_train[-1]} "
                  f"({len(df_train_fold):>7,} reg)  |  "
                  f"Test: {periodos_test[0]}-{periodos_test[-1]}  |  "
                  f"AUC-ROC: {auc_roc:.4f}  |  Avg-Prec: {avg_prec:.4f}")

        except Exception as e:
            print(f"  Fold {fold_num:>2}  |  OMITIDO — error en entrenamiento: {e}")

        finally:
            # Liberar memoria entre folds
            del X_train, X_test, y_train, y_test
            gc.collect()

    df_metricas = pd.DataFrame(resultados_folds)

    if len(df_metricas) == 0:
        raise RuntimeError("No se generaron folds de validación. "
                           "Revise los datos de entrada.")

    print(f"\n  Resumen de validación cruzada ({fold_num} folds):")
    print(f"    AUC-ROC promedio      : {df_metricas['auc_roc'].mean():.4f}"
          f"  ±{df_metricas['auc_roc'].std():.4f}")
    print(f"    Avg Precision promedio: {df_metricas['avg_precision'].mean():.4f}"
          f"  ±{df_metricas['avg_precision'].std():.4f}")
    print(f"    Recall promedio       : {df_metricas['recall'].mean():.4f}")
    print(f"    F1 promedio           : {df_metricas['f1'].mean():.4f}")

    return df_metricas


# =============================================================================
# ENTRENAMIENTO DEL MODELO FINAL
# =============================================================================

def entrenar_modelo_final(df: pd.DataFrame, features: list) -> XGBClassifier:
    """
    Entrena el modelo XGBoost final usando TODOS los datos históricos.
    (Excluye el último período, que se usa para scoring.)
    """
    print("\nPASO 3 — Entrenando modelo final sobre todos los datos históricos")

    X = df[features]
    y = df[TARGET]

    spw = calcular_scale_pos_weight(y)
    print(f"  scale_pos_weight (ajuste desbalanceo): {spw}")

    params_final = {**PARAMS_XGBOOST, "scale_pos_weight": spw}
    modelo = XGBClassifier(**params_final)
    modelo.fit(X, y, verbose=False)

    print(f"  Modelo entrenado con {len(features)} features y {len(X):,} registros.")
    return modelo


# =============================================================================
# GRÁFICOS E IMPORTANCIA DE VARIABLES
# =============================================================================

def guardar_importancia_variables(
    modelo: XGBClassifier,
    features: list,
    ruta_csv: Path,
) -> pd.DataFrame:
    """
    Extrae, ordena y guarda la importancia de variables del modelo.
    Genera gráfico de barras horizontal.
    """
    print("\nPASO 4 — Calculando importancia de variables")

    importancias = modelo.feature_importances_
    df_imp = pd.DataFrame({
        "feature":    features,
        "importancia": importancias,
    }).sort_values("importancia", ascending=False).reset_index(drop=True)

    df_imp["rank"] = df_imp.index + 1

    # Guardar CSV
    df_imp.to_csv(ruta_csv, index=False, encoding="utf-8-sig")
    print(f"  Guardado en: {ruta_csv}")

    # Top 20 features
    print("\n  Top 15 variables más importantes:")
    for _, row in df_imp.head(15).iterrows():
        bar = "#" * int(row["importancia"] * 400)
        print(f"    {row['rank']:>2}. {row['feature']:<35} {row['importancia']:.4f}  {bar}")

    # Gráfico
    fig, ax = plt.subplots(figsize=(10, 8))
    top20 = df_imp.head(20)
    ax.barh(top20["feature"][::-1], top20["importancia"][::-1], color="#2563EB")
    ax.set_xlabel("Importancia (Gain)")
    ax.set_title("Top 20 Variables Más Importantes — Modelo Riesgo de Rotación")
    ax.tick_params(axis="y", labelsize=9)
    plt.tight_layout()
    ruta_grafico = ARCHIVO_PLOT_IMPORTANCIA
    fig.savefig(ruta_grafico, dpi=150)
    plt.close()
    print(f"  Gráfico guardado en: {ruta_grafico}")

    return df_imp


def guardar_metricas_cv(df_metricas: pd.DataFrame, ruta_csv: Path) -> None:
    """Guarda métricas de validación cruzada y genera gráfico de AUC por fold."""
    df_metricas.to_csv(ruta_csv, index=False, encoding="utf-8-sig")
    print(f"  Métricas CV guardadas en: {ruta_csv}")

    # Gráfico de AUC-ROC por fold
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(df_metricas["fold"], df_metricas["auc_roc"],
            marker="o", color="#16A34A", label="AUC-ROC")
    ax.plot(df_metricas["fold"], df_metricas["avg_precision"],
            marker="s", color="#DC2626", linestyle="--", label="Avg Precision")
    ax.axhline(df_metricas["auc_roc"].mean(), color="#16A34A", linestyle=":", alpha=0.5)
    ax.axhline(df_metricas["avg_precision"].mean(), color="#DC2626", linestyle=":", alpha=0.5)
    ax.set_xlabel("Fold (Walk-Forward)")
    ax.set_ylabel("Métrica")
    ax.set_title("Validación Cruzada Temporal — AUC-ROC y Average Precision por Fold")
    ax.legend()
    ax.set_ylim(0, 1)
    plt.tight_layout()
    ruta_grafico = ARCHIVO_PLOT_CV
    fig.savefig(ruta_grafico, dpi=150)
    plt.close()
    print(f"  Gráfico CV guardado en: {ruta_grafico}")


# =============================================================================
# ENTRENAMIENTO POR ENTIDAD
# =============================================================================

def entrenar_modelos_por_entidad(
    df_train: pd.DataFrame,
    features: list,
) -> tuple[dict, pd.DataFrame]:
    """
    Entrena un modelo XGBoost independiente por cada entidad (Área de nómina).

    Lógica:
      - Entidades con suficientes datos (>= MIN_REGISTROS_ENTIDAD y >= MIN_SALIDAS_ENTIDAD)
        reciben su propio modelo entrenado con walk-forward CV.
      - Entidades pequeñas usan el modelo de ENTIDAD_FALLBACK.

    Retorna:
      modelos_dict : {nombre_entidad: {"modelo": ..., "features": ...,
                                       "n_train": ..., "n_salidas": ...,
                                       "auc_roc_prom": ..., "fallback": bool}}
      df_metricas  : DataFrame con métricas de CV por entidad y fold
    """
    print(f"\n{'=' * 60}")
    print("  ENTRENAMIENTO POR ENTIDAD")
    print(f"{'=' * 60}")

    entidades = df_train[COL_ENTIDAD].unique()
    modelos_dict   = {}
    todas_metricas = []

    for entidad in sorted(entidades):
        df_ent = df_train[df_train[COL_ENTIDAD] == entidad].copy()
        n_reg    = len(df_ent)
        n_salidas = int(df_ent[TARGET].sum())

        print(f"\n  Entidad: {entidad}")
        print(f"    Registros: {n_reg:,}  |  Salidas: {n_salidas:,}")

        # Entidad con datos insuficientes -> fallback
        if n_reg < MIN_REGISTROS_ENTIDAD or n_salidas < MIN_SALIDAS_ENTIDAD:
            print(f"    Datos insuficientes -> usara modelo de '{ENTIDAD_FALLBACK}'")
            modelos_dict[entidad] = {
                "modelo":      None,
                "features":    features,
                "n_train":     n_reg,
                "n_salidas":   n_salidas,
                "auc_roc_prom": None,
                "fallback":    True,
                "fallback_de": ENTIDAD_FALLBACK,
            }
            continue

        # Validación cruzada temporal para esta entidad
        print(f"    Entrenando modelo propio...")
        try:
            df_metricas_ent = validacion_cruzada_temporal(df_ent, features)
            df_metricas_ent["entidad"] = entidad
            todas_metricas.append(df_metricas_ent)
            auc_prom = round(df_metricas_ent["auc_roc"].mean(), 4)
        except Exception as e:
            print(f"    CV fallida ({e}) -> usando fallback '{ENTIDAD_FALLBACK}'")
            modelos_dict[entidad] = {
                "modelo": None, "features": features,
                "n_train": n_reg, "n_salidas": n_salidas,
                "auc_roc_prom": None, "fallback": True, "fallback_de": ENTIDAD_FALLBACK,
            }
            continue

        # Modelo final para esta entidad
        modelo_ent = entrenar_modelo_final(df_ent, features)
        print(f"    AUC-ROC promedio CV: {auc_prom:.4f}")

        modelos_dict[entidad] = {
            "modelo":      modelo_ent,
            "features":    features,
            "n_train":     n_reg,
            "n_salidas":   n_salidas,
            "auc_roc_prom": auc_prom,
            "fallback":    False,
            "fallback_de": None,
        }

    # Asignar modelo de fallback a las entidades pequeñas
    modelo_fallback = modelos_dict.get(ENTIDAD_FALLBACK, {}).get("modelo")
    for entidad, info in modelos_dict.items():
        if info["fallback"] and modelo_fallback is not None:
            info["modelo"] = modelo_fallback

    df_todas_metricas = pd.concat(todas_metricas, ignore_index=True) if todas_metricas else pd.DataFrame()
    return modelos_dict, df_todas_metricas


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 60)
    print("  ENTRENAMIENTO DEL MODELO — RIESGO DE ROTACIÓN")
    print("=" * 60)

    # 1. Cargar datos procesados
    print(f"\nPASO 1 — Cargando datos procesados desde {ARCHIVO_PROCESADOS.name}")
    if not ARCHIVO_PROCESADOS.exists():
        raise FileNotFoundError(
            f"No se encontró {ARCHIVO_PROCESADOS}.\n"
            "Ejecute primero: python 01_preparacion_datos.py"
        )
    df_full = pd.read_parquet(ARCHIVO_PROCESADOS)
    print(f"  {len(df_full):,} registros cargados")

    # Separar datos de entrenamiento (excluir último período)
    ultimo_periodo = df_full["periodo"].max()
    df_train_raw = df_full[df_full["periodo"] < ultimo_periodo].copy()

    # Excluir registros de jubilaciones, despidos, muertes y vencimientos
    # (no son predecibles ni accionables -> introducen ruido en el modelo)
    if "excluir_training" in df_train_raw.columns:
        n_antes  = len(df_train_raw)
        df_train = df_train_raw[df_train_raw["excluir_training"] == 0].copy()
        n_excl   = n_antes - len(df_train)
        print(f"  Registros excluidos (jubilaciones/despidos/etc.): {n_excl:,}")
    else:
        df_train = df_train_raw

    # Usar TARGET_MODELO (salio_voluntario) si está disponible; si no, TARGET original
    target_activo = TARGET_MODELO if TARGET_MODELO in df_train.columns else TARGET
    if target_activo == TARGET_MODELO:
        print(f"  Target de entrenamiento: '{TARGET_MODELO}' (salidas voluntarias)")
    else:
        print(f"  Target de entrenamiento: '{TARGET}' (original — Ceses no disponible)")

    # Reasignar TARGET en el DataFrame para que el resto del código lo use
    df_train[TARGET] = df_train[target_activo]

    print(f"  Datos de entrenamiento netos: {len(df_train):,} registros")
    n_pos = df_train[TARGET].sum()
    n_neg = (df_train[TARGET] == 0).sum()
    print(f"  Distribución target: {n_neg:,} se quedaron / {n_pos:,} salidas voluntarias")

    # Identificar features disponibles
    features = features_disponibles(df_train)
    print(f"  Features del modelo: {len(features)}")

    # 2. Entrenamiento por entidad
    modelos_dict, df_metricas = entrenar_modelos_por_entidad(df_train, features)

    # 3. Importancia de variables — usar el modelo de la entidad principal (mayor n_train)
    entidad_principal = max(
        (e for e, v in modelos_dict.items() if not v["fallback"]),
        key=lambda e: modelos_dict[e]["n_train"],
    )
    modelo_principal = modelos_dict[entidad_principal]["modelo"]
    print(f"\nImportancia de variables desde entidad principal: {entidad_principal}")
    df_importancia = guardar_importancia_variables(
        modelo_principal, features, ARCHIVO_IMPORTANCIA
    )

    # 4. Guardar métricas CV (con columna entidad)
    if not df_metricas.empty:
        guardar_metricas_cv(df_metricas, ARCHIVO_METRICAS)
    else:
        print("  Advertencia: no se generaron métricas de CV.")

    # 5. Guardar modelos por entidad
    print(f"\nGuardando modelos por entidad en: {ARCHIVO_MODELOS_ENTIDAD}")
    joblib.dump(
        {
            "modelos":              modelos_dict,
            "features":             features,
            "ultimo_periodo_train": int(ultimo_periodo) - 1,
            "col_entidad":          COL_ENTIDAD,
            "entidad_fallback":     ENTIDAD_FALLBACK,
        },
        ARCHIVO_MODELOS_ENTIDAD,
    )
    print(f"  Modelos guardados exitosamente.")

    # 6. Guardar también modelo global como fallback (compatibilidad)
    print(f"Guardando modelo global en: {ARCHIVO_MODELO}")
    modelo_global = entrenar_modelo_final(df_train, features)
    joblib.dump(
        {"modelo": modelo_global, "features": features,
         "ultimo_periodo_train": int(ultimo_periodo) - 1},
        ARCHIVO_MODELO,
    )

    # 7. Resumen
    print(f"\n{'=' * 60}")
    print("RESUMEN DEL MODELO POR ENTIDAD")
    print(f"{'=' * 60}")
    for entidad, info in modelos_dict.items():
        estado = f"fallback -> {info['fallback_de']}" if info["fallback"] else f"AUC-ROC: {info['auc_roc_prom']:.4f}"
        print(f"  {entidad:<30} | {info['n_train']:>6,} reg | {info['n_salidas']:>4} salidas | {estado}")
    if not df_metricas.empty:
        print(f"\n  AUC-ROC global promedio: {df_metricas['auc_roc'].mean():.4f}"
              f"  ±{df_metricas['auc_roc'].std():.4f}")
    print(f"  Features usadas: {len(features)}")
    print(f"\n  Entrenamiento del modelo completado exitosamente.")


if __name__ == "__main__":
    main()
