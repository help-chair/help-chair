# API de usos — #263

POST `/api/knowledge/v1/articulos/{id}/usos/` confirma uso explícito mediante
`interaccion_id` UUID con guiones. No acepta identidad/empresa/fecha/origen/voto.
Respuesta propuesta: id estable, interaccion_id, articulo_id, registrado_en UTC.
201 crea, 200 repite sin save/fecha nueva y 409 indica otro artículo para el mismo
actor/empresa/interacción sin revelar referencia previa. Otro actor puede usar
el mismo UUID. No hay GET por UUID, contador incremental ni registro desde GET.

El esquema383 y autenticación315 ya están integrados. Los imports de modelo y
política siguen diferidos para fallar cerrado ante instalaciones incompletas,
sin duplicar sus archivos. Sin matriz/audiencia se deniega incluso JWT administrador.
Tras autorizar, falta de esquema/tabla o BD da503 saneado, sin romper health.
Artículo publicado y visible en cada petición, incluso soporte/reintento;
archivo o pérdida de acceso no permiten recuperar éxito histórico. Bloqueo de
artículo compatible con editorial y unicidadSQL/savepoint383 para concurrencia.

COUNT de filas representa confirmaciones únicas, no visitas/personas/resolución.
Retención propuesta sin purga automática; plazo/eliminación pendientes, pues
purga pierde deduplicación. La propuesta detallada y OpenAPI se entregan en rama
de contrato independiente hacia develop; requieren revisión de consumidores.
Frontend actual no emite usos; no se edita ni se afirma recorrido UI. Eventos/
Incidencias/Problems necesitan acuerdo de identidad/delegación humana; no se
inventan identidades de servicio. No implementa valoración264 ni métricas266.

QA crítica: `uv run --frozen pytest tests/test_usage_http.py --no-cov` con
PostgreSQL privado y configuración aislada. La ausencia de esquema se simula
explícitamente; las regresiones usan el URLconf real, preservando búsqueda,
editorial, soluciones y usos. Producción conserva denegación sin acuerdo. Estos
ensayos no son suite global, CI, Accesos real, habilitación o despliegue.

La composición de rutas ya se integró en el [PR #402](https://github.com/help-chair/help-chair/pull/402).
El complemento #404 mantiene estas regresiones sin duplicar esa corrección ni
el validador contractual. Este complemento incorpora #402 antes de validarse.
La paginación común normaliza ceros iniciales antes de convertir números:
una página o tamaño pequeño con miles de ceros no genera500 ni cambia el tamaño
solicitado por el valor predeterminado. Búsqueda conserva400 para tamaños inválidos
y404 para páginas fuera de rango. Las regresiones están en
`tests/test_search_http.py`, con JWT y asociaciones solo de ensayo.
