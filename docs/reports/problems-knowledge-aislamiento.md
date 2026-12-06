# Aislamiento entre empresas y autorización — Problems y Knowledge (#268)

Parte de #268 a cargo del equipo 5 (aislamiento y autorización). La parte de carga y
seguridad la lleva otra persona del equipo y no está en este reporte. Las pruebas
verifican la matriz normativa de [`contracts/knowledge/authorization.md`](../../contracts/knowledge/authorization.md),
implementada en Knowledge por #479 y en Problems por #478; ambos ya están en `develop`.

Se entrega en dos PR: el de Knowledge (rama `test/knowledge/268-aislamiento-autorizacion`),
que incluye este reporte, y el de Problems (rama `test/problems/268-aislamiento-autorizacion`).

**Alcance:** solo pruebas y este reporte. No cambia código de la aplicación, contratos,
migraciones ni CI.

## Método

- JWT RS256 reales firmados con clave efímera y JWKS simulado, con las fixtures
  `signed_client` de cada servicio (`services/*/tests/conftest.py`). Para la empresa
  ajena, Problems firma con la misma clave y `kid` de su fixture, cambiando solo el claim
  `empresa`.
- PostgreSQL propio de cada servicio y datos sintéticos (factories).
- Cada denegación compara el contenido completo de las tablas antes y después.
- Rutas y roles recorridos con `@pytest.mark.parametrize`.

## Qué se probó (pruebas nuevas)

### Knowledge — `services/knowledge/tests/test_company_isolation_authorization.py`

| Criterio | Prueba |
| --- | --- |
| JWT válido de otra empresa → 401 con `WWW-Authenticate: Bearer` y `codigo: no_autenticado` en las 10 rutas de negocio (lista, detalle, crear, editar, publicar, archivar, búsqueda, soluciones, usos, valoración), sin mutación | `test_foreign_company_is_401_on_every_business_route_without_mutation` |
| Misma respuesta (código, cuerpo y cabecera) para ID existente e inexistente | `test_foreign_company_response_does_not_reveal_existence` |
| Ni query (`empresa=`), ni cabeceras (`X-Empresa`, `X-Company`, `Empresa`), ni cuerpo cambian la empresa | `test_query_or_header_cannot_select_the_stack_company`, `test_body_cannot_select_the_stack_company`, `test_stack_identity_keeps_its_company_despite_client_hints` |
| `usuario_final` (con o sin scopes extra) y lectores solo con `tickets:ver` ven únicamente publicados de audiencia empresa en búsqueda, soluciones y detalle; `count` y paginación no incluyen invisibles | `test_reader_scope_sees_only_published_company_articles_in_search_and_solutions` |
| Búsqueda de soporte cuenta después de la visibilidad (N1: 2, N2/admin: 6); soluciones solo publicados | `test_support_search_counts_after_visibility` |
| N1 no publica, no archiva ni cambia audiencia (alta o PATCH), sin mutación | `test_n1_cannot_publish_archive_or_change_audience_and_nothing_changes` |
| Admin registra usos y votos solo sobre interacciones propias: reutilizar un UUID ajeno crea su propio uso; votar el uso de otro actor → 404 sin mutación | `test_admin_uses_and_votes_only_on_its_own_interactions` |

### Problems — `services/problems/tests/test_company_isolation_authorization.py`

Este archivo llega en el PR de Problems (`test/problems/268-aislamiento-autorizacion`).

| Criterio | Prueba |
| --- | --- |
| Empresa ajena → 401 + `WWW-Authenticate: Bearer` en las 12 rutas (listar, crear, detalle, editar, estado, incidentes, vincular, desvincular y las cuatro de errores conocidos), sin mutación | `test_foreign_company_is_401_on_every_route_without_mutation` |
| Sin revelar existencia: misma respuesta para IDs existentes e inexistentes | `test_foreign_company_response_does_not_reveal_existence` |
| Query, cabeceras o cuerpo no seleccionan la empresa | `test_query_or_header_cannot_select_the_stack_company`, `test_body_cannot_select_the_stack_company` |
| `usuario_final` → 403 en las 12 rutas, también con scopes de soporte, sin mutación ni diferencia entre IDs existentes e inexistentes | `test_end_user_is_403_on_every_route_without_mutation`, `test_end_user_403_does_not_reveal_existence` |
| N1 crea solo en `registrado`, sin causa ni responsable (vacíos permitidos; `estado` del cuerpo no se aplica) | `test_n1_creates_only_registered_problems_without_cause_or_assignee` |
| N1 no edita, no cambia estado, no desvincula ni escribe errores conocidos | `test_n1_cannot_edit_change_state_unlink_or_write_known_errors` |
| N2 escribe solo problemas asignados a su `sub` (editar, estado, desvincular, crear/editar error conocido) | `test_n2_writes_only_problems_assigned_to_its_subject` |
| N2 no reasigna, no se libera ni toma un problema ya asignado a otra persona | `test_n2_cannot_reassign_or_release_its_own_problem`, `test_n2_cannot_take_a_problem_already_assigned_to_someone_else` |
| Admin sin `empresa:configurar` no asigna, reasigna ni libera (solo o mezclado con otros campos); con él sí | `test_admin_without_company_configure_cannot_assign`, `test_admin_with_company_configure_reassigns_and_edits_with_both_scopes` |

