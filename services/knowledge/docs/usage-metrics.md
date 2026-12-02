# Métricas de uso y valoración — parte A de #266

**Estado:** solo cálculo. `articles/metrics.py` agrega usos (#263) y valoraciones (#264),
pero **no hay rutas ni vistas**, no cambia `contracts/knowledge/openapi.yaml` (v1.0.0) y
no agrega ninguna operación a `OPERATION_PERMISSIONS` ni a `ARTICLE_SCOPES`.

## Bloqueos para exponerlas

1. **Contrato.** v1.0.0 está congelado y no tiene rutas de métricas. Agregarlas es un
   cambio aditivo (rutas y esquemas nuevos, sin tocar operaciones existentes), pero
   requiere publicar una **v1.1.0** con revisión de consumidores.
2. **Matriz de permisos (#255).** La operación `articles.metrics` no existe en la matriz:
   `metric_articles()` no devuelve ningún artículo y las métricas salen en cero. Abrirla
   requiere que Accesos y KB acuerden un permiso; el enum de Accesos no tiene uno de
   métricas y el contrato pide no inventar scopes. Las pruebas usan asociaciones
   explícitas solo de ensayo, como el resto de KB.

## Fuente de datos e idempotencia

- **Uso:** una fila de `ArticleUsage`. `UNIQUE(company, actor_id, interaction_id)` hace que
  una reentrega de la misma interacción no cree otra fila (`POST …/usos/` responde 200).
  Se cuentan **interacciones, no personas**.
- **Valoración:** `ArticleFeedback` guarda un valor vigente por uso. Un cambio de voto
  sobrescribe `is_helpful` en la misma fila, así que cuenta una sola vez y con su valor
  actual. No hay historial de votos: si un voto cambia, las métricas de un periodo pasado
  cambian con él.

## Definiciones

| Métrica | Definición |
|---|---|
| `usos` | Usos con `recorded_at` dentro del rango |
| `valoraciones` | De esos usos, los que tienen valoración vigente |
| `utiles` / `no_utiles` | Valoraciones vigentes con `util` verdadero / falso |
| `porcentaje_util` | `100 × utiles / valoraciones`, con un decimal y redondeo `ROUND_HALF_UP` (6.25 → 6.3) |

- **Denominador cero:** sin valoraciones, `porcentaje_util` es `null`; nunca 0 ni NaN.
- **Zona y unidad:** día **UTC**, independiente de `TIME_ZONE` y de la zona de la sesión.
- **Rango:** `desde` y `hasta` (`AAAA-MM-DD`) son **obligatorios** para que el resultado sea
  reproducible. Inclusivos: `[desde 00:00Z, hasta+1 00:00Z)`. `hasta ≥ desde`, máximo
  366 días. Un día en curso puede cambiar.
- **Valoraciones por la fecha del uso:** una valoración cuenta en el día de su uso, aunque
  se cree o cambie después; así el denominador es consistente y un cambio de voto no
  mueve la valoración de periodo.
- **Días vacíos:** la serie diaria contiene **todos** los días del rango; un día sin usos
  aparece con conteos en cero y `porcentaje_util: null`.
- **Artículos sin usos:** se **excluyen** de la lista por artículo. Un artículo archivado
  con usos en el rango sí aparece, con su estado.
- **Orden estable:** más usos primero; los empates, por `articulo_id` ascendente.

## Permisos y privacidad

- Exige el alcance **`soporte`** de la operación (`metric_articles(request)`), como las
  operaciones editoriales: las métricas son de gestión y abarcan artículos de audiencia
  `soporte`. El alcance `empresa` solo, sin identidad de Accesos o sin vista, no ve nada.
- Las agregaciones parten de `visible_articles()`: un artículo no visible no aporta a
  totales, serie diaria ni lista.
- Aislamiento por empresa: KB ya rechaza los JWT con otra `empresa`, y además cada consulta
  filtra `company = identidad.company`. Sin empresa válida, todo es cero.
- Nunca se devuelven `actor_id`, `interaction_id` ni fechas individuales; solo conteos.
  No se ofrecen personas únicas, desglose por actor ni series por artículo y día, que
  facilitarían reidentificar a alguien.

## API propuesta para la parte B (no implementada)

| Ruta | Parámetros | Respuesta |
|---|---|---|
| `GET /api/knowledge/v1/metricas/resumen/` | `desde`, `hasta` | `{desde, hasta, zona_horaria: "UTC", totales: {usos, valoraciones, utiles, no_utiles, porcentaje_util}, por_dia: [{fecha, usos, valoraciones, utiles, no_utiles, porcentaje_util}]}` |
| `GET /api/knowledge/v1/metricas/articulos/` | `desde`, `hasta`, `page`, `page_size` | Paginado `{count, next, previous, results: [{articulo_id, titulo, estado, usos, valoraciones, utiles, no_utiles, porcentaje_util}]}` |

Errores con los formatos de KB: 400 `datos_invalidos` (`campos.desde` / `campos.hasta`
salen de `MetricsRangeError.fields`), 401, 403, 404 (página fuera de rango) y 503.
Se usa `/metricas/…` porque el router captura `/articulos/{id}/` con cualquier segmento.

## Evidencia

**Pruebas** (`tests/test_usage_metrics.py`, PostgreSQL, datos sintéticos): denominador
cero, porcentajes y redondeo, cambio de voto y reentrega con la API real de #263/#264,
valoración contada en el día de su uso, límites UTC y desplazamientos horarios, días
vacíos, rango de 366 días, aislamiento por empresa, artículos no visibles, alcance
`soporte` frente a `empresa` o matriz ausente, orden estable y ausencia de identidades.

**Índice `(company, recorded_at)`: no se agrega.** Medición local única (PostgreSQL en
Docker, Windows), 200 artículos, usos repartidos en 2 años, 90 % de una empresa y 60 %
valorados; tiempos de `EXPLAIN (ANALYZE, BUFFERS)` en ms:

| Usos | Rango | Consulta | Sin índice | Con índice |
|---|---|---|---|---|
| 100 000 | 30 días | totales / por día / por artículo | 11 / 17 / 13 | 7 / 66 / 8 |
| 100 000 | 366 días | totales / por día / por artículo | 83 / 101 / 94 | 88 / 101 / 95 (seq scan) |
| 1 000 000 | 30 días | totales / por día / por artículo | 442 / 503 / 405 | 575 / 382 / 379 |
| 1 000 000 | 366 días | totales / por día / por artículo | 1119 / 2402 / 1916 | 1396 / 2090 / 1826 (seq scan) |

Con 366 días PostgreSQL elige seq scan aunque exista el índice, y con 30 días la mejora
es parcial e inconsistente. El costo dominante es el seq scan de `articles_articlefeedback`
en el join, no el filtro por fecha. Si el volumen real se acerca a estas cifras, conviene
revisar primero esa consulta en la parte B.

## Pendiente para la parte B

1. Propuesta de contrato **v1.1.0** (tag `metricas`, las dos rutas con
   `x-implementation-status: implementada-acceso-denegado-sin-matriz`, parámetros
   `Desde`/`Hasta`, esquemas, ejemplos sintéticos con días vacíos y `porcentaje_util: null`,
   respuestas 400/401/403/404/503) con revisión de los consumidores.
2. Vistas y rutas con `articles.metrics` cerrada (`None`) y pruebas de runtime contra el
   contrato.
3. Matriz de permisos de `articles.metrics` acordada con Accesos (#255).
4. Medición con volumen real antes de decidir índices o reescribir el join.

Referencia #266; no completa esa issue.
