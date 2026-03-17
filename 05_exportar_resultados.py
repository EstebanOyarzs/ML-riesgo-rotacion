"""
05_exportar_resultados.py
=========================
Consolida todos los outputs del pipeline en un único archivo Excel
"reporte_riesgo_mensual.xlsx" con múltiples pestañas, listo para
consumir en Power BI o compartir con el equipo de RRHH.

Pestañas generadas:
  1. Scores_Actuales      → Score de riesgo por empleado (mes más reciente)
  2. Historico_Salidas     → Tasa de salida mensual y acumulada
  3. Cargos_Criticos       → Clasificación de cargos por criticidad
  4. Metricas_Modelo       → Métricas de validación cruzada temporal
  5. Importancia_Variables → Variables más importantes del modelo
  6. Resumen_Ejecutivo     → KPIs de una página para gerencia
"""

import pandas as pd
import numpy as np
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.styles import (
    PatternFill, Font, Alignment, Border, Side, GradientFill
)
from openpyxl.utils import get_column_letter
from openpyxl.formatting.rule import ColorScaleRule, DataBarRule
import warnings

warnings.filterwarnings("ignore")

from config import (
    ARCHIVO_PROCESADOS, ARCHIVO_SCORES, ARCHIVO_CARGOS,
    ARCHIVO_METRICAS, ARCHIVO_IMPORTANCIA, ARCHIVO_REPORTE,
    TARGET, COL_ID_EMPLEADO, COL_FUNCION,
)

# =============================================================================
# PALETA DE COLORES (en formato ARGB para openpyxl)
# =============================================================================
COLOR_ENCABEZADO   = "FF1E3A5F"   # Azul oscuro
COLOR_SUBENCABEZADO= "FF2563EB"   # Azul medio
COLOR_ALTO         = "FFDC2626"   # Rojo
COLOR_MEDIO        = "FFF59E0B"   # Amarillo
COLOR_BAJO         = "FF16A34A"   # Verde
COLOR_FILAS_PAR    = "FFF0F4FF"   # Azul muy claro
COLOR_BLANCO       = "FFFFFFFF"

FUENTE_ENCABEZADO = Font(name="Calibri", bold=True, color="FFFFFFFF", size=11)
FUENTE_TITULO     = Font(name="Calibri", bold=True, color="FF1E3A5F", size=13)
FUENTE_NORMAL     = Font(name="Calibri", size=10)

ALINEACION_CENTRO = Alignment(horizontal="center", vertical="center")
ALINEACION_IZQ    = Alignment(horizontal="left",   vertical="center")


# =============================================================================
# UTILIDADES DE FORMATO
# =============================================================================

def estilo_encabezado(ws, fila: int, n_columnas: int, color: str = COLOR_ENCABEZADO):
    """Aplica estilo de encabezado a una fila completa."""
    fill = PatternFill(fill_type="solid", fgColor=color)
    borde_inferior = Border(bottom=Side(style="medium", color="FFFFFFFF"))
    for col in range(1, n_columnas + 1):
        celda = ws.cell(row=fila, column=col)
        celda.fill = fill
        celda.font = FUENTE_ENCABEZADO
        celda.alignment = ALINEACION_CENTRO
        celda.border = borde_inferior


def ajustar_ancho_columnas(ws, ancho_minimo: int = 10, ancho_maximo: int = 40):
    """Ajusta el ancho de cada columna según el contenido."""
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for celda in col:
            try:
                if celda.value:
                    max_len = max(max_len, len(str(celda.value)))
            except Exception:
                pass
        ancho = max(ancho_minimo, min(ancho_maximo, max_len + 3))
        ws.column_dimensions[col_letter].width = ancho


def colorear_nivel_riesgo(ws, col_riesgo: int, fila_inicio: int, n_filas: int):
    """Colorea las celdas de nivel de riesgo según el valor."""
    mapa_colores = {
        "Alto":   COLOR_ALTO,
        "Medio":  COLOR_MEDIO,
        "Bajo":   COLOR_BAJO,
    }
    for fila in range(fila_inicio, fila_inicio + n_filas):
        celda = ws.cell(row=fila, column=col_riesgo)
        valor = str(celda.value) if celda.value else ""
        color = mapa_colores.get(valor)
        if color:
            celda.fill = PatternFill(fill_type="solid", fgColor=color)
            celda.font = Font(name="Calibri", bold=True, color="FFFFFFFF", size=10)
            celda.alignment = ALINEACION_CENTRO


def colorear_nivel_criticidad_cargo(ws, col: int, fila_inicio: int, n_filas: int):
    """Colorea celdas de nivel_criticidad_cargo: Alta / Media / Baja criticidad."""
    mapa = {
        "Alta criticidad":  COLOR_ALTO,
        "Media criticidad": COLOR_MEDIO,
        "Baja criticidad":  COLOR_BAJO,
    }
    for fila in range(fila_inicio, fila_inicio + n_filas):
        celda = ws.cell(row=fila, column=col)
        valor = str(celda.value) if celda.value else ""
        color = mapa.get(valor)
        if color:
            celda.fill = PatternFill(fill_type="solid", fgColor=color)
            celda.font = Font(name="Calibri", bold=True, color="FFFFFFFF", size=10)
            celda.alignment = ALINEACION_CENTRO


def colorear_clasificacion(ws, col_cls: int, fila_inicio: int, n_filas: int):
    """Colorea celdas de clasificación Critico / No Critico."""
    mapa = {"Critico": COLOR_ALTO, "No Critico": COLOR_BAJO}
    for fila in range(fila_inicio, fila_inicio + n_filas):
        celda = ws.cell(row=fila, column=col_cls)
        valor = str(celda.value) if celda.value else ""
        color = mapa.get(valor)
        if color:
            celda.fill = PatternFill(fill_type="solid", fgColor=color)
            celda.font = Font(name="Calibri", bold=True, color="FFFFFFFF", size=10)
            celda.alignment = ALINEACION_CENTRO


def filas_alternadas(ws, fila_inicio: int, n_filas: int, n_columnas: int):
    """Aplica fondo alternado a las filas de datos."""
    for i, fila in enumerate(range(fila_inicio, fila_inicio + n_filas)):
        color = COLOR_FILAS_PAR if i % 2 == 0 else COLOR_BLANCO
        fill  = PatternFill(fill_type="solid", fgColor=color)
        for col in range(1, n_columnas + 1):
            celda = ws.cell(row=fila, column=col)
            if celda.fill.fgColor.rgb in ("00000000", "FFFFFFFF", COLOR_FILAS_PAR):
                celda.fill = fill
            celda.font      = FUENTE_NORMAL
            celda.alignment = ALINEACION_IZQ


