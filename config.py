"""
config.py — Configuración centralizada del proyecto
====================================================
Todas las rutas, nombres de columnas, listas de features
y parámetros del modelo se definen aquí.
Editar este archivo si cambian nombres de columnas o rutas.
"""

from pathlib import Path

# =============================================================================
# RUTAS DEL PROYECTO  (usa Path de pathlib → funciona en Windows y Linux)
# =============================================================================
# BASE_DIR se resuelve automáticamente desde la ubicación de este archivo.
# Funciona sin cambios al copiar la carpeta ML_DOT a otro equipo o ruta.
BASE_DIR = Path(__file__).resolve().parent

# ── Datos de entrada ─────────────────────────────────────────────────────────
DIR_RAW        = BASE_DIR / "data" / "raw"
DIR_REFERENCIA = BASE_DIR / "data" / "referencia"
DIR_PROCESADOS = BASE_DIR / "data" / "procesados"

ARCHIVO_DATOS        = DIR_RAW        / "historial_dotacion.xlsx"
ARCHIVO_CESES        = DIR_RAW        / "Ceses.xlsx"
ARCHIVO_DESC_CARGOS  = DIR_RAW        / "Descripcion_cargos.xlsx"
ARCHIVO_EVALUACIONES = DIR_RAW        / "evaluacion_desempeño.xlsx"
ARCHIVO_MERCADO_LAB  = DIR_REFERENCIA / "mercado_laboral.csv"
ARCHIVO_PROCESADOS   = DIR_PROCESADOS / "datos_procesados.parquet"

# ── Artefactos del modelo ────────────────────────────────────────────────────
DIR_MODELS    = BASE_DIR / "models"

ARCHIVO_MODELO          = DIR_MODELS / "modelo_xgboost.joblib"         # modelo global (fallback)
ARCHIVO_MODELOS_ENTIDAD = DIR_MODELS / "modelos_por_entidad.joblib"    # dict de modelos por entidad
ARCHIVO_ENCODERS        = DIR_MODELS / "label_encoders.joblib"

# Columna que define la entidad para entrenar modelos separados
COL_ENTIDAD = "Área de nómina"

# Umbrales mínimos para entrenar modelo propio por entidad
# Entidades con menos datos usarán ENTIDAD_FALLBACK
MIN_REGISTROS_ENTIDAD = 1000
MIN_SALIDAS_ENTIDAD   = 50

# Entidad que se usa como modelo de respaldo para entidades pequeñas
ENTIDAD_FALLBACK = "Rol General Filiales"

# ── Outputs para Power BI ────────────────────────────────────────────────────
DIR_OUTPUTS = BASE_DIR / "outputs"

ARCHIVO_METRICAS    = DIR_OUTPUTS / "metricas_modelo.csv"
ARCHIVO_IMPORTANCIA = DIR_OUTPUTS / "importancia_variables.csv"
ARCHIVO_SCORES      = DIR_OUTPUTS / "scores_mensuales.csv"
ARCHIVO_CARGOS      = DIR_OUTPUTS / "cargos_criticos.csv"
ARCHIVO_REPORTE     = DIR_OUTPUTS / "reporte_riesgo_mensual.xlsx"

# Gráficos generados por el pipeline
ARCHIVO_PLOT_IMPORTANCIA = DIR_OUTPUTS / "importancia_variables.png"
ARCHIVO_PLOT_CV          = DIR_OUTPUTS / "metricas_cv.png"
ARCHIVO_PLOT_CARGOS      = DIR_OUTPUTS / "mapa_cargos_criticos.png"

# Crear directorios si no existen (se ejecuta al importar config)
for _dir in [DIR_RAW, DIR_REFERENCIA, DIR_PROCESADOS, DIR_MODELS, DIR_OUTPUTS]:
    _dir.mkdir(parents=True, exist_ok=True)

# =============================================================================
# CONEXIÓN POSTGRESQL
# =============================================================================
# Credenciales del servidor local people_analytics.
# Para producción: reemplazar por variables de entorno o archivo .env
import os as _os

POSTGRES_CONFIG = {
    "host":     _os.getenv("PG_HOST",     "localhost"),
    "port":     int(_os.getenv("PG_PORT", "5432")),
    "dbname":   _os.getenv("PG_DBNAME",   "people_analytics"),
    "user":     _os.getenv("PG_USER",     "postgres"),
    "password": _os.getenv("PG_PASSWORD", ""),   # definir en variable de entorno o .env
}

