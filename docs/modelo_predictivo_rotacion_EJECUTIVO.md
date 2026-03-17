# Modelo Predictivo de Riesgo de Rotación de Personal
## Documento Ejecutivo

**Empresa Eléctrica Chilena**
**Área:** People Analytics — Gerencia de Personas
**Versión:** 1.0 | Marzo 2026

---

## ¿Qué es este modelo y para qué sirve?

El modelo de riesgo de rotación es una herramienta de análisis que **anticipa qué colaboradores tienen mayor probabilidad de renunciar voluntariamente** en los próximos meses, y evalúa **qué tan difícil sería reemplazar a cada persona** si eso ocurriera.

En lugar de reaccionar cuando alguien ya tomó la decisión de irse, el modelo permite actuar antes: identificar a tiempo a las personas en riesgo, entender las razones, y tomar decisiones de retención con información concreta.

---

## ¿Qué problema resuelve?

La rotación voluntaria de personal genera costos directos e indirectos significativos:
- Reclutamiento y selección de reemplazos
- Tiempo de inducción y curva de aprendizaje
- Pérdida de conocimiento institucional
- Impacto en la continuidad operacional, especialmente en cargos técnicos especializados

Hoy, la mayoría de las organizaciones se enteran de una renuncia cuando el colaborador ya decidió irse. Este modelo adelanta esa conversación entre **3 y 6 meses**.

---

## ¿Cómo funciona? La explicación sin tecnicismos

El modelo aprende de la historia. Revisa 9 años de registros de personal (2017–2026) y busca patrones: ¿qué tenían en común los colaboradores que renunciaron voluntariamente? ¿Cuánto tiempo llevaban en la empresa? ¿Cómo estaba su sueldo respecto a su banda? ¿Cómo venía evolucionando su nota de desempeño?

Con esos patrones identificados, el modelo los aplica al equipo activo actual y estima, para cada persona, una probabilidad de renuncia.

Es comparable al trabajo de un analista de datos muy experimentado que revisara el historial completo de cada colaborador cada mes y dijera: *"Este perfil, con estas características, históricamente ha tenido un 43% de probabilidad de renunciar en los próximos meses."*

La diferencia es que el modelo lo hace para todos los colaboradores activos simultáneamente, todos los meses, en forma objetiva y replicable.

---

## ¿Qué datos considera?

El modelo utiliza información que ya existe en los sistemas de la empresa. No requiere encuestas ni datos adicionales. Las variables se agrupan en cuatro dimensiones:

### 1. Trayectoria en la empresa
- **Antigüedad** en años y meses
- **Edad** del colaborador
- **Mes y trimestre** del año (las renuncias tienen estacionalidad: hay más salidas en ciertos períodos)

### 2. Situación salarial
- **Posición en la banda salarial** del cargo (¿está en el cuartil bajo, medio o alto?)
- **Relación con el promedio interno** del cargo (¿gana más o menos que sus pares?)
- **Meses sin aumento de sueldo** (estancamiento salarial)
- **Variación del sueldo en los últimos 12 meses** (¿ha habido movimiento o no?)

### 3. Evaluación de desempeño
- **Nota de la última evaluación** disponible
- **Promedio histórico** de evaluaciones
- **Nota vs. el promedio de la empresa** (¿está sobre o bajo la media?)
- **Tendencia**: ¿su desempeño viene mejorando o bajando?
- **Alerta combinada**: colaborador con desempeño alto y sin aumento salarial en más de 6 meses — señal de alta probabilidad de fuga

### 4. Perfil del cargo
- **Años de experiencia requeridos** para el cargo
- **Familia profesional** (TI, Técnico Eléctrico, Legal, Ingeniería, etc.)
- **Demanda laboral externa** del perfil (¿cuántas empresas en el mercado buscan ese tipo de profesional?)

### 5. Variables organizacionales
- Gerencia, subgerencia, área de personal
- Tipo y clase de contrato
- Grupo de personal

---

## ¿Qué entrega el modelo cada mes?

El modelo produce dos reportes complementarios que se visualizan en Power BI:

---

### Reporte 1 — Riesgo individual por colaborador

Por cada persona activa, el modelo entrega:

| Indicador | Descripción | Ejemplo |
|---|---|---|
| **Probabilidad de renuncia** | Porcentaje de 0 a 100% | 43% |
| **Nivel de riesgo** | Clasificación en tres niveles | Riesgo Medio |
| **Ranking** | Posición relativa en el período | #5 de 691 |

**Niveles de riesgo:**
- 🔴 **Riesgo Alto** — probabilidad ≥ 50%. Requiere atención inmediata.
- 🟡 **Riesgo Medio** — probabilidad entre 20% y 49%. Monitorear activamente.
- 🟢 **Riesgo Bajo** — probabilidad < 20%. Sin acción urgente.

En Power BI es posible filtrar por gerencia, subgerencia, nivel de riesgo, antigüedad y otros atributos para enfocar los esfuerzos de retención.

---

### Reporte 2 — Criticidad de cargos y dificultad de reemplazo

Este reporte responde una pregunta distinta: *si esta persona se va, ¿qué tan difícil es reemplazarla rápidamente?*

Considera cuatro factores:

| Factor | Peso | Qué mide |
|---|---|---|
| Tasa histórica de salida del cargo | 30% | ¿Con qué frecuencia queda vacante este cargo? |
| Volatilidad del equipo | 15% | ¿El equipo es joven y todavía inestable? |
| **Dificultad de reemplazo** | **45%** | ¿Hay alguien que pueda cubrir inmediatamente? |
| Demanda del perfil en el mercado | 10% | ¿Muchas empresas compiten por este mismo perfil? |

