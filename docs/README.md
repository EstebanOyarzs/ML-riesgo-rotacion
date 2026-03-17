# Modelo Predictivo de Riesgo de Rotación — ML_DOT
## Guía de instalación y puesta en marcha

---

## ¿Qué necesito para que funcione en un PC nuevo?

### Software obligatorio

| Software | Versión mínima | Para qué se usa | Descarga |
|---|---|---|---|
| **Python** | 3.10 o superior | Ejecutar el modelo | https://www.python.org/downloads/ |
| **Visual Studio Code** | Cualquiera reciente | Editar scripts y ejecutar | https://code.visualstudio.com/ |

### Software opcional (solo si se usa PostgreSQL)

| Software | Versión mínima | Para qué se usa | Descarga |
|---|---|---|---|
| **PostgreSQL** | 13 o superior | Base de datos para Power BI | https://www.postgresql.org/download/windows/ |
| **Power BI Desktop** | Cualquiera reciente | Visualización de resultados | Microsoft Store o sitio de Microsoft |

> Si no se tiene PostgreSQL, el pipeline igual funciona completo y genera el reporte Excel.
> Se ejecuta con `py main.py --sin-postgres` para omitir el paso de carga a base de datos.

---

## Instalación paso a paso en un PC nuevo

### Paso 1 — Instalar Python

1. Ir a https://www.python.org/downloads/
2. Descargar la versión más reciente de Python 3 (ej: Python 3.12)
3. Al instalar, marcar obligatoriamente: **"Add Python to PATH"**
4. Completar la instalación

Verificar que quedó bien: abrir **Símbolo del sistema (cmd)** y ejecutar:
```
py --version
```
Debe mostrar algo como: `Python 3.12.x`

---

### Paso 2 — Instalar Visual Studio Code

1. Ir a https://code.visualstudio.com/
2. Descargar e instalar (siguiente, siguiente, instalar)
3. Abrir VS Code → ir a la pestaña **Extensiones** (ícono de cuadrados a la izquierda)
4. Buscar e instalar:
   - **Python** (de Microsoft) — obligatoria
   - **Pylance** (de Microsoft) — recomendada

---

### Paso 3 — Copiar la carpeta ML_DOT

Copiar la carpeta completa `ML_DOT` a la ruta deseada en el PC nuevo.
No importa en qué ruta quede — el proyecto se adapta automáticamente.

Estructura que debe llegar:
```
ML_DOT/
├── main.py
├── config.py
├── requirements.txt
├── 01_preparacion_datos.py  ...  06_cargar_postgres.py
├── utils_cargos.py
├── utils_evaluaciones.py
├── data/
│   ├── raw/              ← aquí van los archivos Excel de datos
│   └── referencia/       ← mercado_laboral.csv
├── docs/
└── outputs/              ← aquí aparecerán los resultados
```

> Los archivos Excel de datos (`historial_dotacion.xlsx`, `Ceses.xlsx`, etc.)
> deben copiarse dentro de `data/raw/`. Sin estos archivos el modelo no puede ejecutarse.

---

### Paso 4 — Instalar las dependencias Python

Abrir **Símbolo del sistema (cmd)**, navegar a la carpeta ML_DOT y ejecutar:

```
cd "C:\ruta\donde\quedo\ML_DOT"
py -m pip install -r requirements.txt
```

Esto descarga e instala automáticamente todas las librerías necesarias.
Tarda entre 2 y 5 minutos dependiendo de la conexión a internet.

Verificar que terminó sin errores (al final debe decir "Successfully installed...").

---

### Paso 5 — Instalar y configurar PostgreSQL (solo si se va a usar)

Si se quiere cargar los resultados en PostgreSQL para conectar Power BI:

1. Descargar PostgreSQL desde https://www.postgresql.org/download/windows/
2. Instalar con las opciones por defecto (puerto 5432, usuario postgres)
3. Anotar la contraseña que se configura durante la instalación
4. Abrir **pgAdmin** (se instala junto con PostgreSQL)
5. Crear la base de datos `people_analytics`:
   - Click derecho en **Databases** → **Create** → **Database**
   - Name: `people_analytics` → Save
6. Abrir `config.py` y actualizar la sección `POSTGRES_CONFIG` con las credenciales:

```python
POSTGRES_CONFIG = {
    "host":     "localhost",
    "port":     5432,
    "dbname":   "people_analytics",
    "user":     "postgres",
    "password": "tu_contraseña_aqui",   # <-- cambiar esto
}
```

