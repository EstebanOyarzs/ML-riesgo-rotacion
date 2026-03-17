"""
01_preparacion_datos.py
=======================
Script de preparación de datos para el modelo de riesgo de rotación.

Pasos:
  1. Carga el archivo Excel historial_dotacion.xlsx
  2. Crea una columna de período temporal (YYYYMM)
  3. Detecta salidas históricas:
       un empleado "salió" si aparece en el período T pero NO en T+1
  3b. Enriquece el target con Ceses.xlsx:
       - salio_voluntario   → renuncia, mutuo acuerdo (TARGET_MODELO del modelo)
       - salio_involuntario → necesidades empresa, desahucio (se excluye del entrenamiento)
       - excluir_training   → jubilaciones, muertes, vencimientos (se excluye del entrenamiento)
  4. Construye features numéricas, temporales y categóricas
  4d. Features salariales: posición en banda, ratio vs mercado, variación y estancamiento
  4e. Features de descripción de cargo: experiencia requerida, familia de cargo
  4f. Feature de demanda de mercado laboral externo (mercado_laboral.csv)
  4g. Features de evaluación de desempeño (evaluacion_desempeño.xlsx)
  5. Guarda datos procesados en formato Parquet (más rápido que Excel)
  6. Guarda diccionario de encoders para reutilizar en scoring
"""

import pandas as pd
import numpy as np
from pathlib import Path
import warnings
import joblib

warnings.filterwarnings("ignore")

from utils_cargos import cargar_descripcion_cargos, enriquecer_funciones
from utils_evaluaciones import enriquecer_con_evaluaciones

# Importar configuración centralizada
from config import (
    ARCHIVO_DATOS, ARCHIVO_CESES, ARCHIVO_PROCESADOS, ARCHIVO_ENCODERS,
    ARCHIVO_MERCADO_LAB,
    COL_ID_EMPLEADO, COL_SAP, COL_MES_NUM, COL_ANIO,
    COL_ANTIGUEDAD, COL_EDAD, COL_FECHA_INGRESO, COL_FECHA_NAC,
    COL_FUNCION, COL_CC1, COL_PROMEDIO, COL_BANDA,
    TARGET, TARGET_MODELO, COLS_CATEGORICAS,
    COL_CESES_NUM_PERS, COL_CESES_CAUSAL, COL_CESES_MOTIVO, COL_CESES_ANIO,
    CAUSALES_VOLUNTARIAS, CAUSALES_INVOLUNTARIAS, MOTIVOS_EXCLUIR,
    VALORES_EXCLUIR_SALARIAL, UMBRAL_REAJUSTE_SALARIAL,
)


# =============================================================================
# FUNCIONES AUXILIARES
# =============================================================================

def siguiente_periodo(p: int) -> int:
    """
    Dado un período en formato YYYYMM, retorna el período del mes siguiente.
    Ejemplo: 202312 → 202401
    """
    anio = p // 100
    mes  = p % 100
    if mes == 12:
        return (anio + 1) * 100 + 1
    return anio * 100 + (mes + 1)


def limpiar_nombres_columnas(df: pd.DataFrame) -> pd.DataFrame:
    """Elimina espacios al inicio/final de los nombres de columnas."""
    df.columns = df.columns.str.strip()
    return df


