# knowledge/v1.0.0

Primera versión estable del servicio de Base de Conocimiento (KB) de Help Chair (ITIL v4 ·
Knowledge Management). Cubre los artículos con su flujo editorial, la búsqueda de
soluciones, el registro de uso y valoración y las métricas agregadas. Se prepara en #270
junto con [problems/v1.0.0](../../problems/docs/RELEASE-v1.0.0.md); el guion de aceptación
y la trazabilidad están en [uat-v1.0.0.md](../../problems/docs/uat-v1.0.0.md).

## Estado de la entrega

| Etapa | Estado al 7 dic 2026 |
| --- | --- |
| **Preparado** | ✅ Código, contrato 1.1.0, seed de ejemplos y documentación en `develop` (`36924e4`). La regresión, `validate_contract.py`, el cotejo del contrato y dos ensayos UAT pasan. |
| **Integrado** | ✅ en `develop`: todos los PR de la lista final están fusionados. ❌ en `main`: todavía tiene solo el commit inicial (`1b9e0fe`). |
| **Aceptado** | ⏳ Pendiente. Los ensayos UAT son evidencia del equipo, no la aceptación. Falta que Dona y Frontend revisen y den su visto bueno. |
| **Publicado** | ❌ No hay tag `knowledge/v1.0.0`, GitHub Release ni imagen en GHCR. |

Checklist para publicar. Se hace sobre `main` y solo cuando Dona lo autorice:

- [ ] Dona autoriza la entrega y la integración de `develop` en `main`.
- [ ] Se repiten la regresión y `validate_contract.py` sobre el commit de `main` que se va a etiquetar.
- [ ] Tag anotado `knowledge/v1.0.0` sobre ese commit de `main`.
- [ ] GitHub Release `knowledge/v1.0.0`, con este documento como notas.
- [ ] Imagen `ghcr.io/help-chair/hc-knowledge` publicada desde Jenkins, con SHA y digest registrados en el [runbook](operation-runbook.md).
- [ ] Despliegue en testing con Accesos real y el job de seed cargando `kb_ejemplos`.
- [ ] Se cierra #270.

## Qué entrega

**Artículos.**
- Alta siempre en borrador (201 + `Location`), listado paginado con filtros `q`, `categoria` y `estado`, detalle y PATCH solo sobre borradores.
- Editar un publicado o un archivado responde 409.
- El autor sale del token y no se puede cambiar.
- Hay categorías activas para clasificar los artículos.

