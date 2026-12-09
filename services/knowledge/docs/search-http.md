# API de búsqueda — #262

`GET /api/knowledge/v1/articulos/` admite q opcional, estado, categoría y
page/page_size. `GET /api/knowledge/v1/soluciones/` exige q, admite categoría y
page/page_size y devuelve solo publicados accesibles. DTO y prefijos existentes;
no campos derivados de UI, ranking ni snippets en la respuesta.

Ambas consultas exigen AccessAuthentication y la política cerrada canónica de
PR315. Si falta, se deniega sin invocar el AllowAll provisional. Las asociaciones
articles.list y solutions.list no tienen concesión de producción: ausencia
equivale a None. JWT válido no concede operación o audiencia. No se deduce
delegación ni actor/empresa del query; no habilitar hasta acordar esos alcances.
Las otras operaciones CRUD conservan la implementación heredada. La subclase
heredará las acciones editoriales cuando se integre PR396, sin copiar sus archivos.

visible_articles limita antes de filtros, ranking, conteo y paginación. q requiere
1–200 caracteres, alguno no blanco; vacío, NUL, exceso, parámetros repetidos o
desconocidos y páginas/tamaños inválidos devuelven400; page_size máximo100.
Sin coincidencias o categoría válida desconocida:200 vacío. BD caída:503 saneado.
Sin q:updated_at descendente/id; con q:relevancia descendente/id.

Se reutiliza articles.search y GIN0003: español, títuloA/contenidoB, plain AND,
ts_rank nativo sin normalización. No se cambia índice/modelo/migración ni motor.
Las pruebas ORM y evidencia del índice existentes no se presentan como nuevas.
Las pruebas HTTP críticas usan PostgreSQL privado, JWT firmado efímero, JWKS
simulado y política explícita solo en snapshot315; no son habilitación real.

Frontend actual conserva categoría string/null y recorre todas las páginas con
leerTodasLasPaginas. api/knowledge.ts admite q, pero la pantalla busca localmente;
la API no acredita recorrido UI o llamadas de servicio de Eventos. Su selección,
timeout/reintentos y eventual contexto delegado siguen pendientes. Sin cambios
Frontend, YAML contractual, permisos acordados, despliegue o pruebas Jenkins.