def limpiar_valores_texto(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza valores en columnas de texto: strip, 'nan' → NaN."""
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].astype(str).str.strip()
        df[col] = df[col].replace({"nan": np.nan, "None": np.nan, "": np.nan})
    return df


# =============================================================================
# 1. CARGA DE DATOS
# =============================================================================

def cargar_datos() -> pd.DataFrame:
    """Carga el archivo Excel de dotación histórica."""
    separador = "=" * 60
    print(f"\n{separador}")
    print("PASO 1 — Cargando datos desde Excel")
    print(f"{separador}")
    print(f"Archivo : {ARCHIVO_DATOS}")

    if not ARCHIVO_DATOS.exists():
        raise FileNotFoundError(
            f"No se encontró el archivo: {ARCHIVO_DATOS}\n"
            "Verifique que 'historial_dotacion.xlsx' esté en la carpeta del proyecto."
        )

    # Intentar calamine (rápido); si falla, usar openpyxl como respaldo
    try:
        df = pd.read_excel(
            ARCHIVO_DATOS,
            engine="calamine",
            dtype={COL_ID_EMPLEADO: str},
        )
    except Exception as e_cal:
        print(f"  calamine falló ({e_cal}), usando openpyxl...")
        df = pd.read_excel(
            ARCHIVO_DATOS,
            engine="openpyxl",
            dtype={COL_ID_EMPLEADO: str},
        )

    df = limpiar_nombres_columnas(df)
    df = limpiar_valores_texto(df)

    print(f"  Registros cargados : {len(df):>10,}")
    print(f"  Empleados únicos   : {df[COL_ID_EMPLEADO].nunique():>10,}")
    print(f"  Columnas           : {len(df.columns):>10}")

    # Verificar columnas críticas
    columnas_criticas = [COL_ID_EMPLEADO, COL_MES_NUM, COL_ANIO]
    faltantes = [c for c in columnas_criticas if c not in df.columns]
    if faltantes:
        raise ValueError(f"Columnas críticas no encontradas: {faltantes}")

    # -------------------------------------------------------------------------
    # Excluir registros sin datos salariales válidos:
    #   - "Rol Privado" : cargos directivos administrados externamente (siempre excluidos)
    #   - "En proceso"  : banda salarial aún no valorada (excluidos hasta que el Excel
    #                     se actualice; una vez que tengan valores reales, entran solos)
    # El criterio se aplica sobre CC1 (renta): si la renta no es un valor numérico real,
    # el registro no debe participar en el modelo.
    # -------------------------------------------------------------------------
    n_antes = len(df)

    # Construir máscara de exclusión combinando CC1 y Promedio:
    #   - "Rol Privado" aparece en CC1  → directivos administrados externamente
    #   - "En proceso"  aparece en Promedio → banda salarial no valorada aún
    # Nota: cuando el Excel se actualice con valores reales, esas filas dejarán
    # de cumplir la condición y entrarán solas al modelo sin cambios de código.
    mask_excluir = pd.Series(False, index=df.index)

    for col_sal, etiqueta in [(COL_CC1, "CC1"), (COL_PROMEDIO, "Promedio")]:
        if col_sal not in df.columns:
            continue
        col_str = df[col_sal].astype(str).str.strip()
        for valor in VALORES_EXCLUIR_SALARIAL:
            mask_val = col_str == valor
            n_val = mask_val.sum()
            if n_val > 0:
                n_emp = df.loc[mask_val, COL_ID_EMPLEADO].nunique()
                # Solo reportar si aporta registros nuevos (no ya cubiertos)
                nuevos = mask_val & ~mask_excluir
                if nuevos.sum() > 0:
                    print(f"  Excluidos [{valor}] en {etiqueta}: "
                          f"{nuevos.sum():,} registros / {n_emp:,} empleados")
            mask_excluir |= mask_val

    df = df[~mask_excluir].copy()
    n_excluidos = n_antes - len(df)
    print(f"  Total excluidos (Rol Privado + En proceso): {n_excluidos:,} registros")
    print(f"  Registros que continuan al modelo         : {len(df):,}")

    return df


# =============================================================================
# 2. CREACIÓN DE PERÍODO TEMPORAL
# =============================================================================

def crear_periodo(df: pd.DataFrame) -> pd.DataFrame:
    """
    Crea columna 'periodo' (YYYYMM) y 'fecha_periodo' (datetime).
    Elimina filas con año o mes inválidos.
    """
    print("\nPASO 2 — Creando período temporal (YYYYMM)")

    df[COL_ANIO]    = pd.to_numeric(df[COL_ANIO],    errors="coerce")
    df[COL_MES_NUM] = pd.to_numeric(df[COL_MES_NUM], errors="coerce")

    # Eliminar filas con año o mes inválidos
    mask_valido = (
        df[COL_ANIO].between(2000, 2100) &
        df[COL_MES_NUM].between(1, 12)
    )
    n_invalidos = (~mask_valido).sum()
    if n_invalidos > 0:
        print(f"  Advertencia: {n_invalidos} filas con año/mes inválido eliminadas")
    df = df[mask_valido].copy()

    df[COL_ANIO]    = df[COL_ANIO].astype(int)
    df[COL_MES_NUM] = df[COL_MES_NUM].astype(int)

    # Período como entero YYYYMM (útil para comparar y filtrar)
    df["periodo"] = df[COL_ANIO] * 100 + df[COL_MES_NUM]

    # Fecha de inicio del período como datetime (para cálculos de tenure)
    df["fecha_periodo"] = pd.to_datetime(
        df[COL_ANIO].astype(str) + "-"
        + df[COL_MES_NUM].astype(str).str.zfill(2) + "-01"
    )

    periodos_ordenados = sorted(df["periodo"].unique())
    print(f"  Período inicial : {periodos_ordenados[0]}")
    print(f"  Período final   : {periodos_ordenados[-1]}")
    print(f"  Total períodos  : {len(periodos_ordenados)}")

    return df


# =============================================================================
# 3. DETECCIÓN DE SALIDAS (VARIABLE OBJETIVO)
# =============================================================================

def detectar_salidas(df: pd.DataFrame) -> pd.DataFrame:
    """
    Crea la variable objetivo binaria:
      TARGET = 1  → el empleado aparece en período T pero NO en T+1  (salió)
      TARGET = 0  → el empleado sigue en la empresa en T+1            (se quedó)

    El último período global se mantiene en los datos (se usará para scoring),
    pero NO se incluye en el conjunto de entrenamiento del modelo porque no
    sabemos si esos empleados estarán presentes el mes siguiente.
    """
    print("\nPASO 3 — Detectando salidas históricas (variable objetivo)")

    # Conjunto de pares (empleado, período) presentes en los datos
    presencias = set(zip(df[COL_ID_EMPLEADO], df["periodo"]))

    # Período siguiente para cada fila
    df["periodo_siguiente"] = df["periodo"].apply(siguiente_periodo)

    # Target: 1 si el empleado NO aparece en el período siguiente
    def calcular_target(row):
        return 0 if (row[COL_ID_EMPLEADO], row["periodo_siguiente"]) in presencias else 1

    df[TARGET] = df.apply(calcular_target, axis=1).astype(np.int8)

    # Estadísticas (excluyendo el último período donde target es ambiguo)
    ultimo_periodo = df["periodo"].max()
    df_hist = df[df["periodo"] < ultimo_periodo]
    n_total   = len(df_hist)
    n_salidas = df_hist[TARGET].sum()

    print(f"  Último período (reservado para scoring): {ultimo_periodo}")
    print(f"  Registros históricos para entrenamiento: {n_total:,}")
    print(f"  Salidas detectadas : {n_salidas:,}  ({100 * n_salidas / n_total:.2f}%)")
    print(f"  Se quedaron        : {n_total - n_salidas:,}  ({100 * (n_total - n_salidas) / n_total:.2f}%)")

    return df


# =============================================================================
# 4. FEATURES NUMÉRICAS
# =============================================================================

def procesar_features_numericas(df: pd.DataFrame) -> pd.DataFrame:
    """
    Limpia y calcula features numéricas:
      - antiguedad_anios  : antigüedad en años (desde columna original)
      - meses_en_empresa  : calculado desde Fecha Ingreso si está disponible
      - edad_anios        : edad en años (validada)
    """
    print("\nPASO 4a — Procesando features numéricas")

    # --- Antigüedad ---
    df["antiguedad_anios"] = pd.to_numeric(df[COL_ANTIGUEDAD], errors="coerce")

    # Calcular meses desde Fecha Ingreso si la columna existe
    if COL_FECHA_INGRESO in df.columns:
        df[COL_FECHA_INGRESO] = pd.to_datetime(df[COL_FECHA_INGRESO], errors="coerce")
        meses_calc = (
            (df["fecha_periodo"].dt.year  - df[COL_FECHA_INGRESO].dt.year)  * 12
            + (df["fecha_periodo"].dt.month - df[COL_FECHA_INGRESO].dt.month)
        ).clip(lower=0)
        df["meses_en_empresa"] = meses_calc
        # Recalcular antigüedad en años desde Fecha Ingreso donde sea posible
        mask_fecha_ok = df[COL_FECHA_INGRESO].notna()
        df.loc[mask_fecha_ok, "antiguedad_anios"] = (
            df.loc[mask_fecha_ok, "meses_en_empresa"] / 12
        )
    else:
        # Fallback: derivar meses desde la columna de antigüedad
        df["meses_en_empresa"] = (df["antiguedad_anios"] * 12).clip(lower=0)

    # Imputar NAs con mediana
    med_antig = df["antiguedad_anios"].median()
    med_meses = df["meses_en_empresa"].median()
    df["antiguedad_anios"] = df["antiguedad_anios"].fillna(med_antig).clip(lower=0)
    df["meses_en_empresa"]  = df["meses_en_empresa"].fillna(med_meses).clip(lower=0)

    # --- Edad ---
    df["edad_anios"] = pd.to_numeric(df[COL_EDAD], errors="coerce")
    if COL_FECHA_NAC in df.columns:
        df[COL_FECHA_NAC] = pd.to_datetime(df[COL_FECHA_NAC], errors="coerce")
        edad_calc = (df["fecha_periodo"] - df[COL_FECHA_NAC]).dt.days / 365.25
        mask_edad_ok = edad_calc.between(16, 80) & df[COL_FECHA_NAC].notna()
        df.loc[mask_edad_ok, "edad_anios"] = edad_calc[mask_edad_ok]
    med_edad = df["edad_anios"].median()
    df["edad_anios"] = df["edad_anios"].fillna(med_edad).clip(16, 80)

    print(f"  Antigüedad promedio    : {df['antiguedad_anios'].mean():.1f} años")
    print(f"  Meses en empresa prom. : {df['meses_en_empresa'].mean():.0f} meses")
    print(f"  Edad promedio          : {df['edad_anios'].mean():.1f} años")

    return df


# =============================================================================
# 5. FEATURES TEMPORALES (ESTACIONALIDAD)
# =============================================================================

def crear_features_temporales(df: pd.DataFrame) -> pd.DataFrame:
    """
    Crea features que capturan patrones estacionales de rotación.
    """
    print("\nPASO 4b — Creando features de estacionalidad")

    df["mes_num"]        = df[COL_MES_NUM]
    df["trimestre"]      = ((df[COL_MES_NUM] - 1) // 3 + 1).astype(np.int8)
    df["es_fin_anio"]    = df[COL_MES_NUM].isin([11, 12]).astype(np.int8)
    df["es_inicio_anio"] = df[COL_MES_NUM].isin([1, 2]).astype(np.int8)

    return df


# =============================================================================
# 6. CODIFICACIÓN DE VARIABLES CATEGÓRICAS
# =============================================================================

def codificar_categoricas(df: pd.DataFrame) -> tuple:
    """
    Codifica variables categóricas con Label Encoding manual.

    - Rellena NAs con 'DESCONOCIDO'
    - Crea columna <nombre>_enc con enteros
    - Guarda el mapeo de categoría → entero para reutilizarlo en scoring
    - Categorías no vistas (futuras) se mapearán a -1

    Retorna:
      df       : DataFrame con columnas _enc añadidas
      encoders : dict  {nombre_col: {categoria: entero}}
    """
    print("\nPASO 4c — Codificando variables categóricas")

    encoders = {}

    # Solo codificar columnas que existen en el dataset
    cols_disponibles = [c for c in COLS_CATEGORICAS if c in df.columns]
    cols_faltantes   = [c for c in COLS_CATEGORICAS if c not in df.columns]
    if cols_faltantes:
        print(f"  Advertencia: estas columnas no existen en el Excel y se omitirán:")
        for c in cols_faltantes:
            print(f"    - {c}")

    for col in cols_disponibles:
        col_enc = col + "_enc"

        # Normalizar: rellenar NA, convertir a string
        df[col] = df[col].fillna("DESCONOCIDO").astype(str).str.strip()
        df[col] = df[col].replace({"nan": "DESCONOCIDO", "": "DESCONOCIDO"})

        # Crear mapeo ordenado
        categorias = sorted(df[col].unique())
        mapeo = {cat: i for i, cat in enumerate(categorias)}
        encoders[col] = mapeo

        df[col_enc] = df[col].map(mapeo).fillna(-1).astype(np.int16)

        print(f"  {col:<30} : {len(categorias):>4} categorias unicas")

    return df, encoders


# =============================================================================
# 3b. ENRIQUECIMIENTO DEL TARGET CON CESES
# =============================================================================

def cargar_ceses() -> pd.DataFrame:
    """
    Carga Ceses.xlsx (hoja '2014-2025') y clasifica cada desvinculación como:
      - voluntario   : renuncia, mutuo acuerdo
      - involuntario : necesidades empresa, desahucio
      - neutro       : jubilación, muerte, vencimiento, práctica (excluir entrenamiento)
    """
    if not ARCHIVO_CESES.exists():
        print(f"  Advertencia: {ARCHIVO_CESES.name} no encontrado. "
              "Se omite enriquecimiento de target.")
        return None

    df_c = pd.read_excel(
        ARCHIVO_CESES,
        sheet_name="2014-2025",
        header=0,
        engine="calamine",
        dtype={COL_CESES_NUM_PERS: str},
    )
    df_c = limpiar_nombres_columnas(df_c)
    df_c = limpiar_valores_texto(df_c)

    # Normalizar ID SAP: eliminar ".0" y espacios
    df_c[COL_CESES_NUM_PERS] = (
        df_c[COL_CESES_NUM_PERS]
        .astype(str).str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    # Año como entero
    df_c[COL_CESES_ANIO] = pd.to_numeric(df_c[COL_CESES_ANIO], errors="coerce")

    # Eliminar filas sin ID o sin año
    df_c = df_c.dropna(subset=[COL_CESES_NUM_PERS, COL_CESES_ANIO]).copy()
    df_c = df_c[df_c[COL_CESES_NUM_PERS] != "nan"].copy()
    df_c[COL_CESES_ANIO] = df_c[COL_CESES_ANIO].astype(int)

    # Clasificar cada cese
    def clasificar(row):
        causal = str(row.get(COL_CESES_CAUSAL, "")).strip().lower()
        motivo = str(row.get(COL_CESES_MOTIVO, "")).strip().lower()

        # Primero verificar si debe excluirse por motivo específico
        for patron in MOTIVOS_EXCLUIR:
            if patron.lower() in motivo:
                return "neutro"

        # Luego clasificar por causal
        if causal in {c.lower() for c in CAUSALES_VOLUNTARIAS}:
            return "voluntario"
        if causal in {c.lower() for c in CAUSALES_INVOLUNTARIAS}:
            return "involuntario"
        return "desconocido"  # → se trata como voluntario

    df_c["tipo_cese"] = df_c.apply(clasificar, axis=1)

    # Desduplicar por (ID, Año): si un empleado tiene múltiples registros
    # en el mismo año, priorizar: involuntario > voluntario > neutro > desconocido
    prioridad = {"involuntario": 0, "voluntario": 1, "neutro": 2, "desconocido": 3}
    df_c["prioridad"] = df_c["tipo_cese"].map(prioridad).fillna(3)
    df_c = (
        df_c.sort_values("prioridad")
        .drop_duplicates(subset=[COL_CESES_NUM_PERS, COL_CESES_ANIO], keep="first")
        .drop(columns=["prioridad"])
    )

    print(f"  Ceses cargados: {len(df_c):,} registros")
    print(f"  Tipo de cese  : {df_c['tipo_cese'].value_counts().to_dict()}")
    return df_c


def enriquecer_target_con_ceses(df: pd.DataFrame, df_ceses) -> pd.DataFrame:
    """
    Enriquece el DataFrame con el motivo de cese desde Ceses.xlsx.

    Join: historial[COL_SAP] (int→str) ↔ ceses[COL_CESES_NUM_PERS] (str)
          + año del período donde salio=1 ↔ año del cese

    Crea columnas:
      - salio_voluntario   : 1 → renuncia voluntaria (nuevo TARGET del modelo)
      - salio_involuntario : 1 → necesidades empresa (excluido del entrenamiento)
      - excluir_training   : 1 → jubilación/muerte/vencimiento/práctica (excluido)
    """
    print("\nPASO 3b — Enriqueciendo target con motivo de cese (Ceses.xlsx)")

    # Inicializar columnas
    df["salio_voluntario"]   = np.int8(0)
    df["salio_involuntario"] = np.int8(0)
    df["excluir_training"]   = np.int8(0)

    if df_ceses is None:
        # Sin archivo Ceses → todas las salidas se tratan como voluntarias
        df.loc[df[TARGET] == 1, "salio_voluntario"] = np.int8(1)
        print("  Sin Ceses.xlsx: todas las salidas tratadas como voluntarias.")
        return df

    # Preparar Ceses como tabla de lookup
    lookup = df_ceses.set_index(
        [COL_CESES_NUM_PERS, COL_CESES_ANIO]
    )["tipo_cese"].to_dict()

    # Preparar IDs del historial normalizados (SAP como string sin ".0")
    mask_salio = df[TARGET] == 1
    if COL_SAP in df.columns:
        sap_str = (
            df[COL_SAP]
            .astype(str).str.strip()
            .str.replace(r"\.0$", "", regex=True)
        )
    else:
        # Fallback: sin columna SAP → todo voluntario
        df.loc[mask_salio, "salio_voluntario"] = np.int8(1)
        print("  Advertencia: columna SAP no encontrada. Todas las salidas → voluntarias.")
        return df

    # Asignar tipo_cese para filas donde salio=1
    tipos = []
    indices_salida = df.index[mask_salio]
    for idx in indices_salida:
        sap  = sap_str.loc[idx]
        anio = int(df.loc[idx, COL_ANIO])
        # Buscar en año exacto; si no hay, buscar año+1 (la salida puede detectarse
        # en el período previo al cese real)
        tipo = lookup.get((sap, anio)) or lookup.get((sap, anio + 1)) or "voluntario"
        tipos.append(tipo)

    df.loc[indices_salida, "_tipo_cese"] = tipos

    # Asignar a columnas target
    mask_vol  = mask_salio & (df["_tipo_cese"].isin(["voluntario", "desconocido"]))
    mask_inv  = mask_salio & (df["_tipo_cese"] == "involuntario")
    mask_neu  = mask_salio & (df["_tipo_cese"] == "neutro")

    df.loc[mask_vol, "salio_voluntario"]   = np.int8(1)
    df.loc[mask_inv, "salio_involuntario"] = np.int8(1)
    df.loc[mask_neu, "excluir_training"]   = np.int8(1)
    # Involuntarios también se excluyen del entrenamiento
    df.loc[mask_inv, "excluir_training"]   = np.int8(1)

    df = df.drop(columns=["_tipo_cese"])

    # Estadísticas
    n_total  = mask_salio.sum()
    n_vol    = df["salio_voluntario"].sum()
    n_inv    = df["salio_involuntario"].sum()
    n_neu    = (df["excluir_training"] == 1).sum() - n_inv
    n_match  = n_vol + n_inv + n_neu

    print(f"  Salidas totales detectadas : {n_total:,}")
    print(f"    Voluntarias (TARGET=1)   : {n_vol:,}  ({100*n_vol/max(n_total,1):.1f}%)")
    print(f"    Involuntarias (excluir)  : {n_inv:,}  ({100*n_inv/max(n_total,1):.1f}%)")
    print(f"    Neutras (excluir)        : {n_neu:,}  ({100*n_neu/max(n_total,1):.1f}%)")
    print(f"    Sin match en Ceses       : tratadas como voluntarias")
    print(f"  Registros excluidos del entrenamiento: {df['excluir_training'].sum():,}")

    return df


# =============================================================================
# 4d. FEATURES SALARIALES
# =============================================================================

def crear_features_salariales(df: pd.DataFrame) -> pd.DataFrame:
    """
    Crea features basadas en renta (CC1) y banda salarial.

    Features generadas:
      - posicion_banda_enc    : posición en banda (0=bajo Q1 ... 3=sobre Q3, -1=desconocido)
      - ratio_salario_mercado : CC1 / Promedio del cargo (1.0 = exactamente en el promedio)
      - variacion_salario_12m : variación porcentual del sueldo en los últimos 12 meses
      - meses_sin_aumento     : meses consecutivos sin variación de CC1 (estancamiento)
    """
    print("\nPASO 4d — Creando features salariales")

    # --- posicion_banda_enc ---
    MAPEO_BANDA = {
        "Bajo Primer Cuartil":       0,
        "Entre 1 Cuartil y Prom.":   1,
        "Entre Prom. y 3er Cuatil":  2,
        "Sobre 3er Cuartil":         3,
    }
    if COL_BANDA in df.columns:
        df["posicion_banda_enc"] = (
            df[COL_BANDA]
            .astype(str).str.strip()
            .map(MAPEO_BANDA)
            .fillna(-1)
            .astype(np.int8)
        )
        conteo = df["posicion_banda_enc"].value_counts().sort_index().to_dict()
        print(f"  posicion_banda_enc  : {conteo}")
    else:
        df["posicion_banda_enc"] = np.int8(-1)
        print(f"  Advertencia: columna '{COL_BANDA}' no encontrada")

    # --- Convertir CC1 y Promedio a numérico (ignora "Rol Privado", "En proceso") ---
    cc1_num     = pd.to_numeric(df[COL_CC1],      errors="coerce") if COL_CC1     in df.columns else None
    promedio_num = pd.to_numeric(df[COL_PROMEDIO], errors="coerce") if COL_PROMEDIO in df.columns else None

    # --- ratio_salario_mercado ---
    if cc1_num is not None and promedio_num is not None:
        mask_val = cc1_num.notna() & promedio_num.notna() & (promedio_num > 0)
        df["ratio_salario_mercado"] = np.nan
        df.loc[mask_val, "ratio_salario_mercado"] = (
            cc1_num[mask_val] / promedio_num[mask_val]
        ).clip(0.2, 5.0)

        # Imputar NaN con mediana por función
        mediana_ratio = df.groupby(COL_FUNCION)["ratio_salario_mercado"].transform("median")
        df["ratio_salario_mercado"] = (
            df["ratio_salario_mercado"].fillna(mediana_ratio).fillna(1.0)
        )
        n_val = mask_val.sum()
        pct   = 100 * n_val / len(df)
        print(f"  ratio_salario_mercado: {n_val:,} registros con dato numérico ({pct:.1f}%)")
        print(f"    Promedio ratio: {df['ratio_salario_mercado'].mean():.3f}  "
              f"(1.0 = exactamente en promedio banda)")
    else:
        df["ratio_salario_mercado"] = 1.0
        print("  Advertencia: CC1 o Promedio no encontrados → ratio=1.0")

    # --- variacion_salario_12m y meses_sin_aumento ---
    if cc1_num is not None:
        # Trabajar sobre DataFrame ordenado por empleado + período
        df["_cc1_num"] = cc1_num

        df_sal = df[[COL_ID_EMPLEADO, "periodo", "_cc1_num"]].copy()
        df_sal = df_sal.sort_values([COL_ID_EMPLEADO, "periodo"])

        # Variación 12 meses: (CC1_t - CC1_{t-12}) / CC1_{t-12}
        cc1_lag12 = df_sal.groupby(COL_ID_EMPLEADO)["_cc1_num"].shift(12)
        mask_lag  = cc1_lag12.notna() & (cc1_lag12 > 0) & df_sal["_cc1_num"].notna()
        df_sal["variacion_salario_12m"] = np.nan
        df_sal.loc[mask_lag, "variacion_salario_12m"] = (
            (df_sal.loc[mask_lag, "_cc1_num"] - cc1_lag12[mask_lag])
            / cc1_lag12[mask_lag]
        ).clip(-0.5, 1.0)   # rango: -50% a +100%

        # Meses sin reajuste real: CC1 debe subir >= UMBRAL_REAJUSTE_SALARIAL vs mes anterior
        # para reiniciar el contador. Cambios menores (IPC, término de descuentos voluntarios,
        # horas extras, etc.) no se consideran reajuste motivacional.
        cc1_prev = df_sal.groupby(COL_ID_EMPLEADO)["_cc1_num"].shift(1)
        hubo_reajuste = (
            cc1_prev.notna()
            & df_sal["_cc1_num"].notna()
            & (cc1_prev > 0)
            & ((df_sal["_cc1_num"] - cc1_prev) / cc1_prev >= UMBRAL_REAJUSTE_SALARIAL)
        )
        # Numerar cada "racha sin reajuste real" y contar posición dentro de ella
        id_racha = hubo_reajuste.groupby(df_sal[COL_ID_EMPLEADO]).cumsum()
        df_sal["meses_sin_aumento"] = df_sal.groupby(
            [COL_ID_EMPLEADO, id_racha]
        ).cumcount().astype(np.int16)

        # Merge de vuelta (por índice original)
        df = df.join(
            df_sal[["variacion_salario_12m", "meses_sin_aumento"]],
            how="left",
        )

        df["variacion_salario_12m"] = df["variacion_salario_12m"].fillna(0.0)
        df["meses_sin_aumento"]     = df["meses_sin_aumento"].fillna(0).astype(np.int16)

        n_con_var = (df["variacion_salario_12m"] != 0).sum()
        print(f"  variacion_salario_12m: promedio {df['variacion_salario_12m'].mean():.3f}"
              f"  ({n_con_var:,} registros con variacion != 0)")
        print(f"  meses_sin_aumento    : promedio {df['meses_sin_aumento'].mean():.1f} meses")

        df = df.drop(columns=["_cc1_num"])
    else:
        df["variacion_salario_12m"] = 0.0
        df["meses_sin_aumento"]     = np.int16(0)
        print("  Advertencia: CC1 no encontrado → variación y estancamiento = 0")

    # --- esta_bajo_banda ---
    # Señal directa: empleado con renta bajo el Q1 de su banda salarial
    df["esta_bajo_banda"] = (df["posicion_banda_enc"] == 0).astype(np.int8)
    n_bajo = df["esta_bajo_banda"].sum()
    print(f"  esta_bajo_banda      : {n_bajo:,} empleados bajo Q1 ({100*n_bajo/len(df):.1f}%)")

    # --- salario_bajo_y_estancado ---
    # Doble señal: salario en o bajo el promedio de banda Y más de 12 meses sin reajuste real.
    # Captura a empleados atrapados en la parte baja de la banda sin perspectiva de mejora.
    df["salario_bajo_y_estancado"] = (
        (df["posicion_banda_enc"].isin([0, 1])) & (df["meses_sin_aumento"] > 12)
    ).astype(np.int8)
    n_estancado = df["salario_bajo_y_estancado"].sum()
    print(f"  salario_bajo_y_estancado: {n_estancado:,} empleados ({100*n_estancado/len(df):.1f}%)")

    return df


# =============================================================================
# 4e. FEATURES DE DESCRIPCIÓN DE CARGO
# =============================================================================

def crear_features_descripcion(df: pd.DataFrame) -> pd.DataFrame:
    """
    Enriquece cada registro del historial con datos de Descripcion_cargos.xlsx.

    Features generadas:
      - experiencia_requerida_anios : años de experiencia que exige el cargo
      - familia_cargo               : familia textual (TI, Legal, Técnico Eléctrico…)
      - familia_cargo_enc           : familia codificada como entero

    El join se realiza por Función (normalizado). Sin match → valores por defecto.
    """
    print("\nPASO 4e — Creando features de descripcion de cargo")

    # Cargar Descripcion_cargos
    df_desc = cargar_descripcion_cargos()

    if df_desc.empty:
        df["experiencia_requerida_anios"] = 3
        df["familia_cargo"]               = "Otro"
        df["familia_cargo_enc"]           = np.int8(0)
        print("  Sin datos de descripcion: valores por defecto aplicados.")
        return df

    # Enriquecer usando funciones del historial
    df_enriq = enriquecer_funciones(df[COL_FUNCION], df_desc)

    df["experiencia_requerida_anios"] = df_enriq["experiencia_anios"].astype(np.int8)
    df["familia_cargo"]               = df_enriq["familia_cargo"]

    # Estadísticas de match
    conteo_match = df_enriq["match_tipo"].value_counts()
    n_total = len(df)
    for tipo, n in conteo_match.items():
        print(f"  Match {tipo:<12}: {n:>7,}  ({100*n/n_total:.1f}%)")
    print(f"  Experiencia promedio requerida: {df['experiencia_requerida_anios'].mean():.1f} anios")

    # Distribución de familias
    top_familias = df["familia_cargo"].value_counts().head(10)
    print(f"  Familias de cargo (top 10):")
    for familia, n in top_familias.items():
        print(f"    {familia:<25}: {n:>7,}")

    # Codificar familia_cargo → entero
    familias_ordenadas = sorted(df["familia_cargo"].unique())
    mapeo_familia = {f: i for i, f in enumerate(familias_ordenadas)}
    df["familia_cargo_enc"] = df["familia_cargo"].map(mapeo_familia).fillna(0).astype(np.int8)

    return df


# =============================================================================
# 4f. FEATURE DE DEMANDA DE MERCADO LABORAL EXTERNO
# =============================================================================

def crear_feature_demanda_mercado(df: pd.DataFrame) -> pd.DataFrame:
    """
    Agrega el índice de demanda laboral externa por familia de cargo.

    Feature generada:
      - demanda_mercado : float [0, 1] — cuán solicitada es la familia en el
                          mercado externo. Un valor alto indica que el empleado
                          tiene más oportunidades afuera → mayor riesgo de fuga.

    Fuente: mercado_laboral.csv (índice construido a partir de ManpowerGroup 2026,
            Randstad 2026 y portales de empleo chilenos).

    Si la columna 'familia_cargo' no existe, se asigna 0.5 (valor neutral).
    Si la familia no aparece en la tabla, se asigna el índice de la familia 'Otro'.
    """
    print("\nPASO 4f — Agregando demanda de mercado laboral externo")

    if not ARCHIVO_MERCADO_LAB.exists():
        print(f"  Advertencia: {ARCHIVO_MERCADO_LAB.name} no encontrado. "
              "demanda_mercado = 0.5 (valor neutral).")
        df["demanda_mercado"] = 0.5
        return df

    if "familia_cargo" not in df.columns:
        print("  Advertencia: 'familia_cargo' no existe. "
              "Ejecutar crear_features_descripcion() antes de esta funcion.")
        df["demanda_mercado"] = 0.5
        return df

    df_mkt = pd.read_csv(ARCHIVO_MERCADO_LAB)

    # Construir lookup familia → índice
    lookup_mkt = df_mkt.set_index("familia_cargo")["indice_demanda"].to_dict()
    default_idx = lookup_mkt.get("Otro", 0.5)

    df["demanda_mercado"] = (
        df["familia_cargo"]
        .map(lookup_mkt)
        .fillna(default_idx)
        .astype(np.float32)
    )

    n_familias = df["familia_cargo"].nunique()
    print(f"  Familias únicas en historial : {n_familias}")
    print(f"  Rango demanda_mercado        : "
          f"{df['demanda_mercado'].min():.2f} - {df['demanda_mercado'].max():.2f}")
    print(f"  Promedio demanda_mercado     : {df['demanda_mercado'].mean():.3f}")

    # --- presion_fuga_externa ---
    # Combina alta demanda laboral externa con estancamiento salarial:
    # empleados cuyo cargo es muy demandado en el mercado Y llevan muchos meses
    # sin aumento tienen mayor probabilidad de ser captados por la competencia.
    # Normalizado a [0, 1]: 36 meses sin aumento × demanda máxima = presión máxima.
    if "meses_sin_aumento" in df.columns:
        df["presion_fuga_externa"] = (
            (df["meses_sin_aumento"].clip(0, 36) / 36.0) * df["demanda_mercado"]
        ).astype(np.float32)
        print(f"  presion_fuga_externa    : promedio {df['presion_fuga_externa'].mean():.3f}  "
              f"(rango 0-1, alta = fuga probable)")
    else:
        df["presion_fuga_externa"] = (df["demanda_mercado"] * 0.5).astype(np.float32)

    # --- presion_mercado_salarial ---
    # Alta demanda externa del cargo combinada con salario bajo respecto al promedio interno.
    # demanda_mercado / ratio_salario_mercado: cuanto más demandado el cargo y más bajo
    # el salario relativo, mayor la presión de fuga hacia el mercado externo.
    if "ratio_salario_mercado" in df.columns:
        ratio_safe = df["ratio_salario_mercado"].clip(0.3, 3.0)
        df["presion_mercado_salarial"] = (
            df["demanda_mercado"] / ratio_safe
        ).clip(0, 3.0).astype(np.float32)
        print(f"  presion_mercado_salarial: promedio {df['presion_mercado_salarial'].mean():.3f}")
    else:
        df["presion_mercado_salarial"] = df["demanda_mercado"].astype(np.float32)

    # --- movilidad_mercado ---
    # Empleados nuevos en cargos con alta demanda externa son más fácilmente captados:
    # tienen menor arraigo a la empresa y el mercado los valora igual que a uno con más años.
    # tenure_norm = 1 en 0 meses, 0 en 10 años (120 meses): la movilidad decrece con el tiempo.
    if "meses_en_empresa" in df.columns:
        tenure_norm = 1.0 - (df["meses_en_empresa"].clip(0, 120) / 120.0)
        df["movilidad_mercado"] = (
            df["demanda_mercado"] * tenure_norm
        ).astype(np.float32)
        print(f"  movilidad_mercado       : promedio {df['movilidad_mercado'].mean():.3f}  "
              f"(alta en cargos demandados con poca antiguedad)")
    else:
        df["movilidad_mercado"] = df["demanda_mercado"].astype(np.float32)

    return df


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 60)
    print("  PREPARACIÓN DE DATOS — MODELO DE RIESGO DE ROTACIÓN")
    print("=" * 60)

    # 1. Cargar Excel
    df = cargar_datos()

    # 2. Crear período temporal
    df = crear_periodo(df)

    # 3. Variable objetivo (detección de salidas por presencia en T vs T+1)
    df = detectar_salidas(df)

    # 3b. Enriquecer target con motivo de cese desde Ceses.xlsx
    df_ceses = cargar_ceses()
    df = enriquecer_target_con_ceses(df, df_ceses)

    # 4a. Features numéricas
    df = procesar_features_numericas(df)

    # 4b. Features de estacionalidad
    df = crear_features_temporales(df)

    # 4c. Codificar categóricas
    df, encoders = codificar_categoricas(df)

    # 4d. Features salariales
    df = crear_features_salariales(df)

    # 4e. Features de descripción de cargo
    df = crear_features_descripcion(df)

    # 4f. Feature de demanda de mercado laboral externo
    df = crear_feature_demanda_mercado(df)

    # 4g. Features de evaluación de desempeño
    df = enriquecer_con_evaluaciones(df)

    # 5. Guardar datos procesados en Parquet (mucho más rápido que Excel para Python)
    print(f"\nGuardando datos procesados en Parquet...")
    df.to_parquet(ARCHIVO_PROCESADOS, index=False)
    print(f"  Guardado en: {ARCHIVO_PROCESADOS}")

    # 6. Guardar encoders para reutilizar en scoring
    joblib.dump(encoders, ARCHIVO_ENCODERS)
    print(f"  Encoders guardados en: {ARCHIVO_ENCODERS}")

    # 7. Resumen final
    ultimo_periodo = df["periodo"].max()
    df_hist = df[df["periodo"] < ultimo_periodo]

    print(f"\n{'=' * 60}")
    print("RESUMEN DATOS PREPARADOS")
    print(f"{'=' * 60}")
    print(f"  Total registros      : {len(df):,}")
    print(f"  Periodo cubierto     : {df['periodo'].min()} - {df['periodo'].max()}")
    print(f"  Empleados únicos     : {df[COL_ID_EMPLEADO].nunique():,}")
    print(f"  Salidas históricas   : {df_hist[TARGET].sum():,}  "
          f"({100 * df_hist[TARGET].mean():.2f}%)")
    n_vol = df_hist[TARGET_MODELO].sum()
    n_excl = df_hist["excluir_training"].sum()
    print(f"    Voluntarias ({TARGET_MODELO}): {n_vol:,}  "
          f"({100 * n_vol / max(df_hist[TARGET].sum(), 1):.1f}% de salidas)")
    print(f"    Excluidas del entrenamiento : {n_excl:,}")
    print(f"  Registros de entrenamiento neto: {(~df_hist['excluir_training'].astype(bool)).sum():,}")
    print(f"  Archivo parquet      : {ARCHIVO_PROCESADOS.name}")
    print(f"\n  Preparacion de datos completada exitosamente.")


if __name__ == "__main__":
    main()
