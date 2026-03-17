"""
06_cargar_postgres.py
=====================
Carga los resultados del pipeline de riesgo de rotación en PostgreSQL.

Tablas que gestiona:
  ml_riesgo_scores    → scores de riesgo por empleado (histórico mensual)
  ml_cargos_criticos  → criticidad de cargos por período de ejecución
  ml_metricas_modelo  → métricas de validación cruzada del modelo

Comportamiento:
  - Crea las tablas si no existen (idempotente).
  - Acumula histórico: cada mes agrega filas nuevas sin borrar las anteriores.
  - Evita duplicados: ON CONFLICT DO NOTHING por (periodo_scoring, clave_unica).
  - Si el pipeline se re-ejecuta en el mismo mes, no genera duplicados.

Uso:
  python 06_cargar_postgres.py           → carga el período más reciente
  python 06_cargar_postgres.py --test    → solo verifica la conexión y muestra conteos
"""

import sys
import pandas as pd
import numpy as np
from datetime import datetime

try:
    import psycopg2
    from psycopg2.extras import execute_values
except ImportError:
    print("  ERROR: psycopg2 no instalado.")
    print("  Ejecute: py -m pip install psycopg2-binary")
    sys.exit(1)

from config import (
    ARCHIVO_SCORES, ARCHIVO_CARGOS, ARCHIVO_METRICAS,
    POSTGRES_CONFIG,
    PG_TABLA_SCORES, PG_TABLA_CARGOS, PG_TABLA_METRICAS,
)


# =============================================================================
# DEFINICIÓN DE TABLAS (DDL)
# =============================================================================

DDL_SCORES = f"""
CREATE TABLE IF NOT EXISTS {PG_TABLA_SCORES} (
    id                  SERIAL PRIMARY KEY,
    periodo_scoring     VARCHAR(7)   NOT NULL,
    anio                SMALLINT,
    mes                 SMALLINT,
    numero_personal     VARCHAR(150),
    cod_sap             VARCHAR(20),
    rut                 VARCHAR(20),
    nombre_superior     VARCHAR(200),
    sociedad            VARCHAR(100),
    gerencia            VARCHAR(200),
    unidad_organizativa VARCHAR(200),
    subgerencia         VARCHAR(200),
    funcion             VARCHAR(200),
    division_personal   VARCHAR(200),
    area_personal       VARCHAR(100),
    clase_contrato      VARCHAR(100),
    grupo_personal      VARCHAR(100),
    antiguedad_anios    NUMERIC(6,2),
    edad_anios          NUMERIC(5,2),
    meses_en_empresa    NUMERIC(7,1),
    periodo             INTEGER,
    prob_salida         NUMERIC(6,4),
    score_pct           NUMERIC(6,2),
    nivel_riesgo             VARCHAR(10),
    semaforo_riesgo          VARCHAR(30),
    ranking_riesgo           SMALLINT,
    nivel_criticidad_cargo   VARCHAR(30),
    clasificacion_cargo      VARCHAR(20),
    indice_criticidad_cargo  NUMERIC(6,4),
    rank_criticidad_cargo    SMALLINT,
    fecha_carga              TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (periodo_scoring, numero_personal)
);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS sociedad                VARCHAR(100);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS unidad_organizativa     VARCHAR(200);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS cod_sap                 VARCHAR(20);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS nivel_criticidad_cargo  VARCHAR(30);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS clasificacion_cargo     VARCHAR(20);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS indice_criticidad_cargo NUMERIC(6,4);
ALTER TABLE {PG_TABLA_SCORES} ADD COLUMN IF NOT EXISTS rank_criticidad_cargo   SMALLINT;
CREATE INDEX IF NOT EXISTS idx_scores_periodo  ON {PG_TABLA_SCORES} (periodo_scoring);
CREATE INDEX IF NOT EXISTS idx_scores_gerencia ON {PG_TABLA_SCORES} (gerencia);
CREATE INDEX IF NOT EXISTS idx_scores_riesgo   ON {PG_TABLA_SCORES} (nivel_riesgo);
CREATE INDEX IF NOT EXISTS idx_scores_sociedad ON {PG_TABLA_SCORES} (sociedad);
"""

