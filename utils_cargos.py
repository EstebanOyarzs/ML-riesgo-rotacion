"""
utils_cargos.py
===============
Funciones compartidas para procesar el archivo Descripcion_cargos.xlsx.
Usado por 01_preparacion_datos.py y 04_cargos_criticos.py.
"""

import re
import unicodedata
import numpy as np
import pandas as pd

from config import ARCHIVO_DESC_CARGOS, COL_FUNCION


# =============================================================================
# CONSTANTES
# =============================================================================

# Familias de cargo clasificadas por keywords en el campo Formación
# El orden importa: se toma la primera coincidencia
KEYWORDS_FAMILIA = [
    ("Técnico Eléctrico",   ["electri", "electrici"]),
    ("TI / Sistemas",       ["inform", "computaci", "sistemas", "software", "datos"]),
    ("Ingeniería Civil",    ["civil industrial", "civil en", "civil "]),
    ("Legal",               ["derecho", "legal", "jurídic", "juridic"]),
    ("Medio Ambiente",      ["ambiental", "forestal", "recursos naturales"]),
    ("Prevención Riesgos",  ["prevenci", "seguridad laboral", "riesgos"]),
    ("RRHH / Personas",     ["psicolog", "trabajo social", "recursos humanos", "rrhh"]),
    ("Finanzas / Auditoría",["contador", "contabilidad", "auditoria", "auditor"]),
    ("Comunicaciones",      ["periodismo", "comunicaci", "relaciones publicas"]),
    ("Administración",      ["administraci", "ingeniería comercial", "ingenieria comercial",
                             "gestión de negocios", "gestion de negocios"]),
    ("Ingeniería General",  ["ingeniería", "ingenieria"]),
    ("Técnico Medio",       ["tecnico", "técnico"]),
]

# Valor por defecto cuando no hay información
EXPERIENCIA_DEFAULT = 3   # años (mediana aproximada del dataset)
FAMILIA_DEFAULT     = "Otro"


# =============================================================================
# FUNCIONES DE PARSING
# =============================================================================

def normalizar_texto(s: str) -> str:
    """Convierte a minúsculas, elimina tildes y caracteres especiales."""
    s = str(s).lower().strip()
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def parsear_experiencia(valor) -> int:
    """
    Convierte el campo Experiencia a número entero de años.
    Ejemplos:
      '4 años'             → 4
      '1 año'              → 1
      'Sin experiencia...' → 0
      '9 años o más'       → 9
      0                    → 0
    """
    if pd.isna(valor):
        return EXPERIENCIA_DEFAULT
    s = str(valor).strip().lower()
    if "sin experiencia" in s or s == "0":
        return 0
    numeros = re.findall(r"\d+", s)
    if numeros:
        return int(numeros[0])
    return EXPERIENCIA_DEFAULT


def clasificar_familia(formacion) -> str:
    """
    Clasifica la familia de cargo según la formación requerida.
    Aplica keywords en orden de prioridad; retorna FAMILIA_DEFAULT si no hay match.
    """
    if pd.isna(formacion):
        return FAMILIA_DEFAULT
    texto = normalizar_texto(str(formacion))
    for familia, keywords in KEYWORDS_FAMILIA:
        for kw in keywords:
            if kw in texto:
                return familia
    return FAMILIA_DEFAULT


# =============================================================================
# CARGA Y PROCESAMIENTO
# =============================================================================

