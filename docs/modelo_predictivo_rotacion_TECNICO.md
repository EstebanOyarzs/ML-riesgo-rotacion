# Modelo Predictivo de Riesgo de Rotación — Documentación Técnica
## Manual de Mantenimiento y Actualización

**Empresa Eléctrica Chilena**
**Área:** People Analytics
**Versión:** 1.0 | Marzo 2026
**Audiencia:** Analista o desarrollador responsable del mantenimiento del modelo

---

## 1. Visión general del sistema

El sistema consiste en un pipeline de 6 pasos escritos en Python que:
1. Lee archivos Excel con el historial de dotación, ceses, evaluaciones y descripción de cargos
2. Construye las features del modelo y entrena un clasificador XGBoost
3. Genera scores de riesgo para todos los empleados activos
4. Clasifica los cargos por criticidad e índice de reemplazabilidad
5. Exporta un reporte Excel para Power BI
6. Carga los resultados en PostgreSQL para alimentar dashboards en Power BI Desktop

El pipeline completo tarda aproximadamente 15–20 minutos en ejecutarse y debe correrse **una vez por mes**, idealmente los primeros días del mes con el historial cerrado.

---

## 2. Estructura del proyecto

```
ML_DOT/
│
├── main.py                      # Orquestador — ejecuta los 6 pasos en orden
├── config.py                    # Configuración centralizada: rutas, columnas, parámetros
├── utils_cargos.py              # Funciones de clasificación de familia de cargo
├── utils_evaluaciones.py        # Funciones de integración de evaluaciones de desempeño
│
├── 01_preparacion_datos.py      # Limpieza, detección de salidas, construcción de features
├── 02_modelo_predictivo.py      # Entrenamiento XGBoost + validación cruzada temporal
├── 03_scoring_mensual.py        # Score de riesgo para empleados activos del mes
├── 04_cargos_criticos.py        # Índice de criticidad y reemplazabilidad por cargo
├── 05_exportar_resultados.py    # Consolidación en reporte Excel (.xlsx)
├── 06_cargar_postgres.py        # Carga histórica en PostgreSQL
│
├── data/
│   ├── raw/                     # Archivos Excel de entrada (actualizar mensualmente)
│   │   ├── historial_dotacion.xlsx
│   │   ├── Ceses.xlsx
│   │   ├── Descripcion_cargos.xlsx
│   │   └── evaluacion_desempeño.xlsx
│   ├── referencia/              # Archivos estáticos de referencia
│   │   └── mercado_laboral.csv
│   └── procesados/              # Parquet generado por el paso 01 (no editar manualmente)
│       └── datos_procesados.parquet
│
├── models/                      # Artefactos del modelo entrenado (no editar manualmente)
│   ├── modelo_xgboost.joblib
│   └── label_encoders.joblib
│
├── outputs/                     # Resultados generados (se sobreescriben cada ejecución)
│   ├── scores_mensuales.csv
│   ├── cargos_criticos.csv
│   ├── metricas_modelo.csv
│   ├── importancia_variables.csv
│   ├── reporte_riesgo_mensual.xlsx
│   ├── importancia_variables.png
│   ├── metricas_cv.png
│   └── mapa_cargos_criticos.png
│
└── docs/                        # Documentación
    ├── modelo_predictivo_rotacion_EJECUTIVO.md
    └── modelo_predictivo_rotacion_TECNICO.md   ← este archivo
```

---

## 3. Requisitos del entorno

### Python
- Python 3.10 o superior (se ejecuta con `py` en Windows)
- Verificar versión: `py --version`

### Dependencias
Instalar con:
```bash
py -m pip install -r requirements.txt
```

Dependencias principales:
```
pandas
numpy
scikit-learn
xgboost
joblib
openpyxl
matplotlib
seaborn
psycopg2-binary
pyarrow
```

### PostgreSQL
- Versión 13 o superior
- Base de datos `people_analytics` creada previamente
- Usuario con permisos `CREATE TABLE`, `INSERT`, `SELECT`, `ALTER TABLE`
- Credenciales configuradas en `config.py` (sección `POSTGRES_CONFIG`)