# Vistas que filtran al período más reciente — Power BI conecta a estas
DDL_VISTAS = f"""
CREATE OR REPLACE VIEW v_scores_actual AS
SELECT *
FROM {PG_TABLA_SCORES}
WHERE periodo_scoring = (SELECT MAX(periodo_scoring) FROM {PG_TABLA_SCORES});

CREATE OR REPLACE VIEW v_cargos_actual AS
SELECT *
FROM {PG_TABLA_CARGOS}
WHERE periodo_scoring = (SELECT MAX(periodo_scoring) FROM {PG_TABLA_CARGOS});

CREATE OR REPLACE VIEW v_metricas_actual AS
SELECT *
FROM {PG_TABLA_METRICAS}
WHERE periodo_scoring = (SELECT MAX(periodo_scoring) FROM {PG_TABLA_METRICAS});
"""

DDL_CARGOS = f"""
CREATE TABLE IF NOT EXISTS {PG_TABLA_CARGOS} (
    id                          SERIAL PRIMARY KEY,
    periodo_scoring             VARCHAR(7)   NOT NULL,
    anio                        SMALLINT,
    mes                         SMALLINT,
    funcion                     VARCHAR(200),
    familia_cargo               VARCHAR(100),
    n_registros_historicos      INTEGER,
    n_salidas_historicas        INTEGER,
    tasa_salida_pct             NUMERIC(6,2),
    antiguedad_promedio         NUMERIC(5,1),
    antiguedad_mediana          NUMERIC(5,1),
    headcount_actual            SMALLINT,
    headcount_maximo_historico  SMALLINT,
    empleados_unicos_historicos SMALLINT,
    n_potenciales_sucesores     SMALLINT,
    pct_equipo_junior           NUMERIC(5,3),
    tiene_sucesor_interno       SMALLINT,
    experiencia_requerida_anios NUMERIC(4,1),
    demanda_mercado             NUMERIC(4,3),
    indice_reemplazabilidad     NUMERIC(6,4),
    indice_criticidad           NUMERIC(6,4),
    clasificacion               VARCHAR(20),
    nivel_criticidad            VARCHAR(30),
    rank_criticidad             SMALLINT,
    umbral_criticidad_p75       NUMERIC(6,4),
    umbral_criticidad_p50       NUMERIC(6,4),
    fecha_carga                 TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (periodo_scoring, funcion)
);
CREATE INDEX IF NOT EXISTS idx_cargos_periodo        ON {PG_TABLA_CARGOS} (periodo_scoring);
CREATE INDEX IF NOT EXISTS idx_cargos_clasificacion  ON {PG_TABLA_CARGOS} (clasificacion);
CREATE INDEX IF NOT EXISTS idx_cargos_nivel          ON {PG_TABLA_CARGOS} (nivel_criticidad);
CREATE INDEX IF NOT EXISTS idx_cargos_sucesor        ON {PG_TABLA_CARGOS} (tiene_sucesor_interno);
-- Agregar columnas nuevas si la tabla ya existia (idempotente)
ALTER TABLE {PG_TABLA_CARGOS} ADD COLUMN IF NOT EXISTS n_potenciales_sucesores  SMALLINT;
ALTER TABLE {PG_TABLA_CARGOS} ADD COLUMN IF NOT EXISTS pct_equipo_junior        NUMERIC(5,3);
ALTER TABLE {PG_TABLA_CARGOS} ADD COLUMN IF NOT EXISTS tiene_sucesor_interno    SMALLINT;
ALTER TABLE {PG_TABLA_CARGOS} ADD COLUMN IF NOT EXISTS indice_reemplazabilidad  NUMERIC(6,4);
"""