El factor más importante es la **dificultad de reemplazo**, que combina:

- **Cobertura interna**: ¿hay otras personas en el mismo cargo con suficiente antigüedad para cubrir la vacante? Si hay solo una persona, o si todos son muy nuevos, la cobertura interna es nula.
- **Escasez externa**: ¿cuántos años de experiencia exige el cargo y qué tan demandado es ese perfil en el mercado? Un cargo técnico eléctrico especializado con 7 años de experiencia requeridos es mucho más difícil de cubrir externamente que un cargo administrativo de entrada.

**Resultado:** Cada cargo recibe una clasificación de criticidad:
- 🔴 **Alta criticidad** (sobre el percentil 75)
- 🟡 **Media criticidad** (entre percentiles 50 y 75)
- 🟢 **Baja criticidad** (bajo el percentil 50)

---

## ¿Cómo se validan los resultados? ¿El modelo es confiable?

El modelo se valida con una técnica llamada **validación cruzada temporal**, que simula exactamente cómo se usaría en producción:

1. Se entrena con datos hasta un mes determinado (por ejemplo, hasta diciembre 2019)
2. Se predice para los 6 meses siguientes (enero–junio 2020), donde ya sabemos quién renunció
3. Se compara lo que predijo con lo que realmente ocurrió
4. Se repite esto avanzando en el tiempo, generando 14 evaluaciones independientes

Esto garantiza que el modelo **nunca usa información futura para predecir** — la validación refleja condiciones reales de uso.

La métrica principal de evaluación es el **AUC-ROC** (Area Under the Curve), que mide qué tan bien separa el modelo a quienes renuncian de quienes se quedan. Un valor de 0.5 equivale a adivinar al azar; valores cercanos a 1.0 indican alta capacidad predictiva.

---

## ¿Qué oportunidades entrega este modelo a RRHH?

### Retención proactiva
Identificar a las personas con **Riesgo Alto** antes de que tomen la decisión. Una conversación a tiempo, un ajuste salarial o una oportunidad de desarrollo puede cambiar el resultado. El costo de retener es significativamente menor que el costo de reemplazar.

### Priorización de recursos
No todos los casos de riesgo son igual de urgentes. El cruce entre **riesgo de renuncia** y **dificultad de reemplazo** permite priorizar:
- Una persona con riesgo alto en un cargo de alta criticidad → intervención urgente
- Una persona con riesgo medio en un cargo con sucesor interno listo → menor urgencia

### Planificación de sucesión
El reporte de cargos críticos entrega datos concretos sobre qué cargos no tienen sucesor interno viable. Esto permite diseñar planes de desarrollo y transferencia de conocimiento antes de que el cargo quede vacante.

### Identificación de alertas salariales
La variable *desempeño alto sin aumento en más de 6 meses* es una señal combinada especialmente poderosa. Permite identificar a los colaboradores que el mercado laboral también considera atractivos y que podrían estar siendo contactados activamente.

### Seguimiento histórico
El modelo acumula los resultados cada mes en PostgreSQL. Esto permite ver la evolución del riesgo de un colaborador en el tiempo, identificar si las acciones de retención tomadas tuvieron efecto, y analizar tendencias por gerencia o área.

---

## ¿Qué limitaciones tiene?

El modelo es una herramienta de apoyo, no un oráculo. Hay algunas consideraciones importantes:

- **No predice con certeza**: entrega probabilidades, no certezas. Un colaborador con 60% de probabilidad puede quedarse; uno con 15% puede renunciar. El valor está en identificar patrones y priorizar, no en garantizar el resultado individual.

- **Predice renuncias voluntarias**: no predice despidos, jubilaciones ni término de contrato. Está diseñado para anticipar decisiones que el colaborador toma por voluntad propia.

- **Requiere datos actualizados**: la calidad de la predicción depende de que el historial de dotación, las evaluaciones de desempeño y los datos salariales estén al día. Datos desactualizados generan predicciones menos precisas.

- **No explica el "por qué"**: el modelo dice *quién* tiene riesgo, pero la conversación de retención para entender *por qué* y *qué hacer* sigue siendo responsabilidad de la jefatura y RRHH.

- **Los patrones históricos se aplican al presente**: si la empresa o el mercado laboral cambian estructuralmente (reestructuración, pandemia, etc.), el modelo debe ser reentrenado con datos más recientes.

---

## Ciclo de actualización

El modelo está diseñado para ejecutarse **una vez al mes**, idealmente los primeros días del mes con los datos del mes cerrado. El proceso es automatizado y tarda aproximadamente 15–20 minutos en completarse, generando los reportes Excel y actualizando las tablas en PostgreSQL para que Power BI refleje los datos más recientes.

---

## Glosario rápido

| Término | Significado en lenguaje simple |
|---|---|
| **Probabilidad de renuncia** | De cada 100 personas con ese perfil, cuántas renunciaron históricamente |
| **AUC-ROC** | Nota del modelo: qué tan bien distingue quién se va de quién se queda (0.5 = azar, 1.0 = perfecto) |
| **Banda salarial** | Rango de sueldos definido para el cargo (mínimo, promedio, máximo) |
| **Sucesor interno viable** | Persona en el mismo cargo con 2 o más años de antigüedad que puede cubrir la vacante |
| **Índice de criticidad** | Puntaje 0-1 que resume qué tan difícil es cubrir un cargo si queda vacante |
| **Validación temporal** | Forma de probar el modelo usando el pasado como si fuera el presente, sin trampa |

---

*Documento preparado por el área de People Analytics. Para consultas sobre el modelo o los resultados, contactar al responsable de mantenimiento del sistema (ver documento técnico).*