def escribir_df_en_hoja(ws, df: pd.DataFrame, fila_inicio: int = 1):
    """
    Escribe un DataFrame en una hoja de Excel con formato de encabezado.
    Retorna la fila siguiente al último dato.
    """
    n_cols = len(df.columns)

    # Encabezados
    for col_idx, nombre_col in enumerate(df.columns, start=1):
        celda = ws.cell(row=fila_inicio, column=col_idx, value=nombre_col)

    estilo_encabezado(ws, fila_inicio, n_cols)

    # Datos
    for row_idx, row_data in enumerate(df.itertuples(index=False), start=fila_inicio + 1):
        for col_idx, valor in enumerate(row_data, start=1):
            # Convertir NaN/None a string vacío para Excel
            if valor is None or (isinstance(valor, float) and np.isnan(valor)):
                ws.cell(row=row_idx, column=col_idx, value="")
            else:
                ws.cell(row=row_idx, column=col_idx, value=valor)

    filas_alternadas(ws, fila_inicio + 1, len(df), n_cols)
    return fila_inicio + len(df) + 1


# =============================================================================
# CONSTRUCCIÓN DE PESTAÑAS
# =============================================================================

def hoja_scores_actuales(writer: pd.ExcelWriter) -> None:
    """Pestaña 1: Score de riesgo por empleado en el período más reciente."""
    if not ARCHIVO_SCORES.exists():
        print(f"  Advertencia: {ARCHIVO_SCORES.name} no existe. Omitiendo pestaña.")
        return

    df = pd.read_csv(ARCHIVO_SCORES, encoding="utf-8-sig")
    df = df.sort_values("prob_salida", ascending=False).reset_index(drop=True)

    hoja_nombre = "Scores_Actuales"
    df.to_excel(writer, sheet_name=hoja_nombre, index=False, startrow=1)
    ws = writer.sheets[hoja_nombre]

    # Título
    ws.cell(row=1, column=1, value="SCORE DE RIESGO DE SALIDA — EMPLEADOS ACTIVOS")
    ws.cell(row=1, column=1).font = FUENTE_TITULO

    # Formato encabezado (fila 2 = startrow + 1 en openpyxl)
    estilo_encabezado(ws, 2, len(df.columns))
    filas_alternadas(ws, 3, len(df), len(df.columns))

    # Colorear columna nivel_riesgo
    if "nivel_riesgo" in df.columns:
        col_riesgo = df.columns.get_loc("nivel_riesgo") + 1
        colorear_nivel_riesgo(ws, col_riesgo, 3, len(df))

    # Colorear columna nivel_criticidad_cargo
    if "nivel_criticidad_cargo" in df.columns:
        col_crit = df.columns.get_loc("nivel_criticidad_cargo") + 1
        colorear_nivel_criticidad_cargo(ws, col_crit, 3, len(df))

    # Colorear columna clasificacion_cargo
    if "clasificacion_cargo" in df.columns:
        col_cls = df.columns.get_loc("clasificacion_cargo") + 1
        colorear_clasificacion(ws, col_cls, 3, len(df))

    ajustar_ancho_columnas(ws)
    ws.freeze_panes = "A3"  # Congelar encabezados
    print(f"  Pestaña '{hoja_nombre}' creada con {len(df):,} filas.")


def hoja_historico_salidas(writer: pd.ExcelWriter) -> None:
    """
    Pestaña 2: Histórico de salidas mensuales.
    Calcula la tasa de rotación mensual y acumulada desde los datos procesados.
    """
    if not ARCHIVO_PROCESADOS.exists():
        print(f"  Advertencia: {ARCHIVO_PROCESADOS.name} no existe. Omitiendo pestaña.")
        return

    df_full = pd.read_parquet(ARCHIVO_PROCESADOS)
    ultimo_periodo = df_full["periodo"].max()
    df_hist = df_full[df_full["periodo"] < ultimo_periodo].copy()

    # Agrupar por período
    resumen = df_hist.groupby("periodo").agg(
        empleados_activos=(COL_ID_EMPLEADO, "nunique"),
        salidas=(TARGET, "sum"),
    ).reset_index()

    resumen["tasa_rotacion_pct"] = (
        resumen["salidas"] / resumen["empleados_activos"].clip(lower=1) * 100
    ).round(2)
    resumen["tasa_rotacion_anualizada_pct"] = (resumen["tasa_rotacion_pct"] * 12).round(2)
    resumen["anio"]  = resumen["periodo"] // 100
    resumen["mes"]   = resumen["periodo"] % 100

    # Calcular salidas acumuladas por año
    resumen_anual = resumen.groupby("anio").agg(
        salidas_anio=("salidas", "sum"),
        empleados_promedio=("empleados_activos", "mean"),
    ).reset_index()
    resumen_anual["tasa_rotacion_anual_pct"] = (
        resumen_anual["salidas_anio"] / resumen_anual["empleados_promedio"].clip(lower=1) * 100
    ).round(2)
    resumen_anual["empleados_promedio"] = resumen_anual["empleados_promedio"].round(0).astype(int)

    hoja_nombre = "Historico_Salidas"
    ws = writer.book.create_sheet(hoja_nombre)

    # Sección mensual
    ws.cell(row=1, column=1, value="HISTÓRICO DE ROTACIÓN MENSUAL").font = FUENTE_TITULO
    fila_siguiente = escribir_df_en_hoja(ws, resumen, fila_inicio=2)

    # Separador
    fila_siguiente += 1
    ws.cell(row=fila_siguiente, column=1, value="RESUMEN ANUAL DE ROTACIÓN").font = FUENTE_TITULO
    escribir_df_en_hoja(ws, resumen_anual, fila_inicio=fila_siguiente + 1)

    ajustar_ancho_columnas(ws)
    ws.freeze_panes = "A3"
    print(f"  Pestaña '{hoja_nombre}' creada con {len(resumen):,} meses.")


def hoja_cargos_criticos(writer: pd.ExcelWriter) -> None:
    """Pestaña 3: Clasificación de cargos críticos."""
    if not ARCHIVO_CARGOS.exists():
        print(f"  Advertencia: {ARCHIVO_CARGOS.name} no existe. Omitiendo pestaña.")
        return

    df = pd.read_csv(ARCHIVO_CARGOS, encoding="utf-8-sig")

    hoja_nombre = "Cargos_Criticos"
    df.to_excel(writer, sheet_name=hoja_nombre, index=False, startrow=1)
    ws = writer.sheets[hoja_nombre]

    ws.cell(row=1, column=1, value="CLASIFICACIÓN DE CARGOS CRÍTICOS").font = FUENTE_TITULO

    estilo_encabezado(ws, 2, len(df.columns))
    filas_alternadas(ws, 3, len(df), len(df.columns))

    # Colorear columna clasificación
    if "clasificacion" in df.columns:
        col_cls = df.columns.get_loc("clasificacion") + 1
        colorear_clasificacion(ws, col_cls, 3, len(df))

    ajustar_ancho_columnas(ws)
    ws.freeze_panes = "A3"
    print(f"  Pestaña '{hoja_nombre}' creada con {len(df):,} cargos.")