> **Seguridad:** Para producción, mover las credenciales a variables de entorno o archivo `.env`. No commitear `config.py` con contraseñas a un repositorio de código.

---

## 4. Configuración (`config.py`)

Todas las rutas, nombres de columnas, parámetros del modelo y credenciales se centralizan en `config.py`. Editar solo este archivo cuando cambie algo externo (nombres de columnas en Excel, umbrales, pesos).

### Parámetros más importantes

```python
# Umbrales de clasificación de riesgo individual
UMBRAL_RIESGO_ALTO  = 0.50   # >= 50% → Riesgo Alto
UMBRAL_RIESGO_MEDIO = 0.20   # 20-49% → Riesgo Medio

# Pesos del índice de criticidad de cargos (deben sumar 1.0)
PESO_TASA_SALIDA        = 0.30
PESO_VOLATILIDAD_EQUIPO = 0.15
PESO_REEMPLAZABILIDAD   = 0.45
PESO_DEMANDA_MERCADO    = 0.10

# Antigüedad mínima para ser considerado sucesor interno viable
UMBRAL_ANTIGUEDAD_SUCESOR = 2.0   # años

# Percentiles para clasificación de criticidad
PERCENTIL_CRITICO          = 75   # >= p75 → "Critico"
PERCENTIL_MEDIA_CRITICIDAD = 50   # p50-p75 → "Media criticidad"

# Hiperparámetros XGBoost
PARAMS_XGBOOST = {
    "n_estimators": 500,
    "max_depth": 6,
    "learning_rate": 0.05,
    ...
}

# Validación cruzada temporal
MESES_TEST_POR_FOLD     = 6    # tamaño de la ventana de validación
MIN_MESES_ENTRENAMIENTO = 24   # mínimo de meses para el primer fold
```

---

## 5. Archivos de entrada y formato esperado

### 5.1 `historial_dotacion.xlsx` — actualizar mensualmente

Contiene un registro por empleado por mes. Es el archivo central del pipeline.

| Columna clave | Tipo | Descripción |
|---|---|---|
| `Número de personal` | texto | Nombre completo (identificador de historial) |
| `Cód SAP` | numérico | ID numérico del empleado (clave para joins) |
| `Año` | entero | Año del registro (2017–presente) |
| `Mes` | texto | Nombre del mes (Enero, Febrero...) |
| `mes` | entero | Número de mes (1–12) |
| `Función` | texto | Cargo del empleado |
| `Gerencia` / `Subgerencia` | texto | Unidades organizacionales |
| `CC1` | numérico | Remuneración actual en pesos |
| `Promedio` | numérico | Promedio de banda salarial del cargo |
| `Respecto a Banda` | texto | Posición en banda (bajo Q1 / entre Q1-prom / etc.) |
| `Fecha Ingreso` | fecha | Fecha de contratación |
| `Fecha nac.` | fecha | Fecha de nacimiento |

> **Nota:** Las columnas con `Rol Privado` o `En proceso` en los campos salariales son excluidas automáticamente del modelo (ver `VALORES_EXCLUIR_SALARIAL` en `config.py`).

### 5.2 `Ceses.xlsx` — actualizar mensualmente

Registra los ceses ocurridos. Se usa para construir el target del modelo.

| Columna clave | Descripción |
|---|---|
| `Nº pers.` | ID SAP del empleado |
| `Causal` | Voluntaria / Involuntaria |
| `Motivo de la medida` | Artículo legal del cese |
| `Año` | Año del cese |

**Lógica de clasificación del target:**
- `salio_voluntario = 1`: cese con causal Voluntaria y motivo no excluido
- Motivos excluidos (no predecibles): jubilación, pensión, muerte (Art. 159 N°3), vencimiento contrato (Art. 159 N°4), término de práctica
- Ver lista completa: `MOTIVOS_EXCLUIR` en `config.py`

