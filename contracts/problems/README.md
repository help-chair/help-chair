# Errores de identidad de Problems — propuesta #255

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
lista vacía o permiso concedido. La matriz actual deniega las doce operaciones;
autorización y visibilidad requieren acuerdo externo.

Trazabilidad de implementación: activación Problems
[`a7cb072`](https://github.com/help-chair/help-chair/commit/a7cb072fc990cb2db55b6803442bdf52867715c2),
con validador canónico del [PR381](https://github.com/help-chair/help-chair/pull/381).
Ese validador seguía abierto al preparar la activación; el contrato no acredita
su integración ni despliegue. La evidencia local del 29 de noviembre distingue
26 verificaciones críticas sobre develop de 8 en copia privada combinada con
el blob canónico381, sin skips. Incluye 401/503 y rechazo403 sin mutar PostgreSQL
en las doce operaciones. Aquí se reutiliza esa evidencia, sin repetir backend.

Consumidores identificados en `info.description`: Incidencias, Eventos, Frontend
y Knowledge. Sus propietarios se verifican en
[CODEOWNERS](../../.github/CODEOWNERS). Deben revisar estas respuestas antes de
considerarlas acordadas. `x-identity-errors-status` conserva esa distinción.