def hoja_metricas_modelo(writer: pd.ExcelWriter) -> None:
    """Pestaña 4: Métricas de validación cruzada temporal."""
    if not ARCHIVO_METRICAS.exists():
        print(f"  Advertencia: {ARCHIVO_METRICAS.name} no existe. Omitiendo pestaña.")
        return

    df = pd.read_csv(ARCHIVO_METRICAS, encoding="utf-8-sig")

    # Agregar fila de promedios
    fila_promedio = df.select_dtypes(include="number").mean().round(4).to_frame().T
    if "fold" not in fila_promedio.columns:
        fila_promedio.insert(0, "fold", "PROMEDIO")
    else:
        fila_promedio["fold"] = "PROMEDIO"
    for col in df.columns:
        if col not in fila_promedio.columns:
            fila_promedio[col] = ""
    fila_promedio = fila_promedio.reindex(columns=df.columns)
    df_con_promedio = pd.concat([df, fila_promedio], ignore_index=True)

    hoja_nombre = "Metricas_Modelo"
    df_con_promedio.to_excel(writer, sheet_name=hoja_nombre, index=False, startrow=1)
    ws = writer.sheets[hoja_nombre]

    ws.cell(row=1, column=1,
            value="MÉTRICAS DE VALIDACIÓN CRUZADA TEMPORAL (WALK-FORWARD)").font = FUENTE_TITULO

    estilo_encabezado(ws, 2, len(df_con_promedio.columns))
    filas_alternadas(ws, 3, len(df_con_promedio), len(df_con_promedio.columns))

    # Resaltar fila promedio
    fila_prom = len(df_con_promedio) + 2
    for col in range(1, len(df_con_promedio.columns) + 1):
        celda = ws.cell(row=fila_prom, column=col)
        celda.fill = PatternFill(fill_type="solid", fgColor=COLOR_SUBENCABEZADO)
        celda.font = Font(name="Calibri", bold=True, color="FFFFFFFF", size=10)

    ajustar_ancho_columnas(ws)
    ws.freeze_panes = "A3"
    print(f"  Pestaña '{hoja_nombre}' creada con {len(df)} folds.")


def hoja_importancia_variables(writer: pd.ExcelWriter) -> None:
    """Pestaña 5: Importancia de variables del modelo."""
    if not ARCHIVO_IMPORTANCIA.exists():
        print(f"  Advertencia: {ARCHIVO_IMPORTANCIA.name} no existe. Omitiendo pestaña.")
        return

    df = pd.read_csv(ARCHIVO_IMPORTANCIA, encoding="utf-8-sig")

    hoja_nombre = "Importancia_Variables"
    df.to_excel(writer, sheet_name=hoja_nombre, index=False, startrow=1)
    ws = writer.sheets[hoja_nombre]

    ws.cell(row=1, column=1,
            value="IMPORTANCIA DE VARIABLES — MODELO XGBOOST").font = FUENTE_TITULO

    estilo_encabezado(ws, 2, len(df.columns))
    filas_alternadas(ws, 3, len(df), len(df.columns))
    ajustar_ancho_columnas(ws)
    ws.freeze_panes = "A3"
    print(f"  Pestaña '{hoja_nombre}' creada con {len(df)} variables.")


