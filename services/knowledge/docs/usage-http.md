# API de usos — #263

POST `/api/knowledge/v1/articulos/{id}/usos/` confirma uso explícito mediante
`interaccion_id` UUID con guiones. No acepta identidad/empresa/fecha/origen/voto.
Respuesta propuesta: id estable, interaccion_id, articulo_id, registrado_en UTC.
201 crea, 200 repite sin save/fecha nueva y 409 indica otro artículo para el mismo
actor/empresa/interacción sin revelar referencia previa. Otro actor puede usar
el mismo UUID. No hay GET por UUID, contador incremental ni registro desde GET.

Depende del esquema383 y autenticación315: imports de modelo/política diferidos,
sin duplicar sus archivos. Si falta315 o la matriz/audiencia, se deniega incluso
JWT administrador; el permiso provisional AllowAll nunca habilita esta ruta.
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

QA crítica: `uv run --frozen pytest tests/test_usage_http.py -k 'not missing_schema' --no-cov` en copia
privada con315/383 canónicos. En base sin315 ejecutar solo `-k closed`; con315 y
sin383, `-k missing_schema`. Producción conserva denegación sin acuerdo. Estos
ensayos no son suite global, CI, Accesos real, habilitación o despliegue.
