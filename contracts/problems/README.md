# Contrato de Problems

## Matriz adoptada de autorización — #255

La [política normativa única de Problems y KB](../knowledge/authorization.md)
recoge la matriz adoptada por Pablo: permisos firmados de Accesos, empresa y
condiciones del objeto. La etiqueta de rol se valida/audita sin conceder acceso.
La revisión de tickets:resolver se entrega en PR536/537 y su matriz normativa. La implementación corresponde
a una serie separada de PR; este contrato no acredita activación ni despliegue.
No cambia rutas, DTO, scopes ni versiones. La evidencia y referencias a una
matriz pendiente que aparecen más abajo son históricas y no sustituyen esta
decisión. La política enlazada registra las contribuciones verificadas localmente
y su orden de integración; el runtime depende de los PR y configuración desplegados.

## Contrato v1 — #277

- `info.version` es **1.0.0**, igual que `SPECTACULAR_SETTINGS["VERSION"]` del servicio.
- Rutas, métodos, campos, enums, códigos de respuesta y cabeceras coinciden con el
  esquema runtime exportado (`OPENAPI_OUTPUT=/tmp/problems.yaml uv run python
  scripts/export_schema.py`); los nombres de los schemas pueden diferir. La única
  diferencia esperada es `/health/live` y `/health/ready`: se declaran aquí con la misma
  definición que en el contrato de Knowledge, pero son vistas Django fuera de DRF y no
  aparecen en la exportación.
- Para alinear el runtime con el contrato, el servicio documenta los IDs como `int64`
  (son `BigAutoField`), las cuatro claves de la paginación como requeridas y la cabecera
  `WWW-Authenticate: Bearer` de cada 401. El 409 `vinculo_protegido` de
  `unlinkProblemaIncidente` lo implementa el PR #388.
- Ejemplos: el incidente es `'42'` (`'1045'` en el 409 `incidente_ya_vinculado`, para no
  confundirlo con `PRB-42`) y `articulo_kb_id` usa el UUID canónico de la fixture de KB
  (`10900000-0000-4000-8000-000000000002`), en lugar de `INC-1` y `KB-128`.
- Verificación local (29-11-2026, Windows, PostgreSQL de cada servicio): comparación
  contrato/exportación sin diferencias salvo health; `openapi-spec-validator` OK en ambos
  contratos; `ruff check` y `ruff format --check` limpios; Prism 5.16.0 sirve
  `/api/problems/v1` y `/api/knowledge/v1` (16/16 comprobaciones cada uno).
- `pytest`: 776 pasan, incluido `tests/test_contract.py` (schemathesis); 9 fallan igual
  en develop sin estos cambios (permisos POSIX `0600` y tiempos de bloqueo en Windows).

Las respuestas de identidad se proponen para revisión de consumidores; no son
un acuerdo de permisos ni habilitan operaciones. El YAML conserva rutas, DTO,
parámetros y respuestas de dominio. A las doce operaciones existentes se añaden
403 y 503; 401 ya existía y declara el desafío `WWW-Authenticate: Bearer`.

| HTTP | Código canónico | Comportamiento |
| --- | --- | --- |
| 401 | no_autenticado | Credencial ausente o inválida/expirada, con validador disponible para comprobarla |
| 403 | sin_permiso | Identidad válida sin autorización acordada; también administrador |
| 503 | identidad_no_disponible | Falta validador/configuración o falla JWKS sin clave vigente utilizable |

Los cuerpos reutilizan `Error` (`codigo`, `detalle`, `campos` opcional) y contienen
ejemplos sintéticos sin credenciales. Una indisponibilidad no se presenta como
lista vacía o permiso concedido. El runtime cotejado deniega las doce operaciones;
la autorización y visibilidad adoptadas se definen en el documento enlazado.

Trazabilidad de implementación: activación Problems
[`a7cb072`](https://github.com/help-chair/help-chair/commit/a7cb072fc990cb2db55b6803442bdf52867715c2),
con validador canónico del [PR381](https://github.com/help-chair/help-chair/pull/381).
Ese validador seguía abierto al preparar la activación; PR381 y la activación
PR392 ya están integrados. Eso no acredita despliegue ni ejecución de la matriz.
La evidencia local del 29 de noviembre distingue
26 verificaciones críticas sobre develop de 8 en copia privada combinada con
el blob canónico381, sin skips. Incluye 401/503 y rechazo403 sin mutar PostgreSQL
en las doce operaciones. Aquí se reutiliza esa evidencia, sin repetir backend.

Consumidores identificados en `info.description`: Incidencias, Eventos, Frontend
y Knowledge. Sus propietarios se verifican en
[CODEOWNERS](../../.github/CODEOWNERS). Deben revisar estas respuestas antes de
considerarlas acordadas. `x-identity-errors-status` conserva esa distinción.
# Propuesta de respuesta por evidencia protegida — #258 / #272

DELETE del vínculo mantiene 204 para eliminación y 404 para recurso ausente.
La adición propuesta es 409 `vinculo_protegido`, con el esquema `Error` existente,
cuando una pertenencia local de `EpisodeIncident` conserva evidencia del vínculo.
La denegación no debe borrar observaciones, episodios, patrones o pertenencias.

El esquema de episodios #310 ya está integrado; esta propuesta no implementa el
handler HTTP ni ejecuta el registro automático. Su complemento del servicio se
revisa separado sobre la ruta existente, sin duplicar endpoints o modelos.
La API actual no maneja `ProtectedError` y puede devolver500 aunque la BD conserva
la evidencia; la conversión a409 es la alineación propuesta, no una garantía acordada.
La incorporación del código de error necesita revisión de consumidores y no se
considera acordada por disponer de esta propuesta o por integrar el esquema.
