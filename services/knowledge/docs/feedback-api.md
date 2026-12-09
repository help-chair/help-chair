# Valoración por uso — #264

Propuesta: PUT `/api/knowledge/v1/articulos/{id}/usos/{interaccion_id}/valoracion/`
con solo `util` booleano JSON estricto. No acepta query, texto libre, actor,
empresa o fechas. Identidad RS256 confiable y uso propio existente son obligatorios;
el uso debe corresponder a actor/empresa/artículo, no basta conocer su UUID.
Publicación y audiencia se comprueban en cada petición, incluidas repeticiones y cambios.

Primera fila201; idéntico200sin save/fecha; cambio autorizado200sustituye valor
de la misma fila. Archivo/pérdida de acceso impiden también repetir o cambiar.
Ausente/ajeno404indistinguible, identidad401, permisos403, DTO400 y caídaBD503.
No crea usos implícitos, no modifica artículo ni añade contadores.

ArticleFeedback añade solo FK/PK local al uso (PROTECT), booleano y fechasUTC.
No duplica actor/empresa ni recopila texto/PII adicional. Migración0005 depende
de0004_article_usage y no modifica migraciones anteriores o modelos canónicos.
Locks artículo→uso→valoración y serialización dentro de transacción garantizan
atomicidad/rollback y un valor vigente por uso. Revertir0005 borra valoraciones;
no es rollback operativo seguro. Retención junto con uso propuesta sin purga:
plazo/eliminación/agregadosanonimizados pendientes de acuerdo.

Varias interacciones de un actor permiten varias valoraciones por artículo:
la métrica cuenta interacciones, no personas únicas o lecturas verificadas.
No previene abuso mediante nuevos UUID. PUT opuestos se serializan; último
procesado vence, sin garantía causal/control de versiones. Cliente debe serializar
cambios; un reintento antiguo opuesto puede sustituir un cambio posterior.

Producción sigue denegada sin asociación en OPERATION_PERMISSIONS/ARTICLE_SCOPES.
Reutiliza UsagePermission y visible_articles confiables; no política alternativa,
roles administrativos implícitos o scopesKB inventados. Positivos SOLOfixtures
sintéticas con JWT real y filtro real, sin forzar autenticación/permisos verdaderos.

Pruebas críticas: create/retry/change, ownership, estados/audiencias, 401/403/404,
booleano estricto, rollback503, carreras opuestas/archivo, SQLúnico y migración
preservando usos/artículos. Desde Knowledge con PostgreSQL privado de ensayo:

```bash
uv run --frozen pytest -o addopts= -q tests/test_feedback_http.py tests/test_feedback_storage.py
```

QA se ejecuta en copia privada, sin leer .env operativos. Runtime actual sí
autocarga .env privado conforme401; las pruebas usan configuración efímera propia.
Contrato propuesto en PR separado a develop. No se edita Frontend/Eventos ni
se dispara su flujo al votar negativo. No métricas266, Jenkins, UI o testing
real acreditados. APIClient es HTTPenproceso, no TCP/Accesos remoto.