DDL_METRICAS = f"""
CREATE TABLE IF NOT EXISTS {PG_TABLA_METRICAS} (
    id                    SERIAL PRIMARY KEY,
    periodo_scoring       VARCHAR(7)  NOT NULL,
    anio                  SMALLINT,
    mes                   SMALLINT,
    fold                  VARCHAR(20),
    entidad               VARCHAR(100),
    periodo_train_inicio  INTEGER,
    periodo_train_fin     INTEGER,
    periodo_test_inicio   INTEGER,
    periodo_test_fin      INTEGER,
    n_train               INTEGER,
    n_test                INTEGER,
    n_salidas_test        INTEGER,
    auc_roc               NUMERIC(6,4),
    avg_precision         NUMERIC(6,4),
    precision             NUMERIC(6,4),
    recall                NUMERIC(6,4),
    f1                    NUMERIC(6,4),
    scale_pos_weight      NUMERIC(8,2),
    fecha_carga           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (periodo_scoring, fold)
);
CREATE INDEX IF NOT EXISTS idx_metricas_periodo ON {PG_TABLA_METRICAS} (periodo_scoring);
ALTER TABLE {PG_TABLA_METRICAS} ADD COLUMN IF NOT EXISTS entidad VARCHAR(100);
"""


# =============================================================================
# CONEXIÓN
# =============================================================================

def conectar() -> psycopg2.extensions.connection:
    """Abre y retorna una conexión a PostgreSQL."""
    conn = psycopg2.connect(**POSTGRES_CONFIG)
    conn.autocommit = False
    return conn


def crear_tablas(conn) -> None:
    """Crea las tres tablas, índices y vistas si no existen."""
    with conn.cursor() as cur:
        cur.execute(DDL_SCORES)
        cur.execute(DDL_CARGOS)
        cur.execute(DDL_METRICAS)
        cur.execute(DDL_VISTAS)
    conn.commit()
    print("  Tablas y vistas verificadas / creadas.")


# =============================================================================
# PREPARACIÓN DE DATOS
# =============================================================================

def _limpiar(val):
    """Convierte NaN/inf a None y numpy scalars a tipos Python nativos para psycopg2."""
    if val is None:
        return None
    try:
        if np.isnan(val) or np.isinf(val):
            return None
    except (TypeError, ValueError):
        pass
    # Psycopg2 no serializa numpy scalars directamente — convertir a tipos nativos
    if isinstance(val, np.integer):
        return int(val)
    if isinstance(val, np.floating):
        return float(val)
    if isinstance(val, np.bool_):
        return bool(val)
    return val


def preparar_scores(periodo_scoring: str) -> list[tuple]:
    """Lee scores_mensuales.csv y prepara tuplas para inserción."""
    df = pd.read_csv(ARCHIVO_SCORES, encoding="utf-8-sig")

    # Derivar año y mes desde "YYYY-MM"
    anio = int(periodo_scoring[:4])
    mes  = int(periodo_scoring[5:7])

    filas = []
    for _, r in df.iterrows():
        filas.append((
            periodo_scoring,
            anio,
            mes,
            _limpiar(r.get("Número de personal")),
            _limpiar(r.get("Cód SAP")),
            _limpiar(r.get("RUT")),
            _limpiar(r.get("Nombre del superior (GO)")),
            _limpiar(r.get("Sociedad")),
            _limpiar(r.get("Gerencia")),
            _limpiar(r.get("Unidad organizativa")),
            _limpiar(r.get("Subgerencia")),
            _limpiar(r.get("Función")),
            _limpiar(r.get("División de personal")),
            _limpiar(r.get("Área de personal")),
            _limpiar(r.get("Clase de contrato")),
            _limpiar(r.get("Grupo de personal")),
            _limpiar(r.get("antiguedad_anios")),
            _limpiar(r.get("edad_anios")),
            _limpiar(r.get("meses_en_empresa")),
            _limpiar(r.get("periodo")),
            _limpiar(r.get("prob_salida")),
            _limpiar(r.get("score_pct")),
            _limpiar(r.get("nivel_riesgo")),
            _limpiar(r.get("semaforo_riesgo")),
            _limpiar(r.get("ranking_riesgo")),
            _limpiar(r.get("nivel_criticidad_cargo")),
            _limpiar(r.get("clasificacion_cargo")),
            _limpiar(r.get("indice_criticidad_cargo")),
            _limpiar(r.get("rank_criticidad_cargo")),
        ))
    return filas


