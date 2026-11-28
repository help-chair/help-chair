# Búsqueda textual de artículos mediante ORM

`articles.search.search_articles(queryset, text)` filtra un queryset de `Article`
mediante PostgreSQL FTS en español. Usa consulta `plain` (AND de lexemas), peso A
para `title`, B para `content`, relevancia descendente y UUID ascendente para
resolver empates. Palabras vacías sin lexemas producen cero coincidencias.

El llamador debe validar el texto y restringir previamente el queryset según la
identidad y audiencia autorizadas. La función conserva esos filtros, permite
contar y paginar el resultado y no concede permisos por sí misma. No añade rank,
fragmentos ni columnas derivadas a la respuesta de un futuro consumidor.

La migración nueva `0003_article_search_gin`, posterior al renombre inglés,
crea un GIN funcional idéntico a la expresión de búsqueda. Revertirla retira solo
el índice y conserva las filas; el mantenimiento posterior corresponde a
PostgreSQL. La creación normal del índice puede bloquear escrituras en tablas
grandes: planificar su aplicación según el tamaño y tráfico reales.

Pruebas PostgreSQL: stemming, pesos, AND, palabras vacías, orden estable,
filtros previos, actualización del índice y reversión/reaplicación. La prueba de
plan usa 6001 filas sintéticas y `EXPLAIN ANALYZE` sin forzar el planificador;
no constituye medición de producción ni promesa de latencia.

Este incremento parcial de #262/#275 no conecta la búsqueda a HTTP, modifica
permisos, habilita `/soluciones` ni acredita acuerdos de consumidores. El estado
de la API publicada y su autorización se verifica por separado.