### 5.3 `evaluacion_desempeño.xlsx` — actualizar anualmente (una vez al año)

Contiene las notas de evaluación de desempeño por empleado y año.

| Columna | Descripción |
|---|---|
| `Nº pers.` | ID SAP del empleado |
| `Nombre completo` | Nombre del empleado |
| `Nota ED` | Nota decimal (escala 1.0–5.0) |
| `Año desempeño` | Año de la evaluación (2022–presente) |

**Regla anti-leakage temporal:** la evaluación del año N queda disponible para el modelo recién desde enero del año N+1. Esto evita que el modelo use información futura para predecir. Es decir: la evaluación 2024 recién influye en predicciones desde enero 2025 en adelante.

### 5.4 `Descripcion_cargos.xlsx` — actualizar cuando se crean o modifican cargos

Contiene la descripción de cada cargo con su experiencia requerida y familia profesional.

| Columna | Descripción |
|---|---|
| `Función` | Nombre del cargo (debe coincidir exactamente con historial) |
| `Años de experiencia` | Años de experiencia requeridos para el cargo |
| `Familia` | Familia profesional del cargo |

### 5.5 `mercado_laboral.csv` — actualizar anualmente

Archivo CSV estático con el índice de demanda laboral externa por familia de cargo (0.0–1.0). Se actualiza una vez al año con datos de estudios de mercado (ManpowerGroup, Randstad, etc.).

```csv
familia_cargo,indice_demanda,fuente,año_referencia
TI/Sistemas,0.95,ManpowerGroup 2026,2026
Técnico Eléctrico,0.80,ManpowerGroup 2026,2026
...
```

Para actualizar: editar directamente el archivo CSV con los nuevos valores. La columna `familia_cargo` debe coincidir exactamente con los valores asignados por `utils_cargos.py`.

---

## 6. Ejecución del pipeline

### 6.1 Pipeline completo (uso normal mensual)

```bash
py main.py
```

Ejecuta los 6 pasos en orden. Si un paso falla, el pipeline se detiene.

### 6.2 Modos de ejecución

```bash
# Solo actualizar scores sin reentrenar el modelo (pasos 3-6)
# Usar cuando el modelo ya fue entrenado y solo cambiaron los datos del mes
py main.py --solo-scoring

# Pipeline completo pero sin cargar a PostgreSQL (pasos 1-5)
# Útil para pruebas o cuando PostgreSQL no está disponible
py main.py --sin-postgres

# Solo cargar a PostgreSQL con los CSVs ya generados (paso 6)
# Útil si la carga anterior falló pero los CSVs son correctos
py main.py --solo-postgres

# Ejecutar desde un paso específico
py main.py --desde 3
```

### 6.3 ¿Cuándo reentrenar vs. solo actualizar scores?

| Situación | Comando |
|---|---|
| Actualización mensual normal (datos del mes nuevo) | `py main.py --solo-scoring` |
| Primer mes del año o cada 3-6 meses | `py main.py` (completo) |
| Se agregaron nuevas variables o cambió el Excel | `py main.py` (completo) |
| Cambiaron muchos empleados o hubo reestructuración | `py main.py` (completo) |

El reentrenamiento completo (pasos 1+2) es el más lento (~15 min). El modo `--solo-scoring` tarda ~3–5 minutos.

---

## 7. Descripción técnica de cada paso

### Paso 1 — `01_preparacion_datos.py`

**Entrada:** archivos Excel en `data/raw/`
**Salida:** `data/procesados/datos_procesados.parquet`