def preparar_cargos(periodo_scoring: str) -> list[tuple]:
    """Lee cargos_criticos.csv y prepara tuplas para inserción."""
    df = pd.read_csv(ARCHIVO_CARGOS, encoding="utf-8-sig")

    anio = int(periodo_scoring[:4])
    mes  = int(periodo_scoring[5:7])

    filas = []
    for _, r in df.iterrows():
        filas.append((
            periodo_scoring,
            anio,
            mes,
            _limpiar(r.get("Función")),
            _limpiar(r.get("familia_cargo")),
            _limpiar(r.get("n_registros_historicos")),
            _limpiar(r.get("n_salidas_historicas")),
            _limpiar(r.get("tasa_salida_pct")),
            _limpiar(r.get("antiguedad_promedio")),
            _limpiar(r.get("antiguedad_mediana")),
            _limpiar(r.get("headcount_actual")),
            _limpiar(r.get("headcount_maximo_historico")),
            _limpiar(r.get("empleados_unicos_historicos")),
            _limpiar(r.get("n_potenciales_sucesores")),
            _limpiar(r.get("pct_equipo_junior")),
            _limpiar(r.get("tiene_sucesor_interno")),
            _limpiar(r.get("experiencia_requerida_anios")),
            _limpiar(r.get("demanda_mercado")),
            _limpiar(r.get("indice_reemplazabilidad")),
            _limpiar(r.get("indice_criticidad")),
            _limpiar(r.get("clasificacion")),
            _limpiar(r.get("nivel_criticidad")),
            _limpiar(r.get("rank_criticidad")),
            _limpiar(r.get("umbral_criticidad_p75")),
            _limpiar(r.get("umbral_criticidad_p50")),
        ))
    return filas


def preparar_metricas(periodo_scoring: str) -> list[tuple]:
    """Lee metricas_modelo.csv y prepara tuplas para inserción."""
    df = pd.read_csv(ARCHIVO_METRICAS, encoding="utf-8-sig")

    anio = int(periodo_scoring[:4])
    mes  = int(periodo_scoring[5:7])

    filas = []
    for _, r in df.iterrows():
        filas.append((
            periodo_scoring,
            anio,
            mes,
            str(r.get("fold", "")),
            _limpiar(r.get("periodo_train_inicio")),
            _limpiar(r.get("periodo_train_fin")),
            _limpiar(r.get("periodo_test_inicio")),
            _limpiar(r.get("periodo_test_fin")),
            _limpiar(r.get("n_train")),
            _limpiar(r.get("n_test")),
            _limpiar(r.get("n_salidas_test")),
            _limpiar(r.get("auc_roc")),
            _limpiar(r.get("avg_precision")),
            _limpiar(r.get("precision")),
            _limpiar(r.get("recall")),
            _limpiar(r.get("f1")),
            _limpiar(r.get("scale_pos_weight")),
            _limpiar(r.get("entidad")),
        ))
    return filas


# =============================================================================
# INSERCIÓN
# =============================================================================

def insertar(conn, tabla: str, columnas: list[str], filas: list[tuple]) -> int:
    """
    Inserta filas en la tabla usando execute_values (bulk insert).
    Usa ON CONFLICT DO NOTHING para evitar duplicados si se re-ejecuta.
    Retorna el número de filas insertadas.
    """
    if not filas:
        return 0

    cols_str = ", ".join(columnas)
    sql = (
        f"INSERT INTO {tabla} ({cols_str}) VALUES %s "
        f"ON CONFLICT DO NOTHING"
    )

    with conn.cursor() as cur:
        execute_values(cur, sql, filas)
        n_insertadas = cur.rowcount

    conn.commit()
    return n_insertadas


