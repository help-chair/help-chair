# problems/v1.0.0

Primera versión estable del servicio de Problemas de Help Chair (ITIL v4 · Problem
Management). Cubre el registro y el ciclo de vida del problema, su vínculo con incidentes,
los errores conocidos con artículo de la Base de Conocimiento y la detección de incidentes
recurrentes. Se prepara en #270 junto con [knowledge/v1.0.0](../../knowledge/docs/RELEASE-v1.0.0.md);
el guion de aceptación y la trazabilidad están en [uat-v1.0.0.md](uat-v1.0.0.md).

## Estado de la entrega

| Etapa | Estado al 7 dic 2026 |
| --- | --- |
| **Preparado** | ✅ Código, contrato 1.1.0 y documentación en `develop` (`36924e4`). La regresión, el cotejo del contrato y dos ensayos UAT pasan (ver "Cómo se valida"). |
| **Integrado** | ✅ en `develop`: todos los PR de la lista final están fusionados. ❌ en `main`: todavía tiene solo el commit inicial (`1b9e0fe`), sin ningún cambio de este servicio. |
| **Aceptado** | ⏳ Pendiente. Los ensayos UAT son evidencia del equipo, no la aceptación. Falta que Dona y los consumidores (Frontend, Incidencias) revisen y den su visto bueno. |
| **Publicado** | ❌ No hay tag `problems/v1.0.0`, GitHub Release ni imagen en GHCR. |

Checklist para publicar. Se hace sobre `main` y solo cuando Dona lo autorice:

- [ ] Dona autoriza la entrega y la integración de `develop` en `main`.
- [ ] Se repite la regresión sobre el commit de `main` que se va a etiquetar.
- [ ] Tag anotado `problems/v1.0.0` sobre ese commit de `main`.
- [ ] GitHub Release `problems/v1.0.0`, con este documento como notas.
- [ ] Imagen `ghcr.io/help-chair/hc-problems` publicada desde Jenkins. Se registran SHA y digest en la sección 9 del [runbook](operation-runbook.md).
- [ ] Despliegue en testing con Accesos real, que repite las secciones 3 a 7 del runbook.
- [ ] Se cierra #270.

## Qué entrega

**Problemas.**
- Listado paginado con filtros `estado`, `prioridad` y `origen`, más alta, detalle y edición parcial.
- El PATCH serializa la edición con bloqueo de fila y rechaza tipos y campos que no corresponden.
- Todo problema nace en `registrado`. Los que crea la detección de recurrencias llevan origen `patron`.

**Ciclo de vida.** Hay seis estados y las transiciones se validan:

```text
registrado → en_analisis ⇄ causa_identificada → error_conocido → resuelto → cerrado
```

- `en_analisis` puede volver a `registrado`.
- De `causa_identificada` se puede ir directo a `resuelto`.
- `resuelto → en_analisis` reabre el problema.
- `causa_identificada` y `error_conocido` exigen causa raíz.
- Al resolver se fija `resuelto_en`, y al reabrir se limpia.
- Repetir el estado actual, o salir de `cerrado`, responde 409 `transicion_invalida`.

**Vínculo con incidentes.**
- Se vincula por ID externo (`incidente_id`, sin FK a Incidencias) y se desvincula con 204.
- Repetir un vínculo responde 409 `incidente_ya_vinculado`.
- Un vínculo que es evidencia de un episodio de recurrencia no se puede borrar: 409 `vinculo_protegido`.