def hoja_resumen_ejecutivo(writer: pd.ExcelWriter) -> None:
    """
    Pestaña 6: KPIs de una página para presentar a gerencia.
    Consolida los números más importantes del análisis.
    """
    ws = writer.book.create_sheet("Resumen_Ejecutivo")

    # Leer datos necesarios
    kpis = {}

    if ARCHIVO_SCORES.exists():
        df_scores = pd.read_csv(ARCHIVO_SCORES, encoding="utf-8-sig")
        kpis["total_empleados_activos"]   = len(df_scores)
        kpis["riesgo_alto"]               = int((df_scores["nivel_riesgo"] == "Alto").sum())
        kpis["riesgo_medio"]              = int((df_scores["nivel_riesgo"] == "Medio").sum())
        kpis["riesgo_bajo"]               = int((df_scores["nivel_riesgo"] == "Bajo").sum())
        kpis["pct_riesgo_alto"]           = round(kpis["riesgo_alto"] / max(kpis["total_empleados_activos"], 1) * 100, 1)
        kpis["periodo_scoring"]           = df_scores.get("periodo_scoring", pd.Series(["N/D"])).iloc[0]

    if ARCHIVO_METRICAS.exists():
        df_met = pd.read_csv(ARCHIVO_METRICAS, encoding="utf-8-sig")
        kpis["auc_roc_promedio"]   = round(df_met["auc_roc"].mean(), 4)
        kpis["avg_prec_promedio"]  = round(df_met["avg_precision"].mean(), 4)
        kpis["n_folds_cv"]         = len(df_met)

    if ARCHIVO_CARGOS.exists():
        df_cargos = pd.read_csv(ARCHIVO_CARGOS, encoding="utf-8-sig")
        kpis["total_funciones"]    = len(df_cargos)
        kpis["funciones_criticas"] = int((df_cargos["clasificacion"] == "Critico").sum())

    if ARCHIVO_PROCESADOS.exists():
        df_full = pd.read_parquet(ARCHIVO_PROCESADOS)
        ultimo  = df_full["periodo"].max()
        df_hist = df_full[df_full["periodo"] < ultimo]
        kpis["tasa_salida_global_pct"] = round(df_hist[TARGET].mean() * 100, 2)
        kpis["total_registros_historicos"] = len(df_hist)
        kpis["empleados_unicos"]           = df_full["Número de personal"].nunique()

    # Diseño de la pestaña
    titulo = "REPORTE DE RIESGO DE ROTACIÓN DE PERSONAL"
    ws.cell(row=1, column=1, value=titulo)
    ws.cell(row=1, column=1).font = Font(name="Calibri", bold=True, size=16, color=COLOR_ENCABEZADO[2:])
    ws.merge_cells("A1:F1")
    ws.cell(row=1, column=1).alignment = ALINEACION_CENTRO

    # Subtítulo con período
    ws.cell(row=2, column=1, value=f"Período de análisis: {kpis.get('periodo_scoring', 'N/D')}")
    ws.cell(row=2, column=1).font = Font(name="Calibri", italic=True, size=11, color="FF6B7280")
    ws.merge_cells("A2:F2")

    # Sección KPIs de empleados
    def kpi_block(ws, fila, col, titulo_kpi, valor, subtitulo="", color_valor=COLOR_ENCABEZADO):
        ws.cell(row=fila,   column=col, value=titulo_kpi).font  = Font(name="Calibri", bold=True, size=10, color="FF6B7280")
        ws.cell(row=fila+1, column=col, value=valor).font       = Font(name="Calibri", bold=True, size=20, color=color_valor[2:])
        ws.cell(row=fila+1, column=col).alignment               = ALINEACION_CENTRO
        ws.cell(row=fila+2, column=col, value=subtitulo).font   = Font(name="Calibri", italic=True, size=9, color="FF9CA3AF")

    fila_kpi = 4
    ws.cell(row=fila_kpi - 1, column=1, value="— DOTACIÓN ACTIVA").font = Font(bold=True, size=12, color=COLOR_ENCABEZADO[2:])

    kpi_block(ws, fila_kpi, 1, "Empleados Activos",   kpis.get("total_empleados_activos", "N/D"))
    kpi_block(ws, fila_kpi, 2, "Riesgo ALTO",         kpis.get("riesgo_alto",  "N/D"),  f"{kpis.get('pct_riesgo_alto','N/D')}% del total", COLOR_ALTO)
    kpi_block(ws, fila_kpi, 3, "Riesgo MEDIO",        kpis.get("riesgo_medio", "N/D"),  "", COLOR_MEDIO)
    kpi_block(ws, fila_kpi, 4, "Riesgo BAJO",         kpis.get("riesgo_bajo",  "N/D"),  "", COLOR_BAJO)
    kpi_block(ws, fila_kpi, 5, "Tasa Rotación Hist.", f"{kpis.get('tasa_salida_global_pct','N/D')}%", "mensual promedio")
    kpi_block(ws, fila_kpi, 6, "Cargos Críticos",     kpis.get("funciones_criticas", "N/D"), f"de {kpis.get('total_funciones','N/D')} funciones")

    fila_modelo = fila_kpi + 5
    ws.cell(row=fila_modelo - 1, column=1, value="— CALIDAD DEL MODELO").font = Font(bold=True, size=12, color=COLOR_ENCABEZADO[2:])
    kpi_block(ws, fila_modelo, 1, "AUC-ROC Promedio",    kpis.get("auc_roc_promedio",  "N/D"), "CV temporal")
    kpi_block(ws, fila_modelo, 2, "Avg Precision",       kpis.get("avg_prec_promedio", "N/D"), "CV temporal")
    kpi_block(ws, fila_modelo, 3, "Folds de CV",         kpis.get("n_folds_cv",        "N/D"), "walk-forward")
    kpi_block(ws, fila_modelo, 4, "Empleados únicos",    kpis.get("empleados_unicos",  "N/D"), "en el histórico")
    kpi_block(ws, fila_modelo, 5, "Registros históricos",kpis.get("total_registros_historicos", "N/D"), "filas procesadas")

    # Ancho de columnas del resumen
    for col_letra in ["A","B","C","D","E","F"]:
        ws.column_dimensions[col_letra].width = 22
    ws.row_dimensions[1].height = 30

    print(f"  Pestaña 'Resumen_Ejecutivo' creada.")


# =============================================================================
# DICCIONARIO DE VARIABLES DEL MODELO (para gerencia)
# =============================================================================