## Qué ya estaba cubierto (no se repite)

### Knowledge

| Caso | Archivo y prueba |
| --- | --- |
| Visibilidad por rol antes de contar y paginar en lista y detalle | `test_api_articles_access.py::test_role_visibility_before_count_and_pagination` |
| Conjunción rol + scopes en todas las operaciones | `test_api_articles_access.py::test_operation_role_and_scope_conjunction` |
| N1 edita solo su borrador y no cambia audiencia | `test_api_articles_access.py::test_n1_edits_only_own_draft_and_cannot_change_audience` |
| Empresa ajena → 401 en lista | `test_api_articles_access.py::test_identity_rejected_before_permission` |
| Empresa ajena → 401 en publicar/archivar sin mutación | `test_editorial_http.py::test_closed_without_policy_or_identity` |
| Empresa ajena → 401 en búsqueda y soluciones | `test_search_http.py::test_closed` |
| Empresa ajena → 401 en usos y valoración, sin consultas a la BD | `test_usage_http.py::test_closed`, `test_feedback_http.py::test_production_denied` |
| `empresa` en query o cuerpo de usos → 400 | `test_usage_http.py::test_invalid_input`, `test_invalid_resource_query_and_absent_table` |
| Valoración solo sobre uso propio, incluido admin | `test_feedback_http.py::test_ownership` |
| Visibilidad en búsqueda para `usuario_final` con `tickets:ver` | `test_search_http.py::test_rank_visibility_pages_filters` |
| 401 con `WWW-Authenticate: Bearer` para claims inválidos (incluida `empresa`), a nivel del validador | `test_identity_validation.py::test_invalid_claims` (`assert_rejected`) |

### Problems

| Caso | Archivo y prueba |
| --- | --- |
| Empresa ajena → 401 + `WWW-Authenticate` en la lista | `test_authentication_integration.py::test_invalid_bearer_is_401[foreign_company]` |
| `usuario_final` → 403 en listar y crear | `test_authorization_policy.py::test_read_and_register_follow_real_role_catalog` |
| N1 no envía causa, responsable ni origen distinto de manual | `test_authorization_policy.py::test_n1_cannot_claim_technical_authority_at_creation` |
| N2 toma un problema libre solo sin otros campos; admin con solo `empresa:configurar` reasigna pero no edita | `test_authorization_policy.py::test_responsibility_and_administrative_assignment_are_separate` |
| Errores conocidos según el problema padre; N1 solo vincula | `test_authorization_policy.py::test_known_errors_use_parent_owner_and_n1_only_adds_links` |
| Admin con asignación en el alta exige `empresa:configurar` | `test_authorization_policy.py::test_missing_scope_does_not_become_authority_from_role` |
| Dos N2 no toman el mismo problema | `test_authorization_policy.py::test_two_n2_cannot_take_the_same_problem` |

## Resultados

Ejecución local en Linux (`python3.12-bookworm-slim`, como CI) contra PostgreSQL propio de
cada servicio, el 6 de diciembre de 2026, sobre `develop` `1918880` más las pruebas de cada
rama.
`make lint` equivale a `ruff check .` + `ruff format --check .`; `make test`, a `pytest`.

| Servicio | Pruebas nuevas | `make lint` | `make test` | Cobertura |
| --- | --- | --- | --- | --- |
| Knowledge | 82 | sin errores, 84 archivos formateados | 682 passed (600 previas + 82) | 94.94 % |
| Problems | 127 | sin errores, 118 archivos formateados | 1078 passed (951 previas + 127) | 96.75 % |

Es evidencia local con datos sintéticos; no sustituye CI, Accesos real ni el entorno
de testing.

## Hallazgos

Ninguno: todas las pruebas nuevas pasan contra el código de `develop`. No hubo que marcar
ninguna con `xfail`.

## Pendiente

- Nada pendiente de #478: ya está en `develop` y la parte de Problems se probó completa.
- Fuera de este alcance: carga y seguridad de #268 (otra persona del equipo), y la
  verificación con Accesos real y en el entorno de testing, que esta evidencia local no
  sustituye.

Refs #268.