# Nombres de las tablas en PostgreSQL
PG_TABLA_SCORES   = "ml_riesgo_scores"      # scores por empleado (histórico mensual)
PG_TABLA_CARGOS   = "ml_cargos_criticos"    # criticidad de cargos por período
PG_TABLA_METRICAS = "ml_metricas_modelo"    # métricas de CV del modelo

# =============================================================================
# COLUMNAS CLAVE DEL EXCEL
# =============================================================================
COL_ID_EMPLEADO   = "Número de personal"   # Identificador único del empleado (nombre en historial)
COL_SAP           = "Cód SAP"              # Número SAP del empleado (clave numérica para joins)
COL_MES_NUM       = "mes"                  # Número de mes (1-12)
COL_MES_NOMBRE    = "Mes"                  # Nombre del mes (Enero, Febrero…)
COL_ANIO          = "Año"                  # Año (2017-2026)
COL_ANTIGUEDAD    = "antigüedad"           # Antigüedad en años
COL_EDAD          = "edad"                 # Edad en años
COL_FECHA_INGRESO = "Fecha Ingreso"        # Fecha de contratación
COL_FECHA_NAC     = "Fecha nac."           # Fecha de nacimiento
COL_FUNCION       = "Función"              # Cargo / función del empleado
COL_RUT           = "RUT"                  # RUT chileno (referencia, no se usa como feature)
COL_NOMBRE_SUP    = "Nombre del superior (GO)"

# Columnas salariales del historial
COL_CC1           = "CC1"                  # Renta actual en pesos
COL_PROMEDIO      = "Promedio"             # Promedio de banda salarial del cargo
COL_BANDA         = "Respecto a Banda"     # Posición relativa en banda salarial

# Valores especiales en columnas salariales que indican exclusión del modelo
# - "Rol Privado": cargos directivos administrados externamente → siempre excluidos
# - "En proceso" : banda salarial no valorada aún → excluidos hasta que el Excel se actualice
VALORES_EXCLUIR_SALARIAL = ["Rol Privado", "En proceso"]

# =============================================================================
# COLUMNAS CLAVE DE CESES
# =============================================================================
COL_CESES_NUM_PERS = "N\xba pers."          # Número SAP del empleado en Ceses (Nº pers.)
COL_CESES_NOMBRE   = "Número de personal"  # Nombre del empleado en Ceses
COL_CESES_CAUSAL   = "Causal"              # Voluntaria / Involuntaria
COL_CESES_MOTIVO   = "Motivo de la medida" # Artículo legal del cese
COL_CESES_ANIO     = "Año"                 # Año del cese

# Clasificación de motivos de cese
# Voluntarios: el empleado eligió irse (renuncia, mutuo acuerdo)
CAUSALES_VOLUNTARIAS = {"voluntaria", "Voluntaria"}
# Involuntarios: la empresa decidió (necesidades empresa, desahucio)
CAUSALES_INVOLUNTARIAS = {"Involuntaria", "involuntaria"}

# Motivos que se EXCLUYEN del entrenamiento (no predecibles ni accionables)
# Se busca coincidencia parcial (lower) en el texto del motivo
# OJO: Art. 159 N°2 = Renuncia voluntaria → NO excluir
#      Art. 159 N°3 = Muerte              → excluir
#      Art. 159 N°4 = Vencimiento contrato → excluir
MOTIVOS_EXCLUIR = [
    "renuncia voluntaria (por pensi",   # jubilación/pensión — renuncian para jubilar
    "nuevo jubilado",
    "jubilad",                          # cualquier variante de jubilado
    "art. 159 n\xba 3",                 # muerte del trabajador
    "art. 159 n\xba 4",                 # vencimiento de contrato
    "art. 159 n 3",
    "art. 159 n 4",
    "vencimiento del",                  # vencimiento de contrato (variante texto)
    "t\xe9rmino de pr\xe1ctica",        # término de práctica
    "pr\xe1ctica",                      # práctica general
    "muerte",
]

# =============================================================================
# VARIABLES OBJETIVO
# =============================================================================
# Target original (cualquier tipo de salida detectada posicionalmente)
TARGET = "salio"
# Target mejorado: solo salidas voluntarias → el modelo predice esto
TARGET_MODELO = "salio_voluntario"

