"""
main.py
=======
Orquestador del pipeline completo de predicción de riesgo de rotación.

Ejecuta en orden:
  01_preparacion_datos.py   -> Limpieza, target, features
  02_modelo_predictivo.py   -> Entrenamiento con CV temporal
  03_scoring_mensual.py     -> Score de cada empleado activo
  04_cargos_criticos.py     -> Clasificación de cargos
  05_exportar_resultados.py -> Reporte Excel para Power BI

Uso:
  python main.py                   -> Ejecuta el pipeline completo
  python main.py --solo-scoring    -> Solo actualiza scores (sin reentrenar)
  python main.py --desde 3         -> Ejecuta desde el paso 3 en adelante
"""

import sys
import time
import traceback
import importlib.util
from pathlib import Path

# Asegurarse de que el directorio del script esté en el path
# Path(__file__) funciona sin cambios en cualquier equipo o ruta
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))


# =============================================================================
# PASOS DEL PIPELINE
# =============================================================================

PASOS = [
    {
        "numero": 1,
        "nombre": "Preparación de Datos",
        "modulo": "01_preparacion_datos",
        "descripcion": "Carga Excel, detecta salidas, construye features, guarda Parquet",
    },
    {
        "numero": 2,
        "nombre": "Entrenamiento del Modelo",
        "modulo": "02_modelo_predictivo",
        "descripcion": "Validación cruzada temporal y entrenamiento XGBoost final",
    },
    {
        "numero": 3,
        "nombre": "Scoring Mensual",
        "modulo": "03_scoring_mensual",
        "descripcion": "Score de riesgo para cada empleado activo en el mes más reciente",
    },
    {
        "numero": 4,
        "nombre": "Cargos Críticos",
        "modulo": "04_cargos_criticos",
        "descripcion": "Clasificación de funciones por criticidad de rotación",
    },
    {
        "numero": 5,
        "nombre": "Exportar Resultados",
        "modulo": "05_exportar_resultados",
        "descripcion": "Consolida todos los outputs en reporte_riesgo_mensual.xlsx",
    },
    {
        "numero": 6,
        "nombre": "Cargar PostgreSQL",
        "modulo": "06_cargar_postgres",
        "descripcion": "Carga scores, cargos criticos y metricas en people_analytics",
    },
]


# =============================================================================
# UTILIDADES
# =============================================================================

def banner():
    """Imprime el banner inicial del pipeline."""
    print("\n" + "=" * 70)
    print("  PIPELINE DE PREDICCIÓN DE RIESGO DE ROTACIÓN DE PERSONAL")
    print("  Empresa Electrica Chilena - Modelo XGBoost + Validacion Temporal")
    print("=" * 70)
    print(f"  Directorio de trabajo: {BASE_DIR}")


def ejecutar_paso(paso: dict) -> bool:
    """
    Importa y ejecuta el main() de un módulo de paso.
    Retorna True si fue exitoso, False si hubo error.
    """
    print(f"\n{'-' * 70}")
    print(f"  PASO {paso['numero']}: {paso['nombre'].upper()}")
    print(f"  {paso['descripcion']}")
    print(f"{'-' * 70}")

    t_inicio = time.time()
    try:
        # Importar el módulo dinámicamente
        # (el nombre tiene guiones, hay que manejarlo diferente)
        modulo_path = BASE_DIR / f"{paso['modulo']}.py"
        spec = importlib.util.spec_from_file_location(
            paso["modulo"].replace("-", "_"), modulo_path
        )
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        modulo.main()

        t_fin = time.time()
        print(f"\n  OK Paso {paso['numero']} completado en {t_fin - t_inicio:.1f} segundos.")
        return True

    except FileNotFoundError as e:
        print(f"\n  ERROR — Archivo no encontrado: {e}")
        return False
    except Exception:
        print(f"\n  ERROR en paso {paso['numero']}:")
        traceback.print_exc()
        return False