Proceso:
1. Carga `historial_dotacion.xlsx`, convierte `Año` + `mes` a columna `periodo` (YYYYMM)
2. Calcula `antiguedad_anios` y `edad_anios` desde fechas
3. Cruza con `Ceses.xlsx` para construir `salio` (cualquier salida) y `salio_voluntario` (solo renuncias)
4. Marca `excluir_training = 1` para jubilaciones, despidos y otros motivos no predecibles
5. Codifica columnas categóricas con `LabelEncoder` → `columna_enc`
6. Construye features salariales: `posicion_banda_enc`, `ratio_salario_mercado`, `variacion_salario_12m`, `meses_sin_aumento`
7. Cruza con `Descripcion_cargos.xlsx` para agregar `experiencia_requerida_anios`, `familia_cargo_enc`, `demanda_mercado`
8. Cruza con `evaluacion_desempeño.xlsx` para agregar features de desempeño (con regla temporal anti-leakage)
9. Guarda como Parquet (lectura ~10x más rápida que CSV para los pasos siguientes)

**Diagnóstico frecuente:** si aparece el warning *"features no disponibles: ['nota_ultimo_eval', ...]"* significa que las evaluaciones no se pudieron cruzar. Verificar que `Nº pers.` en el Excel de evaluaciones coincida con `Cód SAP` en el historial.

---

### Paso 2 — `02_modelo_predictivo.py`

**Entrada:** `datos_procesados.parquet`
**Salida:** `modelo_xgboost.joblib`, `label_encoders.joblib`, `metricas_modelo.csv`, gráficos

Proceso:
1. Separa datos de entrenamiento (todos los períodos excepto el último)
2. Excluye registros con `excluir_training = 1`
3. Usa `salio_voluntario` como target (si está disponible; si no, usa `salio`)
4. Ejecuta validación cruzada walk-forward (expanding window, folds de 6 meses)
5. Calcula `scale_pos_weight = n_negativos / n_positivos` para compensar el desbalanceo de clases
6. Entrena modelo final sobre todos los datos históricos
7. Guarda modelo, lista de features y último período de entrenamiento en `.joblib`

**Métricas de referencia esperadas:**
- AUC-ROC promedio: entre 0.60 y 0.80 (valores < 0.55 indican problemas en los datos)
- Average Precision: típicamente < 0.15 (la clase positiva es muy minoritaria, ~1–2% de registros)

---

### Paso 3 — `03_scoring_mensual.py`

**Entrada:** `datos_procesados.parquet`, `modelo_xgboost.joblib`
**Salida:** `scores_mensuales.csv`

Proceso:
1. Carga el modelo entrenado desde `.joblib`
2. Filtra el último período disponible en el parquet (empleados activos del mes más reciente)
3. Aplica `predict_proba()` del modelo para obtener probabilidades de salida
4. Asigna `nivel_riesgo` según umbrales configurados en `config.py`
5. Agrega `semaforo_riesgo` (texto descriptivo) y `ranking_riesgo`
6. Agrega `periodo_scoring` (formato YYYY-MM) para identificación en PostgreSQL

**Columna `periodo_scoring`:** es el identificador de período en todas las tablas de PostgreSQL. Siempre tiene formato `"YYYY-MM"` (ej: `"2026-02"`).

---

### Paso 4 — `04_cargos_criticos.py`

**Entrada:** `datos_procesados.parquet`, `Descripcion_cargos.xlsx`, `mercado_laboral.csv`
**Salida:** `cargos_criticos.csv`, `mapa_cargos_criticos.png`

Proceso:
1. Calcula tasa histórica de salida voluntaria por función (sobre datos históricos, excluye último período)
2. Calcula antigüedad promedio y mediana del equipo por función (histórico)
3. Calcula headcount actual (último período) y headcount máximo histórico
4. **Nuevo (v1.0):** calcula reemplazabilidad interna del equipo activo:
   - `n_potenciales_sucesores`: personas en el cargo con ≥ `UMBRAL_ANTIGUEDAD_SUCESOR` años
   - `pct_equipo_junior`: % del equipo sin experiencia suficiente para cubrir
   - `tiene_sucesor_interno`: 1 si hay ≥2 personas y al menos 1 es sucesor viable
5. Cruza con `Descripcion_cargos.xlsx` para `experiencia_requerida_anios` y `familia_cargo`
6. Cruza con `mercado_laboral.csv` para `demanda_mercado` por familia
7. Calcula `indice_reemplazabilidad` (sub-índice 0-1)
8. Calcula `indice_criticidad` (índice final compuesto)
9. Clasifica en `clasificacion` (Critico/No Critico) y `nivel_criticidad` (Alta/Media/Baja)