# Clave: nombre técnico del feature (igual que en importancia_variables.csv)
# Valor: descripción amigable para gerencia
DICT_VARIABLES = {
    "Área de nómina_enc": {
        "nombre":    "Área de Nómina",
        "categoria": "Clasificación Laboral",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Unidad de nómina del empleado (ej: maniobra, profesional, supervisión)",
        "efecto":    "Es el principal predictor: define el perfil laboral y sus patrones históricos de rotación",
    },
    "es_fin_anio": {
        "nombre":    "Indicador Fin de Año (Nov–Dic)",
        "categoria": "Estacionalidad",
        "fuente":    "Calculado automáticamente",
        "descripcion": "Vale 1 si el período corresponde a noviembre o diciembre",
        "efecto":    "Los últimos meses concentran mayor rotación voluntaria (cierre de proyectos, bonos, vacaciones)",
    },
    "posicion_banda_enc": {
        "nombre":    "Posición en Banda Salarial",
        "categoria": "Compensación",
        "fuente":    "SAP RR.HH. / Bandas salariales",
        "descripcion": "Indica si el empleado está bajo (−1), en (0) o sobre la banda salarial (+1, +2, +3)",
        "efecto":    "Empleados en el tope de la banda (sin espacio de crecimiento) tienen mayor probabilidad de salida",
    },
    "nota_ultimo_eval": {
        "nombre":    "Nota Última Evaluación de Desempeño",
        "categoria": "Desempeño",
        "fuente":    "Sistema de Evaluaciones (escala 1–5)",
        "descripcion": "Calificación de la evaluación anual más reciente disponible",
        "efecto":    "Notas muy bajas (desmotivación) o muy altas sin reconocimiento económico aumentan el riesgo",
    },
    "es_inicio_anio": {
        "nombre":    "Indicador Inicio de Año (Ene–Feb)",
        "categoria": "Estacionalidad",
        "fuente":    "Calculado automáticamente",
        "descripcion": "Vale 1 si el período es enero o febrero",
        "efecto":    "Post-vacaciones es un peak de cambios laborales: empleados evalúan ofertas del mercado",
    },
    "Clase Contrato 2_enc": {
        "nombre":    "Tipo de Contrato (detalle)",
        "categoria": "Condiciones Contractuales",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Clasificación detallada del contrato (indefinido, plazo fijo, obra, honorarios, etc.)",
        "efecto":    "Contratos temporales o de obra tienen mayor probabilidad de no renovación",
    },
    "mes_num": {
        "nombre":    "Mes del Año",
        "categoria": "Estacionalidad",
        "fuente":    "Calculado automáticamente",
        "descripcion": "Número de mes (1 = Enero … 12 = Diciembre)",
        "efecto":    "Captura patrones estacionales de rotación a lo largo del año",
    },
    "trimestre": {
        "nombre":    "Trimestre",
        "categoria": "Estacionalidad",
        "fuente":    "Calculado automáticamente",
        "descripcion": "Trimestre del año (Q1–Q4)",
        "efecto":    "Complementa la estacionalidad mensual con visión trimestral",
    },
    "nota_promedio_hist": {
        "nombre":    "Nota Promedio Histórica de Desempeño",
        "categoria": "Desempeño",
        "fuente":    "Sistema de Evaluaciones",
        "descripcion": "Promedio de todas las evaluaciones disponibles del empleado",
        "efecto":    "Trayectoria de desempeño; caídas sostenidas son señal de desenganche",
    },
    "Sindicato_enc": {
        "nombre":    "Sindicato",
        "categoria": "Relaciones Laborales",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Sindicato al que está afiliado el empleado",
        "efecto":    "La afiliación sindical define condiciones contractuales que influyen en la movilidad",
    },
    "Clase de contrato_enc": {
        "nombre":    "Clase de Contrato",
        "categoria": "Condiciones Contractuales",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Clasificación principal del contrato (indefinido / plazo fijo)",
        "efecto":    "Contratos a plazo fijo aumentan el riesgo al acercarse la fecha de vencimiento",
    },
    "Sociedad_enc": {
        "nombre":    "Sociedad / Empresa",
        "categoria": "Estructura Organizacional",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Sociedad legal a la que pertenece el empleado dentro del grupo empresarial",
        "efecto":    "Diferencias de condiciones y clima entre sociedades afectan la retención",
    },
    "variacion_nota_1a": {
        "nombre":    "Variación Nota Desempeño (último año)",
        "categoria": "Desempeño",
        "fuente":    "Sistema de Evaluaciones",
        "descripcion": "Diferencia entre la última evaluación y la del año anterior",
        "efecto":    "Una caída reciente en desempeño es una señal de alerta temprana de posible salida",
    },
    "familia_cargo_enc": {
        "nombre":    "Familia de Cargo",
        "categoria": "Cargo",
        "fuente":    "Descripción de Cargos",
        "descripcion": "Agrupación del cargo por especialidad (TI, Legal, Eléctrico, Ingeniería, etc.)",
        "efecto":    "Algunas familias tienen mayor escasez en el mercado y rotación diferenciada",
    },
    "experiencia_requerida_anios": {
        "nombre":    "Experiencia Requerida por el Cargo (años)",
        "categoria": "Cargo",
        "fuente":    "Descripción de Cargos",
        "descripcion": "Años de experiencia que exige el cargo según su perfil de puesto",
        "efecto":    "Cargos más especializados tienen menor oferta de mercado, lo que presiona la retención",
    },
    "demanda_mercado": {
        "nombre":    "Demanda del Cargo en el Mercado Laboral",
        "categoria": "Mercado Laboral",
        "fuente":    "Índice de mercado laboral externo",
        "descripcion": "Nivel de demanda del perfil del cargo por parte de otras empresas (0 = baja, 1 = alta)",
        "efecto":    "Mayor demanda externa = más ofertas recibidas por el empleado = mayor presión de fuga",
    },
    "Área de personal_enc": {
        "nombre":    "Área de Personal",
        "categoria": "Estructura Organizacional",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Área funcional de personal (técnica, administrativa, operaciones, etc.)",
        "efecto":    "Complementa la segmentación organizacional del empleado",
    },
    "nota_vs_empresa": {
        "nombre":    "Desempeño vs Promedio Empresa",
        "categoria": "Desempeño",
        "fuente":    "Sistema de Evaluaciones",
        "descripcion": "Diferencia entre la nota del empleado y el promedio general de la empresa",
        "efecto":    "Empleados sobre el promedio sin aumento son de alto riesgo de fuga por talento",
    },
    "Función_enc": {
        "nombre":    "Función / Cargo",
        "categoria": "Cargo",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Cargo o función específica del empleado en la estructura de puestos",
        "efecto":    "Ciertos cargos tienen patrones históricos de mayor rotación",
    },
    "Categoria_enc": {
        "nombre":    "Categoría Laboral",
        "categoria": "Clasificación Laboral",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Categoría del empleado dentro de la estructura de cargos (nivel jerárquico)",
        "efecto":    "Define nivel de responsabilidad y condiciones contractuales asociadas",
    },
    "tendencia_eval": {
        "nombre":    "Tendencia de Evaluaciones (últimos 2 años)",
        "categoria": "Desempeño",
        "fuente":    "Sistema de Evaluaciones",
        "descripcion": "Dirección de la trayectoria de desempeño: subiendo, estable o bajando",
        "efecto":    "Tendencia a la baja es señal anticipada de desvinculación próxima",
    },
    "antiguedad_anios": {
        "nombre":    "Antigüedad en la Empresa (años)",
        "categoria": "Historial Laboral",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Años que lleva el empleado en la empresa a la fecha del scoring",
        "efecto":    "Mayor riesgo en los primeros 1–3 años; después de 10 años el riesgo baja significativamente",
    },
    "variacion_salario_12m": {
        "nombre":    "Variación Salarial (últimos 12 meses)",
        "categoria": "Compensación",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Cambio porcentual del salario en el último año",
        "efecto":    "Sin aumento o con aumento mínimo aumenta el riesgo, especialmente en empleados de alto desempeño",
    },
    "Subgerencia_enc": {
        "nombre":    "Subgerencia",
        "categoria": "Estructura Organizacional",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Subgerencia a la que reporta el empleado",
        "efecto":    "Mayor granularidad organizacional para detectar focos de rotación por jefatura",
    },
    "meses_en_empresa": {
        "nombre":    "Meses en la Empresa",
        "categoria": "Historial Laboral",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Antigüedad expresada en meses (más precisa para períodos cortos)",
        "efecto":    "Los primeros 24 meses son el período crítico de mayor probabilidad de salida",
    },
    "División de personal_enc": {
        "nombre":    "División de Personal",
        "categoria": "Estructura Organizacional",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Subdivisión organizacional interna del empleado",
        "efecto":    "Diferencias de clima y condiciones entre divisiones impactan la retención",
    },
    "Gerencia_enc": {
        "nombre":    "Gerencia",
        "categoria": "Estructura Organizacional",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Gerencia a la que reporta el empleado",
        "efecto":    "El liderazgo y cultura de cada gerencia influye directamente en la retención",
    },
    "edad_anios": {
        "nombre":    "Edad del Empleado (años)",
        "categoria": "Demografía",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Edad del empleado al momento del scoring",
        "efecto":    "Empleados entre 25–35 años tienen mayor movilidad laboral por oportunidades de carrera",
    },
    "meses_sin_aumento": {
        "nombre":    "Meses sin Aumento Salarial",
        "categoria": "Compensación",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Cantidad de meses consecutivos sin incremento salarial efectivo",
        "efecto":    "A mayor tiempo sin aumento, mayor insatisfacción y presión de salida",
    },
    "ratio_salario_mercado": {
        "nombre":    "Ratio Salario vs Mercado",
        "categoria": "Compensación",
        "fuente":    "SAP RR.HH. / Bandas salariales",
        "descripcion": "Relación salario actual / promedio de mercado (1.0 = igual al mercado)",
        "efecto":    "Ratio menor a 1.0 indica subpago respecto al mercado; aumenta significativamente el riesgo",
    },
    "Clave de sexo_enc": {
        "nombre":    "Género",
        "categoria": "Demografía",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Género del empleado",
        "efecto":    "Captura diferencias estadísticas en patrones de rotación según género",
    },
    "Grupo de personal_enc": {
        "nombre":    "Grupo de Personal",
        "categoria": "Clasificación Laboral",
        "fuente":    "SAP RR.HH.",
        "descripcion": "Agrupación de personal por tipo (empleado, obrero, etc.)",
        "efecto":    "Define reglas contractuales y beneficios que influyen en la retención",
    },
    "tiene_evaluacion": {
        "nombre":    "Tiene Evaluación de Desempeño",
        "categoria": "Desempeño",
        "fuente":    "Sistema de Evaluaciones",
        "descripcion": "Indicador binario: 1 si el empleado tiene al menos una evaluación registrada",
        "efecto":    "Empleados sin evaluación tienen un perfil de riesgo diferente (más incierto)",
    },
    "desempenio_alto_sin_aumento": {
        "nombre":    "Alto Desempeño sin Aumento Reciente",
        "categoria": "Compensación / Desempeño",
        "fuente":    "Evaluaciones + SAP RR.HH.",
        "descripcion": "Flag: empleado con evaluación sobre el promedio de la empresa pero sin aumento en el último año",
        "efecto":    "Combinación de mayor riesgo: talento reconocido en rendimiento pero sin reconocimiento económico",
    },
}