**Flujo editorial** (#261):
- `POST …/publicar/` publica un borrador. Exige una categoría activa.
- `POST …/archivar/` archiva un borrador o un publicado.
- Ambas acciones son atómicas, con fecha del servidor, y repetirlas responde 200 sin escribir.
- Un archivado no se puede publicar: 409 `transicion_no_permitida`.

**Búsqueda y soluciones** (#262):
- Búsqueda de texto en PostgreSQL con configuración `spanish`. El título pesa más que el contenido y hay índice GIN.
- `GET /soluciones/` devuelve solo artículos publicados a los que el usuario tiene acceso.

**Uso y valoración** (#263, #264):
- `POST …/usos/` registra el uso con un `interaccion_id` del cliente:
  - 201 si es nuevo;
  - 200 si se repite, sin escribir;
  - 409 si la misma interacción ya se usó para otro artículo.
- `PUT …/usos/{interaccion_id}/valoracion/` guarda una valoración útil o no útil por uso, y la última reemplaza a la anterior. Solo se valora un uso propio de un artículo publicado.

**Métricas** (#266, contrato 1.1.0):
- `GET /metricas/resumen/` y `GET /metricas/articulos/` devuelven usos, valoraciones, útiles, no útiles y porcentaje útil.
- El rango `desde`/`hasta` es obligatorio, en días UTC, con un máximo de 366 días.
- Solo cuentan artículos visibles y la respuesta nunca trae identidades ni fechas individuales.

**Datos de ejemplo** (#556, #557): `kb_ejemplos.json`, con 6 categorías y 16 artículos: 14 publicados (11 para toda la empresa), un borrador y un archivado. Lo cargan `make seed CONFIRM_DEMO=1`, `make demo-seed` y el job de seed de Helm.

## Seguridad

- **Tokens:** JWT RS256 de Accesos verificado con el JWKS del stack: emisor, tiempos, `sub` y empresa (`EMPRESA_ID`). Si el JWKS no está disponible, responde 503 y nunca abre el acceso.
- **Autorización por permisos firmados** (#479, #537), según la [matriz normativa](../../../contracts/knowledge/authorization.md):

  | Quién | Permisos | Qué ve o hace |
  | --- | --- | --- |
  | Lector | `tickets:ver` | Publicados de audiencia empresa |
  | Soporte | ver + atender | Además, publicados de soporte y sus propios borradores |
  | Alcance senior | ver + atender + resolver | Todos los estados y audiencias |
  | Editorial | atender + escalar + resolver | Publicar, archivar y cambiar audiencia |
  | Métricas | ver + atender + resolver | Consultar las métricas |

- **Visibilidad:** se aplica antes de contar, paginar, buscar o agregar. Un artículo no visible responde 404, no 403.
- **Datos y secretos:** uso y valoración son siempre del propio actor, ni siquiera un administrador valora usos ajenos. Las respuestas y los logs no exponen credenciales ni datos de otro actor.

## Integración

| Con | Cómo | Estado |
| --- | --- | --- |
| Accesos | JWKS y catálogo de permisos con `tickets:resolver` (PR #527) | Probado con Accesos real en el UAT |
| Problems | Problems consulta `GET /articulos/{id}/` con el Bearer del usuario para validar `articulo_kb_id` | Probado con Problems real (#526 y UAT) |
| Frontend | Búsqueda, detalle, uso, valoración, edición y métricas (#380, #482 y `contracts/knowledge/frontend-integration.md`) | Fuera del alcance de este UAT |

## Contrato

`contracts/knowledge/openapi.yaml` **1.1.0**: 11 operaciones de negocio y dos de salud. La 1.1.0
(#266) añade el tag `metricas` y dos operaciones, y no cambia las de 1.0.0. La versión del contrato no
es la del servicio: `knowledge/v1.0.0` entrega el contrato 1.1.0.

Cotejo del 7 dic 2026 contra el esquema runtime (`scripts/export_schema.py`): las 11 operaciones coinciden
en ruta, método, `operationId` y parámetros. Las diferencias encontradas están en "Limitaciones conocidas"
(puntos 1 a 3). Las rutas de salud no aparecen en la exportación porque son vistas Django fuera de DRF.

## Despliegue

- **Migraciones:** `articles` 0001–0005. La 0003 crea el índice GIN, la 0004 los usos y la 0005 las valoraciones.
- **Variables:** `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS`, `JWKS_URL`, `JWT_ISSUER` y `EMPRESA_ID` (ver `.env.example`).
- **Helm** `platform/deploy/helm/stack/services/knowledge.yaml` (`externalRuntimeSecret: true`). El job de seed carga `kb_ejemplos` solo en dev y testing.
- **Operación:** [operation-runbook.md](operation-runbook.md).

## Cómo se valida

Regresión del 7 dic 2026 sobre `develop` `36924e4`, con PostgreSQL 16 del compose del servicio (puerto 5446):

| Comprobación | Resultado |
| --- | --- |
| `ruff check .` | All checks passed! |
| `ruff format --check .` | 91 files already formatted |
| `pytest` en Linux (`python3.12-bookworm-slim`, como CI), con schemathesis | **757 passed**, cobertura **95,17 %** (mínimo 60 %) |
| `pytest` en Windows | 757 passed, cobertura 95,17 % |
| `openapi_spec_validator contracts/knowledge/openapi.yaml` | OK |
| `contracts/knowledge/scripts/validate_contract.py --repo ../..` | `PASS OpenAPI 3.0.3; operations=13; examples=88; negative_cases=82; fixture_articles=4` |
| UAT con Accesos, Problems y Knowledge reales | 51/51 casos de los dos ensayos ([uat-v1.0.0.md](../../problems/docs/uat-v1.0.0.md)) |

Para repetirlo: `make lint` y `make test` en `services/knowledge`, y en `contracts/knowledge`
`python -m openapi_spec_validator openapi.yaml` y `python scripts/validate_contract.py --repo ../..`.

## Limitaciones conocidas

Las tres primeras son diferencias entre el contrato y el código. Se documentan aquí y el contrato no se toca en este PR.

1. **Archivar puede responder 409 y el contrato no lo lista.**
   - El código devuelve 409 `conflicto_editorial` en `archivarArticulo` si el artículo no pasa las validaciones del modelo al archivar, y el esquema runtime lo declara.
   - En el flujo normal no ocurre: el UAT y las pruebas archivan sin conflicto.
2. **Algunos textos de permisos del OpenAPI están desactualizados.**
   - La descripción de las métricas dice "N2/admin con tickets:ver y tickets:atender", pero la matriz normativa vigente (`authorization.md`, #537) y el código exigen además `tickets:resolver`.
   - La descripción general (línea 201) habla de "tickets:atender y tickets:escalar".
   - Lo que vale es `authorization.md`.
3. **Las marcas de estado del OpenAPI son históricas.** `x-implementation-status: implementada-acceso-denegado-sin-matriz` sigue en las 11 operaciones aunque la matriz ya está activa. `validate_contract.py` exige ese valor y el propio contrato aclara que no describe el estado operativo.
4. **El esquema de lectura de artículos no se compara campo por campo.** El contrato define `Articulo` como `oneOf` (borrador, publicado, archivado) y el runtime como un solo esquema con los mismos campos. Las pruebas de contrato con schemathesis validan las respuestas reales contra el `oneOf`.
5. **No hay imagen publicada ni despliegue en testing verificado.** Ver el runbook.
6. **El 403 tiene un código distinto en cada servicio:** Knowledge usa `no_permitido` y Problems `sin_permiso`. Frontend debe aceptar los dos.
7. **El UAT fue solo por HTTP**, sin navegador.

## PRs principales

| Área | PR |
| --- | --- |
| Esquema, contrato y cimientos | #228, #229, #230, #242, #283 |
| Artículos y flujo editorial | #296, #369, #396, #397 |
| Búsqueda | #309, #398, #404 |
| Uso y valoración | #383, #399, #400, #402, #410, #412 |
| Métricas | #454, #528, #544 |
| Identidad y autorización | #287, #294, #297, #301, #315, #366, #477, #479, #537, #538 |
| Contrato v1, calidad e integración | #317, #378, #379, #407, #409, #515, #543 |
| Operación y datos de ejemplo | #555, #556, #557 |