---

### Paso 5 — `05_exportar_resultados.py`

**Entrada:** todos los CSVs de `outputs/`
**Salida:** `reporte_riesgo_mensual.xlsx` (múltiples pestañas)

Genera el reporte Excel con pestañas para Power BI:
- `Scores` — todos los empleados activos con su score de riesgo
- `Riesgo Alto` — filtro preconfigurado de los casos urgentes
- `Cargos Criticos` — análisis de criticidad y reemplazabilidad
- `Importancia Variables` — qué variables más influyeron en el modelo
- `Métricas CV` — rendimiento del modelo en validación cruzada

---

### Paso 6 — `06_cargar_postgres.py`

**Entrada:** CSVs en `outputs/`
**Salida:** inserta/actualiza datos en PostgreSQL

Tablas gestionadas:
- `ml_riesgo_scores` — UNIQUE en `(periodo_scoring, numero_personal)`
- `ml_cargos_criticos` — UNIQUE en `(periodo_scoring, funcion)`
- `ml_metricas_modelo` — UNIQUE en `(periodo_scoring, fold)`

Comportamiento: usa `ON CONFLICT DO NOTHING`, lo que garantiza que re-ejecutar el pipeline en el mismo mes no genera duplicados. Las tablas acumulan histórico — nunca se borran filas antiguas.

**Modo test:**
```bash
py 06_cargar_postgres.py --test
```
Solo verifica la conexión y muestra el estado actual de las tablas sin insertar datos.

---

## 8. PostgreSQL — estructura de tablas

### `ml_riesgo_scores`
Scores de riesgo por empleado. Una fila por empleado por mes.

| Columna | Tipo | Descripción |
|---|---|---|
| `periodo_scoring` | VARCHAR(7) | Período en formato YYYY-MM |
| `numero_personal` | VARCHAR(150) | Nombre completo del empleado |
| `rut` | VARCHAR(20) | RUT (referencia, no se usa en el modelo) |
| `gerencia` / `subgerencia` | VARCHAR(200) | Unidades organizacionales |
| `funcion` | VARCHAR(200) | Cargo del empleado |
| `antiguedad_anios` | NUMERIC(6,2) | Antigüedad en años decimales |
| `prob_salida` | NUMERIC(6,4) | Probabilidad de renuncia (0–1) |
| `score_pct` | NUMERIC(6,2) | Probabilidad en escala 0–100 |
| `nivel_riesgo` | VARCHAR(10) | Alto / Medio / Bajo |
| `semaforo_riesgo` | VARCHAR(30) | "Riesgo Alto" / "Riesgo Medio" / "Riesgo Bajo" |
| `ranking_riesgo` | SMALLINT | Ranking en el período |

### `ml_cargos_criticos`
Criticidad por cargo. Una fila por función por mes.

| Columna | Tipo | Descripción |
|---|---|---|
| `funcion` | VARCHAR(200) | Nombre del cargo |
| `familia_cargo` | VARCHAR(100) | Familia profesional |
| `headcount_actual` | SMALLINT | Personas activas hoy en ese cargo |
| `n_potenciales_sucesores` | SMALLINT | Personas con ≥ 2 años de antigüedad |
| `pct_equipo_junior` | NUMERIC(5,3) | % del equipo sin experiencia suficiente |
| `tiene_sucesor_interno` | SMALLINT | 1=sí hay sucesor, 0=no hay |
| `experiencia_requerida_anios` | NUMERIC(4,1) | Años de experiencia que exige el cargo |
| `demanda_mercado` | NUMERIC(4,3) | Índice de demanda externa (0–1) |
| `indice_reemplazabilidad` | NUMERIC(6,4) | Dificultad de reemplazo (0=fácil, 1=muy difícil) |
| `indice_criticidad` | NUMERIC(6,4) | Índice compuesto final (0–1) |
| `clasificacion` | VARCHAR(20) | Critico / No Critico |
| `nivel_criticidad` | VARCHAR(30) | Alta / Media / Baja criticidad |