**Errores conocidos.**
- Listado con `activo` y búsqueda `q`, más alta, detalle y PATCH. No hay DELETE.
- `articulo_kb_id` se valida contra Knowledge (#265). Debe ser el UUID de un artículo publicado y se guarda en minúsculas.
- Si el artículo está en borrador, archivado, no existe o no es visible, responde 400 con el motivo.
- Si Knowledge no responde, responde 503 `conocimiento_no_disponible` y no guarda nada.

**Recurrencias (#36, #38 y #41).**
- Recibe las observaciones de Incidencias por NATS JetStream con mTLS (`consume_observations`), las ingiere sin duplicados y detecta patrones con umbral N en una ventana de T días.
- `run_recurrence` registra un problema de origen `patron` por patrón y vincula sus incidentes como evidencia protegida.
- El chart trae el CronJob `problems-recurrence`, suspendido por defecto.

## Seguridad

- **Tokens:** JWT RS256 de Accesos, verificado con el JWKS configurado del stack. Se comprueban emisor, tiempos, `sub`, empresa (`EMPRESA_ID`) y tipos de claims.
  - El caché de claves dura 300 s, con timeout de 3 s y sin seguir redirecciones.
  - Si el JWKS no está disponible, la respuesta es 503 `identidad_no_disponible`, nunca un acceso abierto.
- **Autorización por permisos firmados, no por rol** (#478, #536), según la [matriz normativa](../../../contracts/knowledge/authorization.md):

  | Operación | Permisos |
  | --- | --- |
  | Leer | `tickets:ver` + capacidad de soporte |
  | Registrar o vincular | `tickets:escalar` |
  | Editar, cambiar de estado, desvincular o escribir errores conocidos | `tickets:atender` + `tickets:resolver`, y ser el responsable del problema; `empresa:configurar` permite actuar sobre otro responsable |
  | Reasignar | `empresa:configurar` |

  El usuario final no entra al módulo.
- **Errores:** 401 con `WWW-Authenticate: Bearer`, 403 sin cambios en los datos y 404 sin revelar recursos ajenos.
- **Datos y secretos:**
  - El actor sale del `sub` verificado, nunca del cuerpo.
  - Hay cabeceras de seguridad HTTP.
  - Los logs en JSON no muestran tokens, credenciales ni valores de configuración.
  - El `.env` es solo local y queda fuera de Git y de la imagen.

## Integración

| Con | Cómo | Estado |
| --- | --- | --- |
| Accesos | JWKS `/api/access/v1/.well-known/jwks.json` y permisos del catálogo vigente, incluido `tickets:resolver` (PR #527) | Probado con Accesos real en el UAT |
| Knowledge | `GET /api/knowledge/v1/articulos/{id}/` reenviando el Bearer del usuario (`KB_BASE_URL`, `KB_TIMEOUT_SECONDS`) | Probado con Knowledge real (#526 y UAT). Falta configurarlo en Helm (ver limitaciones) |
| Incidencias | `incident.observed` por JetStream, según `contracts/messages/incidents-problems/` y el acuerdo de #535 | Ensayado localmente (#555). La política N/T de producción está pendiente en #38 |
| Frontend | Consume las 12 operaciones (#380, #482 y #539) | Fuera del alcance de este UAT |

## Contrato

`contracts/problems/openapi.yaml` **1.1.0**: 12 operaciones de negocio bajo `/api/problems/v1/` y dos
de salud. La 1.1.0 (#265) añade la validación de `articulo_kb_id` y el 503 `conocimiento_no_disponible`.
La versión del contrato no es la del servicio: `problems/v1.0.0` entrega el contrato 1.1.0.

Cotejo del 7 dic 2026 contra el esquema runtime (`scripts/export_schema.py`): las 12 operaciones coinciden
en ruta, método, `operationId`, códigos de respuesta, parámetros y propiedades de entrada y salida. Las
únicas diferencias son `/health/live` y `/health/ready`, que son vistas Django fuera de DRF, se declaran
a mano y no aparecen en la exportación. Ya lo documentaba el README del contrato.

## Despliegue

- **Migraciones:** `problems` 0001–0002 y `recurrence` 0001–0002.
- **Variables:**
  - Obligatorias: `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS`, `JWKS_URL`, `JWT_ISSUER` y `EMPRESA_ID`.
  - Para errores conocidos con artículo: `KB_BASE_URL` y `KB_TIMEOUT_SECONDS` (de 1 a 10 s, 3 por omisión).
  - Para recurrencias: las de JetStream/mTLS y `PATTERNS_THRESHOLD`.
  - Referencia: `.env.example`.
- **Helm** `platform/deploy/helm/stack/services/problems.yaml` (`externalRuntimeSecret: true`): la API más el CronJob `problems-recurrence` suspendido.
- **Operación** (salud, SIGTERM, cambio y vuelta atrás de imagen, respaldo): [operation-runbook.md](operation-runbook.md).

## Cómo se valida

Regresión del 7 dic 2026 sobre `develop` `36924e4`, en Linux (`python3.12-bookworm-slim`, como CI) y con
PostgreSQL 16 del compose del servicio (puerto 5445):

| Comprobación | Resultado |
| --- | --- |
| `ruff check .` | All checks passed! |
| `ruff format --check .` | 124 files already formatted |
| `pytest` (con schemathesis y alineación con el contrato) | **1131 passed**, cobertura **96,75 %** (mínimo 60 %) |
| `openapi_spec_validator contracts/problems/openapi.yaml` | OK |
| Cotejo contrato ↔ runtime | 12/12 operaciones coinciden (solo difieren las rutas de salud, que se declaran a mano) |
| UAT con Accesos, Problems y Knowledge reales | 51/51 casos de los dos ensayos ([uat-v1.0.0.md](uat-v1.0.0.md)) |

Problems no tiene un validador de contrato propio, como `validate_contract.py` de Knowledge. Lo cubren
`tests/test_contract.py` (schemathesis), `tests/test_contract_alignment.py` y `tests/test_runtime_schema.py`.

Para repetirlo: `make lint` y `make test` en `services/problems`, con el PostgreSQL de `compose.yaml` y
un `.env` privado.

## Limitaciones conocidas

1. **`KB_BASE_URL` falta en los despliegues compartidos.**
   - No aparece en `platform/deploy/helm/stack/services/problems.yaml` ni en `platform/deploy/local/compose.yaml`.
   - Sin esa variable, crear o editar un error conocido con artículo responde 503 `conocimiento_no_disponible`. El resto del servicio funciona.
   - El compose propio del servicio sí la declara. Corregirlo corresponde a Deploy y al dueño del chart.
2. **Con la BD caída, la API responde 500 en HTML.** Es el hallazgo de #555; Knowledge, en el mismo caso, responde 503 JSON. El contrato no declara ese 503 y queda para un issue aparte.
3. **El README del contrato tiene un dato viejo.** `contracts/problems/README.md` dice que `info.version` es 1.0.0, pero el contrato y `SPECTACULAR_SETTINGS` son 1.1.0. Es solo documentación; este PR no cambia el contrato.
4. **La recurrencia programada está apagada.** El CronJob está suspendido y la política, N, T y la frecuencia esperan el acuerdo con Incidencias en #38 (abierto).
5. **No hay imagen publicada ni despliegue en testing verificado.** Ver la sección 1 del runbook.
6. **En Windows fallan 6 pruebas** por permisos POSIX `0600` y por `asyncio` en el bucle de Windows. La referencia es Linux, igual que CI.
7. **El 403 tiene un código distinto en cada servicio:** Problems usa `sin_permiso` y Knowledge `no_permitido`. Cada uno está documentado en su contrato; Frontend debe aceptar los dos.
8. **El UAT no cubre todo:** fue por HTTP, sin navegador, con IDs de incidente sintéticos y sin Incidencias ni NATS reales.

## PRs principales

| Área | PR |
| --- | --- |
| Esquema, contrato y cimientos | #166, #182, #231, #242, #290 |
| API de problemas, estados y vínculos | #286, #288, #382, #387, #388, #394, #395 |
| Errores conocidos y KB | #292, #384, #450, #519, #526 |
| Identidad y autorización | #303, #365, #367, #381, #392, #393, #477, #478, #536, #538 |
| Recurrencias | #284, #295, #298, #302, #310, #370, #389, #390, #391, #535, #540 |
| Contrato v1 y calidad | #317, #378, #379, #409, #407, #401, #516, #543 |
| Operación | #555 |