# =============================================================================
# MODO TEST
# =============================================================================

def modo_test(conn) -> None:
    """Muestra estadísticas de las tablas existentes sin insertar datos."""
    print("\n  Estado actual de las tablas en PostgreSQL:")
    with conn.cursor() as cur:
        for tabla in [PG_TABLA_SCORES, PG_TABLA_CARGOS, PG_TABLA_METRICAS]:
            cur.execute(f"SELECT COUNT(*) FROM {tabla}")
            total = cur.fetchone()[0]
            cur.execute(
                f"SELECT periodo_scoring, COUNT(*) FROM {tabla} "
                f"GROUP BY periodo_scoring ORDER BY periodo_scoring DESC LIMIT 5"
            )
            periodos = cur.fetchall()
            print(f"\n  {tabla}: {total:,} filas totales")
            if periodos:
                print(f"    Ultimos periodos:")
                for p, n in periodos:
                    print(f"      {p}: {n:,} filas")


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    print("\n" + "=" * 60)
    print("  CARGA POSTGRESQL — RIESGO DE ROTACION")
    print("=" * 60)

    modo_solo_test = "--test" in sys.argv

    # Verificar archivos fuente
    for archivo in [ARCHIVO_SCORES, ARCHIVO_CARGOS, ARCHIVO_METRICAS]:
        if not archivo.exists():
            raise FileNotFoundError(
                f"No se encontro {archivo.name}.\n"
                "Ejecute primero el pipeline completo: py main.py"
            )

    # Leer periodo_scoring desde el CSV de scores
    df_tmp = pd.read_csv(ARCHIVO_SCORES, encoding="utf-8-sig", usecols=["periodo_scoring"])
    periodo_scoring = df_tmp["periodo_scoring"].iloc[0]
    anio = int(periodo_scoring[:4])
    mes  = int(periodo_scoring[5:7])

    print(f"\n  Periodo a cargar : {periodo_scoring}")
    print(f"  Servidor         : {POSTGRES_CONFIG['host']}:{POSTGRES_CONFIG['port']}")
    print(f"  Base de datos    : {POSTGRES_CONFIG['dbname']}")

    # Conectar
    print("\n  Conectando a PostgreSQL...")
    try:
        conn = conectar()
        print("  Conexion exitosa.")
    except Exception as e:
        print(f"  ERROR de conexion: {e}")
        sys.exit(1)

    try:
        # Crear tablas si no existen
        crear_tablas(conn)

        if modo_solo_test:
            modo_test(conn)
            return

        # ── Tabla 1: Scores por empleado ─────────────────────────────────────
        print(f"\n  Cargando {PG_TABLA_SCORES}...")

        # Borrar el período actual para permitir recarga limpia con nuevas columnas
        with conn.cursor() as cur:
            cur.execute(
                f"DELETE FROM {PG_TABLA_SCORES} WHERE periodo_scoring = %s",
                (periodo_scoring,),
            )
            n_borradas = cur.rowcount
        conn.commit()
        if n_borradas > 0:
            print(f"    Filas eliminadas del período {periodo_scoring}: {n_borradas:,}")

        filas_scores = preparar_scores(periodo_scoring)
        n = insertar(
            conn, PG_TABLA_SCORES,
            [
                "periodo_scoring", "anio", "mes",
                "numero_personal", "cod_sap", "rut", "nombre_superior",
                "sociedad",
                "gerencia", "unidad_organizativa", "subgerencia", "funcion",
                "division_personal", "area_personal",
                "clase_contrato", "grupo_personal",
                "antiguedad_anios", "edad_anios", "meses_en_empresa",
                "periodo", "prob_salida", "score_pct",
                "nivel_riesgo", "semaforo_riesgo", "ranking_riesgo",
                "nivel_criticidad_cargo", "clasificacion_cargo",
                "indice_criticidad_cargo", "rank_criticidad_cargo",
            ],
            filas_scores,
        )
        print(f"    Filas insertadas : {n:,}  (de {len(filas_scores):,} totales)")
        if n < len(filas_scores):
            print(f"    Filas omitidas   : {len(filas_scores) - n:,}  (ya existian)")

        # ── Tabla 2: Cargos críticos ──────────────────────────────────────────
        print(f"\n  Cargando {PG_TABLA_CARGOS}...")
        filas_cargos = preparar_cargos(periodo_scoring)
        n = insertar(
            conn, PG_TABLA_CARGOS,
            [
                "periodo_scoring", "anio", "mes",
                "funcion", "familia_cargo",
                "n_registros_historicos", "n_salidas_historicas",
                "tasa_salida_pct", "antiguedad_promedio", "antiguedad_mediana",
                "headcount_actual", "headcount_maximo_historico",
                "empleados_unicos_historicos",
                "n_potenciales_sucesores", "pct_equipo_junior", "tiene_sucesor_interno",
                "experiencia_requerida_anios", "demanda_mercado",
                "indice_reemplazabilidad", "indice_criticidad",
                "clasificacion", "nivel_criticidad", "rank_criticidad",
                "umbral_criticidad_p75", "umbral_criticidad_p50",
            ],
            filas_cargos,
        )
        print(f"    Filas insertadas : {n:,}  (de {len(filas_cargos):,} totales)")
        if n < len(filas_cargos):
            print(f"    Filas omitidas   : {len(filas_cargos) - n:,}  (ya existian)")

        # ── Tabla 3: Métricas del modelo ──────────────────────────────────────
        print(f"\n  Cargando {PG_TABLA_METRICAS}...")
        filas_metricas = preparar_metricas(periodo_scoring)
        n = insertar(
            conn, PG_TABLA_METRICAS,
            [
                "periodo_scoring", "anio", "mes", "fold",
                "periodo_train_inicio", "periodo_train_fin",
                "periodo_test_inicio", "periodo_test_fin",
                "n_train", "n_test", "n_salidas_test",
                "auc_roc", "avg_precision", "precision",
                "recall", "f1", "scale_pos_weight", "entidad",
            ],
            filas_metricas,
        )
        print(f"    Filas insertadas : {n:,}  (de {len(filas_metricas):,} totales)")
        if n < len(filas_metricas):
            print(f"    Filas omitidas   : {len(filas_metricas) - n:,}  (ya existian)")

        # ── Resumen final ─────────────────────────────────────────────────────
        print(f"\n{'=' * 60}")
        print("  RESUMEN CARGA POSTGRESQL")
        print(f"{'=' * 60}")
        with conn.cursor() as cur:
            for tabla in [PG_TABLA_SCORES, PG_TABLA_CARGOS, PG_TABLA_METRICAS]:
                cur.execute(f"SELECT COUNT(*) FROM {tabla}")
                total = cur.fetchone()[0]
                cur.execute(
                    f"SELECT COUNT(DISTINCT periodo_scoring) FROM {tabla}"
                )
                n_periodos = cur.fetchone()[0]
                print(f"  {tabla:<25}: {total:>6,} filas  |  {n_periodos} periodo(s) historicos")

        print(f"\n  Carga completada exitosamente.")
        print(f"\n  Conexion Power BI Desktop:")
        print(f"    Servidor : {POSTGRES_CONFIG['host']}:{POSTGRES_CONFIG['port']}")
        print(f"    Base     : {POSTGRES_CONFIG['dbname']}")
        print(f"    Tablas   : {PG_TABLA_SCORES}, {PG_TABLA_CARGOS}, {PG_TABLA_METRICAS}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