### `ml_metricas_modelo`
Métricas de validación cruzada del modelo. Una fila por fold por mes de ejecución.

| Columna | Tipo | Descripción |
|---|---|---|
| `fold` | VARCHAR(20) | Número del fold |
| `periodo_train_inicio` / `_fin` | INTEGER | Ventana de entrenamiento (YYYYMM) |
| `periodo_test_inicio` / `_fin` | INTEGER | Ventana de validación (YYYYMM) |
| `auc_roc` | NUMERIC(6,4) | AUC-ROC del fold |
| `avg_precision` | NUMERIC(6,4) | Average Precision del fold |
| `recall` / `f1` | NUMERIC(6,4) | Métricas adicionales |

---

## 9. Conexión Power BI Desktop

En Power BI Desktop:
1. **Inicio → Obtener datos → Base de datos → Base de datos PostgreSQL**
2. Servidor: `localhost` (o IP del servidor si es remoto)
3. Puerto: `5432`
4. Base de datos: `people_analytics`
5. Modo de conectividad: **Importar** (recomendado) o DirectQuery
6. Ingresar usuario y contraseña configurados en `POSTGRES_CONFIG`

**Filtros recomendados en Power BI:**
- `ml_riesgo_scores` → filtrar por `periodo_scoring` para ver el mes más reciente
- `ml_cargos_criticos` → filtrar por `tiene_sucesor_interno = 0` para cargos sin cobertura
- Cruzar ambas tablas por `funcion` para análisis combinado riesgo-persona vs. criticidad-cargo

---

## 10. Procedimiento de actualización mensual

### Checklist mes a mes

```
[ ] 1. Exportar historial_dotacion.xlsx actualizado desde SAP/sistema de nómina
        → reemplazar el archivo en data/raw/historial_dotacion.xlsx

[ ] 2. Exportar Ceses.xlsx actualizado (todos los ceses históricos)
        → reemplazar el archivo en data/raw/Ceses.xlsx

[ ] 3. (Solo si hay evaluaciones nuevas) Actualizar evaluacion_desempeño.xlsx
        → agregar filas del nuevo año de evaluación

[ ] 4. (Solo si hay cargos nuevos) Actualizar Descripcion_cargos.xlsx
        → agregar los nuevos cargos con familia y años de experiencia

[ ] 5. Ejecutar el pipeline:
        py main.py --solo-scoring     (meses de actualización normal)
        py main.py                    (si hay cambios estructurales o reentrenamiento)

[ ] 6. Verificar que no hubo errores en la consola

[ ] 7. Revisar outputs/reporte_riesgo_mensual.xlsx como sanity check

[ ] 8. Verificar carga en PostgreSQL:
        py 06_cargar_postgres.py --test

[ ] 9. Refrescar los datos en Power BI Desktop
```

---

## 11. Actualización anual del índice de mercado laboral

El archivo `data/referencia/mercado_laboral.csv` contiene el índice de demanda laboral externa por familia de cargo. Se debe actualizar una vez al año con datos de estudios de mercado actualizados.

Fuentes recomendadas:
- ManpowerGroup — Informe anual de escasez de talento en Chile
- Randstad — Informe de tendencias de empleo
- Trabajando.cl / LinkedIn Jobs — análisis de vacantes activas por perfil

Formato del CSV:
```csv
familia_cargo,indice_demanda,fuente,año_referencia
TI/Sistemas,0.95,ManpowerGroup 2026,2026
Medio Ambiente,0.85,ManpowerGroup 2026,2026
Técnico Eléctrico,0.80,ManpowerGroup 2026,2026
...
```

Los valores `familia_cargo` deben coincidir exactamente con los definidos en `utils_cargos.py` (variable `KEYWORDS_FAMILIA`).

---

## 12. Diagnóstico de errores frecuentes

