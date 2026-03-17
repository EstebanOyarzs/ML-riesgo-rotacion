# Modelo de Predicción de Riesgo de Rotación de Personal

Pipeline de datos e inteligencia artificial que transforma registros administrativos de RRHH en alertas de retención accionables, actualizadas mensualmente.

---

## ¿Qué hace el proyecto?

**Ingesta de datos:** Cuatro fuentes en formato Excel alimentan el sistema mensualmente: historial de dotación, registro de ceses, evaluaciones de desempeño y descripciones de cargo. Se complementan con un índice externo de demanda laboral por familia de cargo.

**Procesamiento ETL:** Un proceso automatizado limpia, cruza y enriquece los datos: detecta salidas voluntarias comparando la dotación mes a mes, excluye jubilaciones y despidos, calcula variables derivadas de salario, antigüedad, estacionalidad y comportamiento histórico, y codifica las variables categóricas para que el modelo pueda procesarlas.

**Modelo de IA:** Un modelo XGBoost aprende los patrones que preceden a una renuncia voluntaria a partir del historial disponible. Se entrena de forma separada por entidad organizacional para capturar diferencias estructurales en la tasa de rotación. La validación es walk-forward temporal — el modelo siempre se evalúa prediciendo períodos que no vio durante el entrenamiento.

**Scoring mensual:** Cada mes el modelo asigna a cada empleado activo una probabilidad de renuncia y un nivel de riesgo (Alto / Medio / Bajo).

**Índice de criticidad de cargos:** Evalúa qué tan crítico sería que cada cargo quedara vacante, combinando reemplazabilidad interna, tasa histórica de salida, volatilidad del equipo y demanda externa del perfil.

**Carga y visualización:** Los resultados se cargan automáticamente en una base de datos PostgreSQL local y privada, que alimenta un dashboard Power BI.

---

## Clasificación de riesgo

| Nivel | Probabilidad | Acción sugerida |
|-------|-------------|-----------------|
| 🔴 Alto  | ≥ 40% | Conversación individual, revisar compensación y desarrollo |
| 🟡 Medio | 10–39% | Monitorear, incluir en plan de retención preventivo |
| 🟢 Bajo  | < 10%  | Sin alerta activa |

---

## Variables del modelo (32 en total)

| Categoría | Variables clave | Peso aproximado |
|-----------|----------------|-----------------|
| Tiempo / Estacionalidad | Antigüedad, meses en empresa, edad, mes del año | 22% |
| Evaluación de desempeño | Alto desempeño sin aumento, nota histórica, tendencia | 21% |
| Perfil laboral | Tipo contrato, sindicato, función, sociedad, área | 21% |
| Salario | Posición en banda, meses sin aumento, variación 12m | 21% |
| Mercado externo | Demanda laboral externa, presión salarial vs mercado | 15% |

---

## Rendimiento del modelo

| Métrica | Resultado |
|---------|-----------|
| AUC-ROC | 0.63 – 0.69 según entidad |
| Referencia | 0.50 = azar / 1.0 = perfecto |
| Nivel | Moderado-bueno, rango típico en proyectos de RRHH |

El **10% de empleados con mayor score concentra el 75% de todas las renuncias voluntarias reales** en el historial disponible.

Un empleado marcado como Riesgo Alto tiene aproximadamente **6 veces más probabilidad de renunciar** que el promedio histórico.

---

## Estructura del proyecto

```
ML_DOT/
│
├── config.py                    # Configuración centralizada: rutas, columnas, parámetros
├── main.py                      # Orquestador: ejecuta todos los pasos en secuencia
├── requirements.txt             # Dependencias Python
│
├── 01_preparacion_datos.py      # ETL: carga, limpieza, detección de salidas, features
├── 02_modelo_predictivo.py      # Entrenamiento XGBoost + validación walk-forward
├── 03_scoring_mensual.py        # Aplica el modelo al período más reciente
├── 04_cargos_criticos.py        # Índice de criticidad por cargo
├── 05_exportar_resultados.py    # Genera reporte Excel multipestañas
├── 06_cargar_postgres.py        # Carga resultados en PostgreSQL
│
├── utils_cargos.py              # Utilidades para descripción de cargos
├── utils_evaluaciones.py        # Utilidades para evaluaciones de desempeño
│
├── data/
│   ├── raw/                     # Archivos Excel de entrada (no incluidos)
│   ├── procesados/              # Parquet procesado (no incluido)
│   └── referencia/              # mercado_laboral.csv (índice de demanda externa)
│
├── models/                      # Modelos entrenados .joblib (no incluidos)
└── outputs/                     # Resultados CSV/Excel/PNG (no incluidos)
```

---

## Instalación y uso

### 1. Requisitos

- Python 3.10+
- PostgreSQL 16 (opcional, solo para carga en BD)
- Power BI Desktop (opcional, para visualización)

### 2. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 3. Configurar credenciales PostgreSQL

Crear un archivo `.env` en la raíz del proyecto:

```
PG_HOST=localhost
PG_PORT=5432
PG_DBNAME=people_analytics
PG_USER=postgres
PG_PASSWORD=tu_password
```

### 4. Agregar datos de entrada

Colocar los siguientes archivos en `data/raw/`:

| Archivo | Descripción |
|---------|-------------|
| `historial_dotacion.xlsx` | Dotación mensual histórica |
| `Ceses.xlsx` | Registro de desvinculaciones |
| `evaluacion_desempeño.xlsx` | Evaluaciones anuales de desempeño |
| `Descripcion_cargos.xlsx` | Descripción y familia de cada cargo |

Y en `data/referencia/`:

| Archivo | Descripción |
|---------|-------------|
| `mercado_laboral.csv` | Índice de demanda laboral externa por familia de cargo |

### 5. Ejecutar el pipeline completo

```bash
py main.py
```

El pipeline ejecuta los 6 pasos en secuencia y tarda aproximadamente 1 minuto.

---

## Tecnologías utilizadas

| Capa | Tecnología |
|------|-----------|
| Lenguaje | Python 3.12 |
| Modelo ML | XGBoost 2.x |
| Procesamiento | Pandas, NumPy |
| Serialización | Joblib |
| Base de datos | PostgreSQL 16 |
| Visualización | Power BI Desktop |
| Reporte | openpyxl |

---

## Oportunidades de mejora

Para aumentar la precisión del modelo (AUC actual: 0.63–0.69):

| Prioridad | Fuente de datos | Impacto estimado |
|-----------|----------------|-----------------|
| 🥇 Alta | Encuesta de clima / engagement | +0.08 a +0.15 en AUC |
| 🥈 Alta | Historial de ausencias y licencias (SAP) | +0.04 a +0.08 en AUC |
| 🥉 Media | Historial de cambios de cargo y promociones (SAP) | +0.03 a +0.06 en AUC |
| 4 | Historial de capacitaciones | +0.02 a +0.04 en AUC |

---

## Notas

- Los datos de empleados no están incluidos en este repositorio.
- El modelo detecta señales de riesgo, no certezas. Un score alto indica que el perfil del empleado es estadísticamente similar al de personas que han renunciado — no garantiza que vaya a renunciar.
- El modelo predice renuncias voluntarias (Art. 159 N°1 y N°2 legislación laboral chilena). No predice despidos, jubilaciones ni vencimientos de contrato.