---

### Paso 6 — Abrir el proyecto en VS Code

1. Abrir VS Code
2. **Archivo → Abrir carpeta** → seleccionar la carpeta `ML_DOT`
3. VS Code mostrará todos los archivos del proyecto en el panel izquierdo
4. Abrir el terminal integrado: **Terminal → Nuevo terminal** (o Ctrl + `)
5. El terminal abre directamente en la carpeta del proyecto

Para ejecutar el pipeline completo desde el terminal de VS Code:
```
py main.py
```

---

## Ejecutar el modelo

### Ejecución mensual normal (uso habitual)

```
py main.py --solo-scoring
```

Actualiza los scores del mes sin reentrenar el modelo. Tarda ~3–5 minutos.

### Primera ejecución o reentrenamiento completo

```
py main.py
```

Ejecuta los 6 pasos completos incluyendo entrenamiento. Tarda ~15–20 minutos.

### Sin PostgreSQL (si no está instalado o no está disponible)

```
py main.py --sin-postgres
```

Genera el reporte Excel pero no carga datos en la base de datos.

### Verificar conexión PostgreSQL sin insertar datos

```
py 06_cargar_postgres.py --test
```

---

## Qué archivos de datos se necesitan

Los archivos Excel deben estar en la carpeta `data/raw/`:

| Archivo | Obligatorio | Frecuencia de actualización |
|---|---|---|
| `historial_dotacion.xlsx` | Sí | Mensual |
| `Ceses.xlsx` | Sí | Mensual |
| `Descripcion_cargos.xlsx` | Sí | Cuando se crean nuevos cargos |
| `evaluacion_desempeño.xlsx` | No* | Anual (después de cada proceso de evaluación) |

*Sin evaluaciones el modelo igual funciona, pero pierde las features de desempeño.

El archivo `data/referencia/mercado_laboral.csv` viene incluido en la carpeta del proyecto y se actualiza manualmente una vez al año.

---

## Preguntas frecuentes

**¿Necesito saber programar para usarlo?**
No. Una vez instalado, el uso normal es ejecutar un comando en el terminal: `py main.py --solo-scoring`. El documento ejecutivo explica qué significan los resultados.

**¿Qué pasa si cambia la ruta de la carpeta?**
Nada. El proyecto detecta automáticamente dónde está instalado. Se puede mover o renombrar la carpeta sin modificar ningún archivo.

**¿Puedo ejecutarlo sin PostgreSQL?**
Sí. Usar `py main.py --sin-postgres`. Se genera igual el reporte Excel en `outputs/reporte_riesgo_mensual.xlsx`, que se puede conectar directamente a Power BI Desktop.

**¿Puedo ejecutarlo en Mac o Linux?**
Sí. Python y las dependencias son multiplataforma. El único ajuste sería la instalación de PostgreSQL y el path al ejecutable Python (en Mac/Linux usar `python3` en lugar de `py`).

**¿Dónde están los resultados?**
En la carpeta `outputs/` se generan:
- `reporte_riesgo_mensual.xlsx` — reporte Excel con todos los resultados
- `scores_mensuales.csv` — scores individuales por empleado
- `cargos_criticos.csv` — análisis de criticidad por cargo
- Gráficos PNG de importancia de variables y métricas del modelo

**¿Qué hago si sale un error al instalar dependencias?**
Probar con:
```
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
```
Si persiste el error con `psycopg2-binary` y no se necesita PostgreSQL, instalar el resto sin esa línea y ejecutar con `--sin-postgres`.

---

## Resumen rápido — checklist de instalación

```
[ ] Python 3.10+ instalado (con "Add to PATH" marcado)
[ ] VS Code instalado con extensión Python
[ ] Carpeta ML_DOT copiada con todos los archivos
[ ] Archivos Excel copiados en data/raw/
[ ] py -m pip install -r requirements.txt ejecutado sin errores
[ ] (Opcional) PostgreSQL instalado y base de datos people_analytics creada
[ ] (Opcional) Credenciales actualizadas en config.py
[ ] py main.py ejecutado correctamente
```

---

*Para detalles técnicos del modelo ver: `docs/modelo_predictivo_rotacion_TECNICO.md`*
*Para explicación del modelo sin tecnicismos ver: `docs/modelo_predictivo_rotacion_EJECUTIVO.md`*