def cargar_descripcion_cargos() -> pd.DataFrame:
    """
    Carga Descripcion_cargos.xlsx y retorna un DataFrame con:
      - cargo_norm               : nombre de cargo normalizado (para join)
      - cargo_original           : nombre original
      - experiencia_requerida    : texto original
      - experiencia_anios        : entero de años requeridos
      - formacion                : texto original de formación
      - familia_cargo            : familia clasificada por keyword

    Si el archivo no existe, retorna DataFrame vacío con las mismas columnas.
    """
    cols_resultado = [
        "cargo_norm", "cargo_original",
        "experiencia_requerida", "experiencia_anios",
        "formacion", "familia_cargo",
    ]

    if not ARCHIVO_DESC_CARGOS.exists():
        print(f"  Advertencia: {ARCHIVO_DESC_CARGOS.name} no encontrado.")
        return pd.DataFrame(columns=cols_resultado)

    df = pd.read_excel(ARCHIVO_DESC_CARGOS, engine="calamine")
    df.columns = df.columns.str.strip()

    # Renombrar columnas (tolerante a variantes de encoding)
    col_cargo      = next((c for c in df.columns if "cargo" in c.lower()), None)
    col_formacion  = next((c for c in df.columns if "formaci" in c.lower()), None)
    col_experiencia= next((c for c in df.columns if "experiencia" in c.lower()), None)

    if col_cargo is None:
        print("  Advertencia: columna 'Cargo' no encontrada en Descripcion_cargos.xlsx")
        return pd.DataFrame(columns=cols_resultado)

    df_out = pd.DataFrame()
    df_out["cargo_original"]        = df[col_cargo].fillna("").astype(str).str.strip()
    df_out["cargo_norm"]            = df_out["cargo_original"].apply(normalizar_texto)
    df_out["experiencia_requerida"] = df[col_experiencia].fillna("") if col_experiencia else ""
    df_out["experiencia_anios"]     = df_out["experiencia_requerida"].apply(parsear_experiencia)
    df_out["formacion"]             = df[col_formacion].fillna("") if col_formacion else ""
    df_out["familia_cargo"]         = df_out["formacion"].apply(clasificar_familia)

    # Eliminar duplicados: si un cargo aparece más de una vez, conservar el primero
    df_out = df_out.drop_duplicates(subset=["cargo_norm"], keep="first")
    df_out = df_out[df_out["cargo_norm"] != ""].reset_index(drop=True)

    return df_out


def enriquecer_funciones(
    df_funciones: pd.Series,
    df_desc: pd.DataFrame,
) -> pd.DataFrame:
    """
    Une funciones del historial con datos de Descripcion_cargos.

    Estrategia de match (en orden):
      1. Match exacto por nombre normalizado
      2. Función contiene el cargo (substring)
      3. Cargo contiene la función (substring)
      → Sin match: valores por defecto

    Retorna DataFrame con índice igual al de df_funciones, columnas:
      - familia_cargo
      - experiencia_anios
      - match_tipo   ('exacto', 'substring', 'sin_match')
    """
    if df_desc.empty:
        return pd.DataFrame({
            "familia_cargo":   FAMILIA_DEFAULT,
            "experiencia_anios": EXPERIENCIA_DEFAULT,
            "match_tipo":      "sin_match",
        }, index=df_funciones.index)

    # Construir lookup exacto: cargo_norm → (familia, experiencia)
    lookup = df_desc.set_index("cargo_norm")[["familia_cargo", "experiencia_anios"]].to_dict("index")

    # Construir lista de (cargo_norm, familia, experiencia) para substring matching
    lista_cargos = list(df_desc[["cargo_norm", "familia_cargo", "experiencia_anios"]].itertuples(index=False))

    resultados = []
    for func in df_funciones:
        func_norm = normalizar_texto(func)

        # 1. Match exacto
        if func_norm in lookup:
            datos = lookup[func_norm]
            resultados.append((datos["familia_cargo"], datos["experiencia_anios"], "exacto"))
            continue

        # 2. Buscar cargo que sea substring de la función (ej: "Analista" en "Analista Senior")
        match = None
        for cargo_norm, familia, exp in lista_cargos:
            if cargo_norm and cargo_norm in func_norm:
                match = (familia, exp, "substring")
                break
            if func_norm and func_norm in cargo_norm:
                match = (familia, exp, "substring")
                break

        if match:
            resultados.append(match)
        else:
            resultados.append((FAMILIA_DEFAULT, EXPERIENCIA_DEFAULT, "sin_match"))

    return pd.DataFrame(
        resultados,
        columns=["familia_cargo", "experiencia_anios", "match_tipo"],
        index=df_funciones.index,
    )