# =============================================================================
# COLUMNAS CATEGÓRICAS A CODIFICAR
# =============================================================================
COLS_CATEGORICAS = [
    "Clase de contrato",
    # "Grupo de personal" excluida: solo 2 categorías, información contenida en Clase de contrato
    # "Clase Contrato 2" excluida: redundante con Clase de contrato + Grupo de personal
    # "Clave de sexo" excluida: baja varianza adicional dado Función y Área de personal
    # "División de personal" excluida: 56 categorías, información capturada por Gerencia/Subgerencia
    # "Área de nómina" excluida: con modelos por entidad es constante dentro de cada
    # grupo (cero varianza) → sin valor predictivo. Era el 33% de importancia global
    # porque los modelos eran uno solo para las 3 entidades con tasas muy distintas.
    "Función",
    "Gerencia",
    # "Subgerencia" excluida: información contenida en Gerencia (Gerencia tiene 29 valores,
    # Subgerencia 120 — el nivel Subgerencia aporta ruido sin señal adicional relevante)
    "Área de personal",
    # "Categoria" excluida: 668 categorías únicas, casi equivalente a Función (1251).
    # Alta cardinalidad sin valor adicional cuando Función ya está en el modelo.
    # "Respecto a Banda" excluida: ya está representada semánticamente como
    # posicion_banda_enc (0=bajo Q1 … 3=sobre Q3) en FEATURES_SALARIALES.
    # Incluirla aquí duplica la variable con un label encoding sin orden.
    "Sindicato",
    "Sociedad",
]

# =============================================================================
# FEATURES DEL MODELO
# =============================================================================
FEATURES_NUMERICAS = [
    "antiguedad_anios",     # Antigüedad calculada en años decimales
    "edad_anios",           # Edad en años
    "meses_en_empresa",     # Meses desde Fecha Ingreso hasta el período
    "mes_num",              # Mes numérico (1-12) — estacionalidad
    "trimestre",            # Trimestre (1-4)
    "es_fin_anio",          # 1 si mes es Nov o Dic
    "es_inicio_anio",       # 1 si mes es Ene o Feb
]

# Features salariales (creadas en script 01 desde columnas CC1 y banda)
FEATURES_SALARIALES = [
    "posicion_banda_enc",           # Posición en banda: 0=bajo Q1, 1=entre Q1-prom, 2=entre prom-Q3, 3=sobre Q3
    "ratio_salario_mercado",        # CC1 / Promedio del cargo (< 1.0 = bajo el promedio interno)
    "variacion_salario_12m",        # Variación porcentual del sueldo en los últimos 12 meses
    "meses_sin_aumento",            # Meses consecutivos sin cambio de sueldo (estancamiento)
    "esta_bajo_banda",              # 1 si CC1 está bajo el Q1 de la banda salarial del cargo
    "presion_fuga_externa",         # demanda_mercado × (meses_sin_aumento/24): alta demanda externa + estancamiento salarial
    "salario_bajo_y_estancado",     # 1 si bajo/igual al promedio banda Y más de 12 meses sin reajuste real
]

# Features de descripción de cargo (creadas en script 01 desde Descripcion_cargos.xlsx)
FEATURES_DESCRIPCION = [
    "experiencia_requerida_anios",  # Años de experiencia requeridos por el cargo
    "familia_cargo_enc",            # Familia del cargo codificada (TI, Legal, Eléctrico, etc.)
    "demanda_mercado",              # Índice de demanda laboral externa por familia (0-1, mercado_laboral.csv)
    "presion_mercado_salarial",     # demanda_mercado / ratio_salario_mercado: alta demanda externa + bajo salario relativo interno
    "movilidad_mercado",            # demanda_mercado × (1 - tenure/10años): empleados nuevos en cargos demandados son más propensos a ser captados
]

# Features de evaluación de desempeño (creadas en script 01 desde evaluacion_desempeño.xlsx)
# Regla temporal: eval año N → disponible desde enero N+1 (sin data leakage)
# Períodos 2017-2022: NaN (XGBoost los maneja nativamente)
FEATURES_EVALUACION = [
    "nota_ultimo_eval",             # Nota de la evaluación más reciente disponible (1-5)
    "nota_promedio_hist",           # Promedio de todas las evaluaciones disponibles
    "nota_vs_empresa",              # nota_ultimo - media empresa (>0 = sobre promedio)
    "variacion_nota_1a",            # Cambio vs evaluación anterior (+ mejora, - declive)
    "tendencia_eval",               # Pendiente lineal de las notas (+ mejorando, - bajando)
    "tiene_evaluacion",             # 1 si tiene evaluación disponible, 0 si no
    "desempenio_alto_sin_aumento",  # 1 si sobre media empresa Y más de 6 meses sin aumento salarial
]

