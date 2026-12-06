# Almacenamiento de episodios de recurrencia

Contribución parcial de #41: agrega el almacenamiento local de patrones,
episodios y pertenencias a incidentes. No ejecuta detección ni crea problemas
automáticamente; el [registro operativo](registration.md) se documenta por separado.

`RegisteredPattern` identifica empresa, política y servicio. Cada `ProblemEpisode`
referencia un `Problem` local exclusivo, conserva sus parámetros de apertura y
permite numeración por patrón. Una restricción SQL admite como máximo un episodio
sin cierre por patrón; los episodios cerrados pueden conservarse como historial.

`EpisodeIncident` referencia una observación y un vínculo `ProblemIncident`
locales. Cada observación y vínculo admite una sola pertenencia. Las relaciones
usan `PROTECT`: eliminar un elemento referenciado produce `ProtectedError`.
No se añade manejo HTTP de ese error en esta contribución.

Estas restricciones no validan por sí solas la coherencia de empresa/servicio
entre observación, patrón y vínculo, el orden temporal, la numeración consecutiva
ni los parámetros de detección. Esas reglas y la serialización corresponden al
registro; no deben atribuirse al esquema garantías adicionales.

La migración `recurrence.0002` depende de `recurrence.0001` y de
`problems.0002_english_identifiers`; crea únicamente las tres tablas y sus
restricciones. Conserva los modelos y migraciones de la proyección existente,
los identificadores internos en inglés y el contrato JSON en español.

Verificación prevista: `make lint`, `make test`, `manage.py check` y
`manage.py makemigrations --check --dry-run`, con entorno real explícito y
PostgreSQL efímero. Las pruebas SQL incluyen altas válidas, identidad de patrón,
unicidad de número/episodio activo/pertenencias, separación de empresas,
protección de evidencia y rollback. No prueban ingesta, detector, API o transporte.