# Colores por categoría (para colorear filas agrupadas)
COLORES_CATEGORIA = {
    "Clasificación Laboral":       "FFE8F4FD",
    "Estacionalidad":              "FFFEF9C3",
    "Compensación":                "FFFCE8E8",
    "Desempeño":                   "FFE8FCE8",
    "Condiciones Contractuales":   "FFF3E8FC",
    "Relaciones Laborales":        "FFFCE8F8",
    "Estructura Organizacional":   "FFE8ECFC",
    "Cargo":                       "FFFCF0E8",
    "Mercado Laboral":             "FFE8FCF8",
    "Historial Laboral":           "FFFCF8E8",
    "Demografía":                  "FFE8F8FC",
    "Compensación / Desempeño":    "FFFFF0E8",
}


def hoja_variables_prediccion(writer: pd.ExcelWriter) -> None:
    """
    Pestaña 7: Variables utilizadas en el modelo de predicción de riesgo.
    Muestra para cada variable: nombre amigable, categoría, fuente de datos,
    qué mide, su importancia en el modelo (%) y cómo afecta el riesgo.
    Diseñada para que un gerente entienda qué datos y cómo se usan.
    """
    if not ARCHIVO_IMPORTANCIA.exists():
        print(f"  Advertencia: {ARCHIVO_IMPORTANCIA.name} no existe. Omitiendo pestaña.")
        return

    df_imp = pd.read_csv(ARCHIVO_IMPORTANCIA, encoding="utf-8-sig")

    # Construir tabla enriquecida
    filas = []
    for _, row in df_imp.iterrows():
        feature = row["feature"]
        imp_pct = round(row["importancia"] * 100, 2)
        info    = DICT_VARIABLES.get(feature, {})
        filas.append({
            "#":                  int(row["rank"]),
            "Indicador":          info.get("nombre",      feature),
            "Categoría":          info.get("categoria",   "—"),
            "Fuente de Datos":    info.get("fuente",      "—"),
            "Qué mide":           info.get("descripcion", "—"),
            "Importancia (%)":    imp_pct,
            "Cómo afecta el riesgo de salida": info.get("efecto", "—"),
        })

    df_tabla = pd.DataFrame(filas)

    hoja_nombre = "Variables_Prediccion"
    ws = writer.book.create_sheet(hoja_nombre)

    # ── Título ────────────────────────────────────────────────────────────────
    ws.cell(row=1, column=1,
            value="VARIABLES UTILIZADAS EN EL MODELO DE PREDICCIÓN DE RIESGO").font = FUENTE_TITULO
    ws.merge_cells("A1:G1")

    ws.cell(row=2, column=1,
            value=(f"El modelo analiza {len(df_tabla)} indicadores de cada empleado para estimar "
                   "la probabilidad de salida voluntaria. La importancia indica cuánto pesa "
                   "cada variable en el cálculo final.")).font = Font(name="Calibri", italic=True,
                                                                       size=10, color="FF6B7280")
    ws.merge_cells("A2:G2")

    # ── Encabezados ───────────────────────────────────────────────────────────
    fila_enc = 4
    for col_idx, nombre_col in enumerate(df_tabla.columns, start=1):
        ws.cell(row=fila_enc, column=col_idx, value=nombre_col)
    estilo_encabezado(ws, fila_enc, len(df_tabla.columns))

    # ── Datos con color por categoría ─────────────────────────────────────────
    for row_idx, row_data in enumerate(df_tabla.itertuples(index=False), start=fila_enc + 1):
        categoria = row_data[2]  # columna "Categoría"
        color_cat = COLORES_CATEGORIA.get(categoria, COLOR_FILAS_PAR)
        fill_cat  = PatternFill(fill_type="solid", fgColor=color_cat)

        for col_idx, valor in enumerate(row_data, start=1):
            celda = ws.cell(row=row_idx, column=col_idx, value=valor)
            celda.fill      = fill_cat
            celda.font      = FUENTE_NORMAL
            celda.alignment = ALINEACION_IZQ

        # Columna "Importancia (%)" — resaltar y alinear al centro
        ws.cell(row=row_idx, column=6).alignment = ALINEACION_CENTRO
        ws.cell(row=row_idx, column=6).font = Font(name="Calibri", bold=True, size=10)

    # ── Formato condicional barra de datos en columna Importancia ─────────────
    col_imp_letter = get_column_letter(6)
    rango_imp = f"{col_imp_letter}{fila_enc + 1}:{col_imp_letter}{fila_enc + len(df_tabla)}"
    ws.conditional_formatting.add(
        rango_imp,
        DataBarRule(start_type="num", start_value=0,
                    end_type="num",   end_value=df_tabla["Importancia (%)"].max(),
                    color="2563EB"),
    )

    # ── Leyenda de categorías ─────────────────────────────────────────────────
    fila_ley = fila_enc + len(df_tabla) + 2
    ws.cell(row=fila_ley, column=1, value="CATEGORÍAS DE INDICADORES").font = Font(
        name="Calibri", bold=True, size=10, color=COLOR_ENCABEZADO[2:])

    categorias_unicas = df_tabla["Categoría"].unique()
    for i, cat in enumerate(sorted(categorias_unicas)):
        fila_c = fila_ley + 1 + i
        color  = COLORES_CATEGORIA.get(cat, COLOR_FILAS_PAR)
        celda  = ws.cell(row=fila_c, column=1, value=cat)
        celda.fill = PatternFill(fill_type="solid", fgColor=color)
        celda.font = FUENTE_NORMAL
        celda.alignment = ALINEACION_IZQ

    # ── Anchos de columna ──────────────────────────────────────────────────────
    anchos = {"A": 5, "B": 32, "C": 24, "D": 28, "E": 55, "F": 15, "G": 60}
    for letra, ancho in anchos.items():
        ws.column_dimensions[letra].width = ancho

    # Alto de filas de datos (para que el texto largo sea legible)
    for fila in range(fila_enc + 1, fila_enc + len(df_tabla) + 1):
        ws.row_dimensions[fila].height = 36

    ws.freeze_panes = f"A{fila_enc + 1}"
    print(f"  Pestaña '{hoja_nombre}' creada con {len(df_tabla)} variables.")