def parsear_argumentos() -> dict:
    """Parsea argumentos de línea de comando simples."""
    args = sys.argv[1:]
    config = {
        "solo_scoring":  False,
        "desde_paso":    1,
        "sin_postgres":  False,
        "solo_postgres": False,
    }

    if "--solo-scoring" in args:
        # Pasos 3, 4, 5, 6 (asume modelo ya entrenado)
        config["solo_scoring"] = True
        config["desde_paso"]   = 3

    if "--desde" in args:
        idx = args.index("--desde")
        if idx + 1 < len(args):
            try:
                config["desde_paso"] = int(args[idx + 1])
            except ValueError:
                print(f"  Advertencia: valor invalido para --desde. Se usara paso 1.")

    if "--sin-postgres" in args:
        # Ejecutar pipeline completo sin cargar a Postgres (pasos 1-5)
        config["sin_postgres"] = True

    if "--solo-postgres" in args:
        # Solo cargar a Postgres con los CSVs ya generados (paso 6)
        config["solo_postgres"] = True
        config["desde_paso"]    = 6

    if "--ayuda" in args or "-h" in args or "--help" in args:
        print(__doc__)
        sys.exit(0)

    return config


# =============================================================================
# FUNCIÓN PRINCIPAL
# =============================================================================

def main():
    banner()
    config = parsear_argumentos()

    if config["solo_postgres"]:
        print("\n  Modo: SOLO POSTGRES (paso 6)")
    elif config["solo_scoring"]:
        print("\n  Modo: SOLO SCORING (pasos 3-6)")
    elif config["sin_postgres"]:
        print("\n  Modo: PIPELINE SIN POSTGRES (pasos 1-5)")
    elif config["desde_paso"] > 1:
        print(f"\n  Modo: DESDE PASO {config['desde_paso']}")
    else:
        print("\n  Modo: PIPELINE COMPLETO (pasos 1-6)")

    # Filtrar pasos según configuración
    pasos_a_ejecutar = [
        p for p in PASOS
        if p["numero"] >= config["desde_paso"]
        and not (config["sin_postgres"] and p["numero"] == 6)
    ]

    # Contadores
    exitosos  = []
    fallidos  = []
    t_total   = time.time()

    # Ejecutar cada paso
    for paso in pasos_a_ejecutar:
        exito = ejecutar_paso(paso)
        if exito:
            exitosos.append(paso["numero"])
        else:
            fallidos.append(paso["numero"])
            print(f"\n  El pipeline se detuvo en el paso {paso['numero']}.")
            print("  Revise el error anterior y vuelva a ejecutar.")
            break  # Detener si un paso falla (dependencias en cadena)

    # Resumen final
    t_total = time.time() - t_total
    print(f"\n{'=' * 70}")
    print("  RESUMEN DE EJECUCIÓN")
    print(f"{'=' * 70}")
    print(f"  Tiempo total   : {t_total:.1f} segundos ({t_total/60:.1f} minutos)")
    print(f"  Pasos exitosos : {exitosos}")
    if fallidos:
        print(f"  Pasos fallidos : {fallidos}")
        print(f"\n  Pipeline INCOMPLETO. Revise los errores anteriores.")
        sys.exit(1)
    else:
        from config import ARCHIVO_REPORTE, POSTGRES_CONFIG, PG_TABLA_SCORES
        print(f"\n  Pipeline COMPLETADO exitosamente.")
        if not config["sin_postgres"] and 6 in exitosos:
            print(f"\n  Datos cargados en PostgreSQL:")
            print(f"    {POSTGRES_CONFIG['host']}:{POSTGRES_CONFIG['port']}"
                  f" / {POSTGRES_CONFIG['dbname']}")
        if not config["solo_postgres"]:
            print(f"\n  Reporte Excel:")
            print(f"    {ARCHIVO_REPORTE}")
            if ARCHIVO_REPORTE.exists():
                tamanio = ARCHIVO_REPORTE.stat().st_size / (1024 * 1024)
                print(f"    Tamanio: {tamanio:.2f} MB")


if __name__ == "__main__":
    main()