### Error: `FileNotFoundError: historial_dotacion.xlsx`
El archivo no está en `data/raw/`. Verificar que el nombre sea exactamente el configurado en `config.py` (`ARCHIVO_DATOS`). Si el nombre del archivo cambia, actualizar la constante en `config.py`.

### Error: `KeyError: 'Año'` o columnas no encontradas
El nombre de una columna en el Excel cambió. Revisar `config.py` sección `COLUMNAS CLAVE DEL EXCEL` y actualizar el nombre afectado. Nunca cambiar los nombres directamente en el script — siempre hacerlo en `config.py`.

### Advertencia: `features no disponibles: ['nota_ultimo_eval', ...]`
Las features de evaluación no se pudieron construir, probablemente porque los IDs SAP no coinciden entre `historial_dotacion.xlsx` y `evaluacion_desempeño.xlsx`. Verificar que la columna `Cód SAP` del historial tenga los mismos valores que `Nº pers.` en el Excel de evaluaciones (ambos deben ser numéricos, sin puntos ni guiones).

### Error de PostgreSQL: `connection refused`
El servidor PostgreSQL no está corriendo. Verificar que el servicio esté activo. En Windows: Servicios → `postgresql-x64-XX` → Iniciar.

### Error de PostgreSQL: `password authentication failed`
Las credenciales en `config.py` no coinciden con las del servidor. Revisar `POSTGRES_CONFIG`.

### El modelo tiene AUC-ROC muy bajo (< 0.55)
Puede indicar:
- Datos de Ceses desactualizados o incompletos (el target está mal construido)
- Cambio estructural grande en la dotación (reestructuración, pandemia) que hace que el histórico no sea representativo del presente
- Muy pocas salidas voluntarias en el período de validación (problema estadístico)

### `ON CONFLICT` no inserta datos (0 filas insertadas)
El período ya fue cargado anteriormente. Si se necesita recargar el mismo período (por corrección de datos), eliminar las filas del período en PostgreSQL antes de volver a ejecutar:
```sql
DELETE FROM ml_riesgo_scores   WHERE periodo_scoring = '2026-02';
DELETE FROM ml_cargos_criticos WHERE periodo_scoring = '2026-02';
DELETE FROM ml_metricas_modelo WHERE periodo_scoring = '2026-02';
```
Luego: `py 06_cargar_postgres.py`

---

## 13. Extensiones y mejoras futuras

Ideas de mejora identificadas que no están implementadas en v1.0:

| Mejora | Descripción | Complejidad |
|---|---|---|
| Alertas automáticas | Envío de email cuando un empleado cruza el umbral de riesgo alto | Media |
| Explicabilidad por empleado | Qué variables específicas generan el riesgo de cada persona (SHAP values) | Media |
| Modelo por subgrupo | Entrenar modelos separados por tipo de contrato o gerencia | Alta |
| Incorporar datos de ausentismo | Días de licencia médica como señal de desenganche | Baja-Media |
| Encuesta de clima | Integrar NPS o eNPS como feature adicional | Media |
| API REST | Exponer el scoring como servicio para integración con otros sistemas | Alta |
| Automatización del pipeline | Programar ejecución mensual automática con Task Scheduler (Windows) o cron (Linux) | Baja |

---

## 14. Control de versiones del modelo

Cada vez que se reentrenan los modelos (pasos 1+2), los archivos `modelo_xgboost.joblib` y `label_encoders.joblib` se sobreescriben. Se recomienda mantener copias históricas con fecha:

```bash
# Antes de reentrenar, hacer copia con fecha
copy models\modelo_xgboost.joblib  models\modelo_xgboost_20260201.joblib
copy models\label_encoders.joblib  models\label_encoders_20260201.joblib
```

También se recomienda versionar los CSVs de outputs si se necesita auditar resultados históricos.

---

*Documento técnico v1.0 — Marzo 2026. Actualizar cuando cambien parámetros del modelo, estructura de archivos o procedimientos de mantenimiento.*