def hoja_metodologia_cargos(writer: pd.ExcelWriter) -> None:
    """
    Pestaña 8: Metodología del índice de criticidad de cargos.
    Explica los 4 componentes con sus pesos, sub-índices y variables utilizadas.
    """
    hoja_nombre = "Metod_Cargos_Criticos"
    ws = writer.book.create_sheet(hoja_nombre)

    # ── Título ────────────────────────────────────────────────────────────────
    ws.cell(row=1, column=1,
            value="METODOLOGÍA — ÍNDICE DE CRITICIDAD DE CARGOS").font = FUENTE_TITULO
    ws.merge_cells("A1:F1")

    ws.cell(row=2, column=1,
            value=("El índice identifica qué cargos representan mayor riesgo para la operación "
                   "si quedan vacantes. Combina 4 dimensiones con pesos diferenciados. "
                   "Resultado: valor entre 0 y 1 donde 1 = máxima criticidad.")).font = Font(
        name="Calibri", italic=True, size=10, color="FF6B7280")
    ws.merge_cells("A2:F2")

    # ── Tabla 1: Componentes principales ─────────────────────────────────────
    ws.cell(row=4, column=1, value="1. COMPONENTES DEL ÍNDICE DE CRITICIDAD").font = Font(
        name="Calibri", bold=True, size=11, color=COLOR_ENCABEZADO[2:])

    componentes = [
        {
            "Componente":      "Tasa de Salida Histórica",
            "Peso":            "30%",
            "Fuente de Datos": "Histórico de dotación (SAP)",
            "Qué mide":        "Probabilidad histórica de que el cargo quede vacante por salida voluntaria",
            "Por qué importa": "Un cargo que históricamente pierde personas frecuentemente tiene mayor urgencia de atención",
        },
        {
            "Componente":      "Volatilidad del Equipo",
            "Peso":            "15%",
            "Fuente de Datos": "Histórico de dotación (SAP)",
            "Qué mide":        "Antigüedad promedio del equipo en el cargo (promedio bajo = equipo joven = más inestable)",
            "Por qué importa": "Equipos con poca antigüedad tienen menos experiencia acumulada y mayor riesgo de quiebre",
        },
        {
            "Componente":      "Índice de Reemplazabilidad",
            "Peso":            "45%",
            "Fuente de Datos": "SAP + Descripción de cargos + Mercado laboral",
            "Qué mide":        "Qué tan difícil es cubrir la vacante rápidamente (internamente o contratando en el mercado)",
            "Por qué importa": "El componente más relevante: si el cargo queda vacante y no se puede cubrir, el impacto operacional es alto",
        },
        {
            "Componente":      "Demanda Laboral Externa",
            "Peso":            "10%",
            "Fuente de Datos": "Índice de mercado laboral externo",
            "Qué mide":        "Cuántas empresas compiten por el mismo perfil en el mercado laboral",
            "Por qué importa": "Mayor demanda externa = más probabilidad de que el empleado reciba ofertas y se vaya",
        },
    ]
    df_comp = pd.DataFrame(componentes)

    fila_enc_comp = 5
    for col_idx, nombre_col in enumerate(df_comp.columns, start=1):
        ws.cell(row=fila_enc_comp, column=col_idx, value=nombre_col)
    estilo_encabezado(ws, fila_enc_comp, len(df_comp.columns))

    colores_comp = ["FFE8F0FE", "FFFCE8E8", "FFFEF3E8", "FFE8FCF3"]
    for i, (_, row_data) in enumerate(df_comp.iterrows()):
        fila = fila_enc_comp + 1 + i
        fill = PatternFill(fill_type="solid", fgColor=colores_comp[i])
        for col_idx, valor in enumerate(row_data, start=1):
            celda = ws.cell(row=fila, column=col_idx, value=valor)
            celda.fill      = fill
            celda.font      = FUENTE_NORMAL
            celda.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        # Peso en negrita y centrado
        ws.cell(row=fila, column=2).font      = Font(name="Calibri", bold=True, size=11)
        ws.cell(row=fila, column=2).alignment = ALINEACION_CENTRO
        ws.row_dimensions[fila].height = 50

    # ── Tabla 2: Detalle sub-índice de reemplazabilidad ───────────────────────
    fila_sub = fila_enc_comp + len(df_comp) + 3
    ws.cell(row=fila_sub, column=1,
            value="2. DETALLE DEL ÍNDICE DE REEMPLAZABILIDAD (componente de mayor peso: 45%)").font = Font(
        name="Calibri", bold=True, size=11, color=COLOR_ENCABEZADO[2:])

    subindices = [
        {
            "Sub-componente":   "Cobertura Interna",
            "Peso dentro\ndel índice": "55%",
            "Fuente":          "SAP RR.HH.",
            "Lógica de cálculo": (
                "¿Hay alguien que pueda cubrir inmediatamente?\n"
                "• Headcount = 1 → riesgo = 100% (nadie puede cubrir)\n"
                "• Headcount ≥ 2 → riesgo = % del equipo con menos de 2 años de antigüedad\n"
                "  (se considera que con < 2 años no se tiene experiencia suficiente para asumir)"
            ),
        },
        {
            "Sub-componente":   "Escasez Externa",
            "Peso dentro\ndel índice": "45%",
            "Fuente":          "Descripción de cargos + Mercado laboral externo",
            "Lógica de cálculo": (
                "¿Es difícil contratar externamente?\n"
                "• 60% → Años de experiencia requeridos por el cargo\n"
                "         (más años exigidos = más difícil encontrar candidatos)\n"
                "• 40% → Demanda del perfil en el mercado laboral externo\n"
                "         (más demanda = más competencia al contratar)"
            ),
        },
    ]
    df_sub = pd.DataFrame(subindices)

    fila_enc_sub = fila_sub + 1
    for col_idx, nombre_col in enumerate(df_sub.columns, start=1):
        ws.cell(row=fila_enc_sub, column=col_idx, value=nombre_col)
    estilo_encabezado(ws, fila_enc_sub, len(df_sub.columns), color=COLOR_SUBENCABEZADO)

    for i, (_, row_data) in enumerate(df_sub.iterrows()):
        fila = fila_enc_sub + 1 + i
        fill = PatternFill(fill_type="solid", fgColor="FFF8FAFF")
        for col_idx, valor in enumerate(row_data, start=1):
            celda = ws.cell(row=fila, column=col_idx, value=valor)
            celda.fill      = fill
            celda.font      = FUENTE_NORMAL
            celda.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws.cell(row=fila, column=2).font      = Font(name="Calibri", bold=True, size=11)
        ws.cell(row=fila, column=2).alignment = ALINEACION_CENTRO
        ws.row_dimensions[fila].height = 80

    # ── Tabla 3: Semáforo de criticidad ───────────────────────────────────────
    fila_sem = fila_enc_sub + len(df_sub) + 3
    ws.cell(row=fila_sem, column=1,
            value="3. INTERPRETACIÓN DEL RESULTADO (SEMÁFORO)").font = Font(
        name="Calibri", bold=True, size=11, color=COLOR_ENCABEZADO[2:])

    semaforo = [
        {"Nivel":           "Alta criticidad",
         "Umbral":          "≥ Percentil 75 del índice",
         "Clasificación":   "Crítico",
         "Interpretación":  "Cargo de alto impacto operacional si queda vacante. Requiere plan de sucesión activo."},
        {"Nivel":           "Media criticidad",
         "Umbral":          "Percentil 50–75",
         "Clasificación":   "No Crítico (vigilancia)",
         "Interpretación":  "Cargo con riesgo moderado. Monitorear y preparar cobertura interna."},
        {"Nivel":           "Baja criticidad",
         "Umbral":          "< Percentil 50 del índice",
         "Clasificación":   "No Crítico",
         "Interpretación":  "Cargo con suficiente cobertura y baja tasa de salida histórica."},
    ]
    df_sem = pd.DataFrame(semaforo)

    fila_enc_sem = fila_sem + 1
    for col_idx, nombre_col in enumerate(df_sem.columns, start=1):
        ws.cell(row=fila_enc_sem, column=col_idx, value=nombre_col)
    estilo_encabezado(ws, fila_enc_sem, len(df_sem.columns))

    colores_sem = [COLOR_ALTO, COLOR_MEDIO, COLOR_BAJO]
    for i, (_, row_data) in enumerate(df_sem.iterrows()):
        fila = fila_enc_sem + 1 + i
        for col_idx, valor in enumerate(row_data, start=1):
            celda = ws.cell(row=fila, column=col_idx, value=valor)
            celda.font      = FUENTE_NORMAL
            celda.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            celda.fill      = PatternFill(fill_type="solid", fgColor=COLOR_FILAS_PAR)
        # Colorear columna "Nivel" con el color del semáforo
        celda_niv = ws.cell(row=fila, column=1)
        celda_niv.fill      = PatternFill(fill_type="solid", fgColor=colores_sem[i])
        celda_niv.font      = Font(name="Calibri", bold=True, color="FFFFFFFF", size=10)
        celda_niv.alignment = ALINEACION_CENTRO
        ws.row_dimensions[fila].height = 30

    # ── Anchos de columna ──────────────────────────────────────────────────────
    anchos_tabla1 = {"A": 28, "B": 8, "C": 30, "D": 48, "E": 60}
    for letra, ancho in anchos_tabla1.items():
        ws.column_dimensions[letra].width = ancho
    ws.column_dimensions["F"].width = 10

    ws.freeze_panes = "A5"
    print(f"  Pestaña '{hoja_nombre}' creada.")


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 60)
    print("  EXPORTACIÓN A EXCEL — REPORTE RIESGO MENSUAL")
    print("=" * 60)

    print(f"\nGenerando archivo: {ARCHIVO_REPORTE}")

    # Usar ExcelWriter con openpyxl
    with pd.ExcelWriter(
        ARCHIVO_REPORTE,
        engine="openpyxl",
        mode="w",
    ) as writer:

        # Crear hoja temporal para que el workbook no esté vacío
        pd.DataFrame().to_excel(writer, sheet_name="_tmp")

        print("\nConstruyendo pestañas:")

        # 1. Scores actuales
        hoja_scores_actuales(writer)

        # 2. Histórico de salidas
        hoja_historico_salidas(writer)

        # 3. Cargos críticos
        hoja_cargos_criticos(writer)

        # 4. Métricas del modelo
        hoja_metricas_modelo(writer)

        # 5. Importancia de variables
        hoja_importancia_variables(writer)

        # 6. Resumen ejecutivo (se crea con openpyxl directo)
        hoja_resumen_ejecutivo(writer)

        # 7. Variables del modelo de predicción (para gerencia)
        hoja_variables_prediccion(writer)

        # 8. Metodología índice de criticidad de cargos (para gerencia)
        hoja_metodologia_cargos(writer)

        # Eliminar hoja temporal
        if "_tmp" in writer.book.sheetnames:
            del writer.book["_tmp"]

        # Ordenar pestañas
        orden = [
            "Resumen_Ejecutivo",
            "Scores_Actuales",
            "Historico_Salidas",
            "Cargos_Criticos",
            "Variables_Prediccion",
            "Metod_Cargos_Criticos",
            "Metricas_Modelo",
            "Importancia_Variables",
        ]
        hojas_existentes = writer.book.sheetnames
        hojas_ordenadas  = [h for h in orden if h in hojas_existentes]
        hojas_restantes  = [h for h in hojas_existentes if h not in orden]
        for i, nombre_hoja in enumerate(hojas_ordenadas + hojas_restantes):
            writer.book.move_sheet(nombre_hoja, offset=i - writer.book.sheetnames.index(nombre_hoja))

    print(f"\n{'=' * 60}")
    print(f"  Archivo Excel generado exitosamente:")
    print(f"  {ARCHIVO_REPORTE}")
    tamanio_mb = ARCHIVO_REPORTE.stat().st_size / (1024 * 1024)
    print(f"  Tamaño: {tamanio_mb:.2f} MB")
    print(f"\n  Exportacion completada exitosamente.")


if __name__ == "__main__":
    main()