# Columnas codificadas (se añaden sufijo _enc en el script 01)
FEATURES_CATEGORICAS_ENC = [col + "_enc" for col in COLS_CATEGORICAS]

# Lista completa de features para el modelo
FEATURES_MODELO = (
    FEATURES_NUMERICAS
    + FEATURES_SALARIALES
    + FEATURES_DESCRIPCION
    + FEATURES_EVALUACION
    + FEATURES_CATEGORICAS_ENC
)

# =============================================================================
# PARÁMETROS DEL MODELO XGBoost
# =============================================================================
RANDOM_STATE = 42

# Umbral mínimo de incremento salarial para considerar un reajuste real (no IPC/ruido)
# Un cambio de CC1 < 3% entre meses se trata como variación rutinaria (IPC, descuentos
# voluntarios que terminan, horas extras, etc.) y NO reinicia el contador meses_sin_aumento.
UMBRAL_REAJUSTE_SALARIAL = 0.03   # 3% hacia arriba

# Umbrales de clasificación de riesgo — basados en percentil DENTRO de cada entidad
# Umbrales de clasificación de riesgo (probabilidad absoluta del modelo)
#   >= UMBRAL_RIESGO_ALTO  -> Riesgo Alto   (40% - 100%)
#   >= UMBRAL_RIESGO_MEDIO -> Riesgo Medio  (10% -  39.99%)
#   <  UMBRAL_RIESGO_MEDIO -> Riesgo Bajo   ( 0% -   9.99%)
UMBRAL_RIESGO_ALTO  = 0.40
UMBRAL_RIESGO_MEDIO = 0.10

PCT_RIESGO_ALTO  = 0.75   # no usado (clasificacion por percentil desactivada)
PCT_RIESGO_MEDIO = 0.50

# Hiperparámetros XGBoost (scale_pos_weight se calcula dinámicamente)
PARAMS_XGBOOST = {
    "n_estimators":     300,
    "max_depth":        6,
    "learning_rate":    0.05,
    "subsample":        0.8,
    "colsample_bytree": 0.8,
    "min_child_weight": 5,
    "gamma":            1,
    "reg_alpha":        0.1,
    "reg_lambda":       1.0,
    "random_state":     RANDOM_STATE,
    "n_jobs":           1,    # n_jobs=-1 causa crash en Python 3.14 con datos reales
    "eval_metric":      "auc",
    "verbosity":        0,
}

# Validación cruzada temporal
MESES_TEST_POR_FOLD = 6   # Cada fold valida 6 meses consecutivos
MIN_MESES_ENTRENAMIENTO = 24  # Mínimo de meses para empezar a validar
MAX_MESES_TRAIN_CV = 48   # Ventana deslizante: máximo 48 meses (4 años) de train por fold
                           # Evita crashes por tamaño creciente y prioriza datos recientes

# =============================================================================
# PARÁMETROS DE CARGOS CRÍTICOS
# =============================================================================
# Pesos para el índice de criticidad (deben sumar 1.0)
#
# Estructura:
#   tasa_salida       (0.30) — probabilidad histórica de que el cargo quede vacante
#   volatilidad_equipo(0.15) — equipos jóvenes son más inestables
#   reemplazabilidad  (0.45) — qué tan difícil es cubrir el puesto si alguien se va
#                              (sub-índice: cobertura interna 55% + escasez externa 45%)
#   demanda_mercado   (0.10) — presión de fuga: cuántas empresas compiten por el perfil
#
PESO_TASA_SALIDA        = 0.30   # Tasa histórica de salida voluntaria
PESO_VOLATILIDAD_EQUIPO = 0.15   # Equipos jóvenes → más volátiles
PESO_REEMPLAZABILIDAD   = 0.45   # Dificultad de reemplazo rápido (interno + externo)
PESO_DEMANDA_MERCADO    = 0.10   # Demanda laboral externa: presión de fuga

# Antigüedad mínima (años) para que una persona del mismo cargo
# sea considerada como sucesor/reemplazante interno viable.
UMBRAL_ANTIGUEDAD_SUCESOR = 2.0

# Percentiles para clasificación de criticidad de cargos
PERCENTIL_CRITICO         = 75   # >= p75 → "Critico" (clasificacion binaria)
PERCENTIL_MEDIA_CRITICIDAD = 50  # p50-p75 → "Media criticidad" (semáforo)
                                  # < p50   → "Baja criticidad"
                                  # >= p75  → "Alta criticidad"
