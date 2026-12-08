# UAT v1.0.0 — Problems + Base de Conocimiento (#270)

Guion de aceptación del recorrido completo de Problems y KB para `problems/v1.0.0` y
`knowledge/v1.0.0`. Incluye dos ensayos ejecutados con datos sintéticos y la tabla de
trazabilidad requisito → issue → PR → prueba/evidencia. Las notas de entrega están en
[RELEASE de Problems](RELEASE-v1.0.0.md) y [RELEASE de Knowledge](../../knowledge/docs/RELEASE-v1.0.0.md).

Estos ensayos son **evidencia del equipo**, no la aceptación. La aceptación la da Dona
con los consumidores.

## 1. Entorno

| Elemento | Valor |
| --- | --- |
| Fecha | 7 dic 2026, 21:00 hora local (8 dic UTC) |
| Commit | `develop` `36924e4` |
| Stack | `platform/deploy/local/compose.yaml` con un proyecto aislado (`-p hc-uat-270`): Accesos, Problems y Knowledge, cada uno con su PostgreSQL 16. Las BD no se publican en el host; las API quedan en `127.0.0.1:8002`, `8005` y `8006` |
| Override local (no versionado) | Etiquetas de imagen propias, sin puertos de BD y `KB_BASE_URL: http://knowledge:8006` para Problems, porque el compose compartido no lo pasa |
| Configuración | `.env` sintético de un solo uso con claves aleatorias. JWKS de Accesos del proyecto, `JWT_ISSUER=help-chair-access` y `EMPRESA_ID=empresa-demo`. Se borró al terminar |
| Datos | Lo que ejecuta `make seed CONFIRM_DEMO=1` en cada servicio: `seed_demo --confirm-demo` en Problems (un problema, un vínculo y un error conocido) y `loaddata kb_ejemplos` en Knowledge (6 categorías y 16 artículos). En Accesos, `manage.py seed` (roles) |
| Usuarios | Cinco usuarios sintéticos creados con `manage.py shell` en Accesos: `usuario_final`, `agente_n1`, dos `agente_n2` (N2-A y N2-B) y `administrador`. Login real (`POST /api/access/v1/login`) y JWT RS256 reales. Las contraseñas eran aleatorias, vivieron solo en memoria y no se muestran |
| Limpieza | `docker compose -p hc-uat-270 … down -v`, imágenes `hc-uat-270/*:local` borradas y `.env` sintético borrado. El stack `help-chair` del equipo no se tocó |

Permisos que traía el JWT de cada usuario después del login:

| Usuario | Permisos |
| --- | --- |
| usuario_final | `tickets:ver` |
| agente_n1 | `tickets:ver`, `tickets:atender`, `tickets:escalar` |
| agente_n2 (A y B) | `tickets:ver`, `tickets:atender`, `tickets:escalar`, `tickets:resolver` |
| administrador | los cuatro de N2, más `empresa:configurar` y `usuarios:administrar` |

Artículos de `kb_ejemplos` que se usan:

| Clave | UUID | Estado y audiencia |
| --- | --- | --- |
| KB-WIFI | `10900000-0000-4000-8000-000000000002` | publicado, empresa ("No tengo Wi-Fi en el edificio") |
| KB-SOPORTE | `20900000-0000-4000-8000-000000000012` | publicado, soporte ("Reiniciar el punto de acceso Wi-Fi de un piso") |
| KB-BORRADOR | `10900000-0000-4000-8000-000000000001` | borrador, soporte |
| KB-ARCHIVADO | `10900000-0000-4000-8000-000000000004` | archivado, soporte |

## 2. Guion

Cada paso indica rol, acción y resultado esperado. Las rutas son relativas a `/api/problems/v1/`
(P) y `/api/knowledge/v1/` (K).

| # | Área | Rol | Acción | Esperado |
| --- | --- | --- | --- | --- |
| G1 | Registrar problema | N2 | `POST P problemas/` con título, descripción, prioridad y `asignado_a_id` propio | 201, `estado=registrado` |
| G2 | Vincular incidentes | N2 | `POST P problemas/{id}/incidentes/` dos veces con IDs distintos; repetir uno | 201, 201; repetido 409 `incidente_ya_vinculado` |
| G3 | Transiciones | N2 responsable | `registrado → en_analisis → causa_identificada → error_conocido → resuelto → cerrado` | 200 en cada paso. Sin causa raíz → 400. Saltos no permitidos y reabrir un cerrado → 409 |
| G4 | Error conocido con KB | N2 responsable | `POST P errores-conocidos/` con `articulo_kb_id` de un borrador y luego de un publicado | 400 "no está publicado"; 201 con el UUID en minúsculas |
| G5 | Búsqueda | Usuario final | `GET K soluciones/?q=wifi` | 200; solo publicados de audiencia empresa |
| G6 | Uso | Usuario final | `POST K articulos/{id}/usos/`; repetir la misma interacción | 201; 200 sin duplicar |
| G7 | Valoración | Usuario final | `PUT K articulos/{id}/usos/{interaccion}/valoracion/` no útil, luego útil | 201; 200 con la valoración cambiada |
| G8 | Métricas KB | N2 / admin | `GET K metricas/resumen/` y `metricas/articulos/` con `desde`/`hasta` | 200 con los conteos del uso y la valoración de G6–G7 |
| G9 | Permisos por rol | Todos | Matriz de [authorization.md](../../../contracts/knowledge/authorization.md): sin token, usuario final, N1, N2 no responsable, N2 responsable y administrador | 401 / 403 / 404 según la matriz, sin cambios en los datos |

## 3. Ensayo 1 — recorrido completo (G1–G8)

Corrida `030003`, 23 casos, **23 OK**. Los IDs son de datos sintéticos.

| Caso | Paso | Esperado | Obtenido | Resultado |
|---|---|---|---|---|
| E1.1 | N2-A registra un problema y se lo asigna | 201 | 201; id=1100002, estado=registrado, origen=manual | OK |
| E1.2 | Vincula el incidente UAT270-INC-030003-1 | 201 | 201 | OK |
| E1.3 | Vincula el incidente UAT270-INC-030003-2 | 201 | 201 | OK |
| E1.4 | Repite el vínculo del primer incidente | 409 | 409 `incidente_ya_vinculado` | OK |
| E1.5 | Consulta los incidentes vinculados | 200 | 200; vinculados=2 | OK |
| E1.6 | registrado → en_analisis | 200 | 200 | OK |
| E1.7 | en_analisis → causa_identificada sin causa raíz | 400 | 400 `datos_invalidos` | OK |
| E1.8 | en_analisis → causa_identificada con causa raíz | 200 | 200 | OK |
| E1.9 | causa_identificada → error_conocido | 200 | 200 | OK |
| E1.10 | error_conocido → cerrado (no permitido) | 409 | 409 `transicion_invalida` | OK |
| E1.11 | Error conocido con KB-BORRADOR | 400 | 400 `datos_invalidos`; "El artículo de KB no está publicado." | OK |
| E1.12 | Error conocido con KB-SOPORTE (UUID en mayúsculas) | 201 | 201; id=1100002, articulo_kb_id=20900000-0000-4000-8000-000000000012 | OK |
| E1.13 | Busca el error conocido por texto (`q=piso`) | 200 | 200; resultados=1 | OK |
| E1.14 | Usuario final busca soluciones con «wifi» | 200 | 200; resultados=1, incluye KB-WIFI, no incluye KB-SOPORTE | OK |
| E1.15 | Registra el uso de KB-WIFI | 201 | 201; interaccion_id=51c24592-3465-4efe-83d9-067a140da835 | OK |
| E1.16 | Reintenta el mismo uso | 200 | 200 | OK |
| E1.17 | Valora el uso como no útil | 201 | 201 | OK |
| E1.18 | Cambia la valoración a útil | 200 | 200; util=true | OK |
| E1.19 | N2-A consulta el resumen de métricas del día | 200 | 200; usos=1, valoraciones=1, utiles=1, porcentaje_util=100.0 | OK |
| E1.20 | N2-A consulta métricas por artículo | 200 | 200; KB-WIFI: usos=1, utiles=1, no_utiles=0 | OK |
| E1.21 | error_conocido → resuelto | 200 | 200; `resuelto_en` presente | OK |
| E1.22 | resuelto → cerrado | 200 | 200 | OK |
| E1.23 | Reabrir un cerrado (no permitido) | 409 | 409 `transicion_invalida` | OK |

E1.19 y E1.20 confirman la regla de #266: la valoración vigente es la última (útil), no se duplica y
cuenta en el día del uso.

## 4. Ensayo 2 — permisos por rol (G9)

Misma corrida, 28 casos, **28 OK**.

| Caso | Paso | Esperado | Obtenido | Resultado |
|---|---|---|---|---|
| E2.0 | Preparación: N2-A registra un problema propio | 201 | 201; id=1100003 | OK |
| E2.1 | Sin token: listar problemas | 401 | 401 `no_autenticado` | OK |
| E2.2 | Sin token: listar artículos | 401 | 401 `no_autenticado` | OK |
| E2.3 | Usuario final: listar problemas | 403 | 403 `sin_permiso` | OK |
| E2.4 | Usuario final: listar artículos | 200 | 200; count=11, estados=[publicado], audiencias=[empresa] | OK |
| E2.5 | Usuario final: abrir KB-SOPORTE | 404 | 404 `no_encontrado` | OK |
| E2.6 | Usuario final: métricas | 403 | 403 `no_permitido` | OK |
| E2.7 | Usuario final: crear artículo | 403 | 403 `no_permitido` | OK |
| E2.8 | Usuario final: registrar uso de KB-BORRADOR | 404 | 404 `no_encontrado` | OK |
| E2.9 | N1: listar problemas | 200 | 200 | OK |
| E2.10 | N1: registrar problema (`tickets:escalar`) | 201 | 201; estado=registrado, sin responsable | OK |
| E2.11 | N1: editar el problema de N2-A (sin `tickets:resolver`) | 403 | 403 `sin_permiso` | OK |
| E2.12 | N1: cambiar estado | 403 | 403 `sin_permiso` | OK |
| E2.13 | N1: abrir KB-SOPORTE | 200 | 200 | OK |
| E2.14 | N1: crear borrador | 201 | 201; id=2c989ba5-9c06-4e4a-b72a-abdb700283ac, borrador, soporte | OK |
| E2.15 | N1: publicar su borrador | 403 | 403 `no_permitido` | OK |
| E2.16 | N1: métricas | 403 | 403 `no_permitido` | OK |
| E2.17 | N2-B: editar el problema asignado a N2-A | 403 | 403 `sin_permiso` | OK |
| E2.18 | N2-B: crear error conocido en el problema de N2-A | 403 | 403 `sin_permiso` | OK |
| E2.19 | N2-B: leer el borrador de N1 (alcance senior) | 200 | 200 | OK |
| E2.20 | N2-B: publicar el borrador de N1 | 200 | 200; estado=publicado | OK |
| E2.21 | N2-B: métricas por artículo | 200 | 200 | OK |
| E2.22 | N2-B: métricas sin `hasta` | 400 | 400 `datos_invalidos` | OK |
| E2.23 | N2-A: editar su problema | 200 | 200 | OK |
| E2.24 | Administrador: reasignar el problema a N2-B | 200 | 200 | OK |
| E2.25 | N2-A: editar después de perder la asignación | 403 | 403 `sin_permiso` | OK |
| E2.26 | Administrador: métricas | 200 | 200 | OK |
| E2.27 | Administrador: publicar KB-ARCHIVADO | 409 | 409 `transicion_no_permitida` | OK |

## 5. No ejecutado

| Parte | Motivo |
| --- | --- |
| Recorrido en navegador (Frontend) | Este UAT es HTTP contra las API. La prueba de navegador de Problems y KB es de Frontend (#482, #539) y no se repitió |
| Incidentes reales de Incidencias y `incident.observed` por NATS | Los IDs de incidente son sintéticos (el vínculo no tiene FK). La recepción por JetStream y `run_recurrence` se ensayaron en #555 y no se repitieron aquí |
| Knowledge caído mientras se guarda un error conocido (503) | No se repitió; está registrado en #526 (`kb-reference-validation.md`, caso B9) |
| Despliegue en testing (Kubernetes, Gateway, GHCR) | No hay imagen publicada ni despliegue verificado (runbooks de #269) |

## 6. Trazabilidad

Requisito → issue → PR → prueba o evidencia. El estado de cada issue es el de GitHub al 7 dic 2026.
Las pruebas son de `services/problems/tests/` (P) o `services/knowledge/tests/` (K), y E1.x / E2.x
son los casos de este UAT.

| Requisito | Issue | PR | Prueba / evidencia |
| --- | --- | --- | --- |
| Esquema de BD de Problemas y errores conocidos | #13 (cerrado) | #166 | P `test_models.py` |
| OpenAPI v0 de Problemas | #39 (cerrado) | #182 | `contracts/problems/openapi.yaml` (hoy 1.1.0), P `test_contract.py` |
| Cimientos y contrato mínimo de Problems | #110 (cerrado) | #231, #242 | P `test_runtime.py`, `test_health.py`, `test_static_settings.py` |
| Cimientos y contrato mínimo de KB | #111 (cerrado) | #228, #229, #242 | K `test_runtime.py`, `test_health.py`, `test_static_settings.py` |
| Esquema de BD de la KB | #132 (cerrado) | #228 | K `test_article_models.py` |
| OpenAPI v0 de la KB | #134 (cerrado) | #230 | `contracts/knowledge/openapi.yaml` (hoy 1.1.0), `validate_contract.py` |
| Contrato de mensajes con Incidencias | #36 (cerrado) | #284, #535 | `contracts/messages/incidents-problems/`, P `test_recurrence_validation.py` |
| Detección de patrones de incidentes repetidos | #38 (**abierto**) | #295, #298, #302, #310, #370, #390, #391, #540 | P `test_recurrence_ingestion.py`, `test_recurrence_detection.py`, `test_observation_consumer.py`, `test_recurrence_scheduler.py`; ensayo de #555. Falta acordar la política N/T |
| Registro de problemas desde incidentes recurrentes | #41 (cerrado) | #389 | P `test_registration.py`, `test_episode_storage.py`, `test_incident_evidence_protection.py` |
| Identidad y permisos de Accesos en Problems y KB | #255 (cerrado) | #315, #381, #392, #477, #478, #479, #536, #537, #538 (y #527 en Accesos) | P `test_authorization_policy.py`, `test_identity_validation.py`, `test_jwks.py`; K `test_api_articles_access.py`; E2.1–E2.27 |
| CRUD de problemas | #256 (cerrado) | #286, #382 | P `test_api_problems.py`, `test_problem_string_inputs.py`, `test_problem_patch_concurrency.py`; E1.1, E2.10 |
| Transiciones con concurrencia segura | #257 (cerrado) | #286, #394, #395 | P `test_api_problem_state.py`, `test_transition_guards.py`; E1.6–E1.10, E1.21–E1.23 |
| Vínculo manual idempotente de incidentes | #258 (cerrado) | #288, #387, #388 | P `test_api_problem_incidents.py`, `test_incident_reference_inputs.py`; E1.2–E1.5 |
| API de errores conocidos | #259 (cerrado) | #292, #384 | P `test_api_known_errors.py`, `test_known_error_input_and_patch.py`; E1.11–E1.13 |
| Alta, listado, detalle y edición de borradores KB | #260 (cerrado) | #296 (cerró #274; ningún PR cita #260 directamente) | K `test_api_articles_create.py`, `test_api_articles_detail.py`, `test_api_articles_list.py`; E2.14 |
| Publicación y archivo de artículos | #261 (cerrado) | #369, #396, #397 | K `test_article_editorial.py`, `test_editorial_http.py`; E2.15, E2.20, E2.27 |
| Búsqueda PostgreSQL y soluciones | #262 (cerrado) | #309, #398 | K `test_article_search.py`, `test_search_http.py`, `test_search_index.py`; E1.14 |
| Uso de artículos con reintento idempotente | #263 (cerrado) | #383, #399, #400, #404 | K `test_article_usage_storage.py`, `test_usage_http.py`; E1.15–E1.16 |
| Valoración útil/no útil sin duplicados | #264 (cerrado) | #410, #412 | K `test_feedback_storage.py`, `test_feedback_http.py`; E1.17–E1.18 |
| Asociación de errores conocidos con artículos KB | #265 (cerrado) | #450, #519, #526 | P `test_known_error_kb_validation.py`, `test_knowledge_client.py`; [kb-reference-validation.md](kb-reference-validation.md); E1.11–E1.12 |
| Métricas agregadas de uso y valoración | #266 (cerrado) | #454, #528, #544 | K `test_usage_metrics.py`, `test_metrics_http.py`; E1.19–E1.20, E2.6, E2.16, E2.21, E2.22, E2.26 |
| Integración del módulo con APIs reales | #267 (cerrado) | #401, #407 | P y K `test_module_journeys.py` |
| Aislamiento, seguridad y carga | #268 (cerrado) | #515, #516, #543 | P y K `test_company_isolation_authorization.py`, `test_security_headers.py`, `tests/load/` |
| Operación con imágenes verificadas | #269 (cerrado) | #555 | P y K `docs/operation-runbook.md` (ensayos locales; GHCR y testing pendientes) |
| Aceptación y entrega versionada | #270 (abierto) | este PR | Este documento y los dos `RELEASE-v1.0.0.md` |
| API CRUD de problemas y cambio de estado | #271 (cerrado) | #286 | P `test_api_problems.py`, `test_api_problem_state.py` |
| API de vínculo con incidentes | #272 (cerrado) | #288 | P `test_api_problem_incidents.py` |
| API de errores conocidos | #273 (cerrado) | #292 | P `test_api_known_errors.py` |
| API CRUD de artículos | #274 (cerrado) | #296 | K `test_api_articles_*.py` |
| Búsqueda de texto completo y soluciones | #275 (cerrado) | #309, #398 | K `test_search_http.py` |
| Jenkinsfile de Problems y Knowledge | #276 (cerrado) | #317, #379 | `services/problems/Jenkinsfile`, `services/knowledge/Jenkinsfile` (este UAT no verificó una ejecución en Jenkins) |
| OpenAPI v1 y congelamiento | #277 (cerrado) | #409 (más #402 y #404) | Contratos 1.0.0; después 1.1.0 aditivos con #519 (Problems) y #528 (Knowledge). Cotejo del RELEASE |
| Pruebas de contrato con schemathesis | #278 (cerrado) | #378 | P y K `test_contract.py` |
| Integración de pantallas de Frontend en testing | #279 (es un PR de Frontend, no un issue; fusionado) | #279 | Fuera de este UAT |
| Cobertura ≥ 60 % en los dos servicios | #280 (cerrado) | #379 | `--cov-fail-under=60`; hoy 96,75 % (Problems) y 95,17 % (Knowledge) |
| Código en inglés según el estándar | #289 (cerrado) | #290 (no cita #289 directamente) | Suite completa de Problems (1131 pruebas) |

## 7. Cómo repetirlo

1. Levanta un proyecto aislado con solo `access`, `problems` y `knowledge`. Las BD vienen por dependencia.

   ```bash
   docker compose -p hc-uat-270 --env-file <env sintético> \
     -f platform/deploy/local/compose.yaml -f <override con KB_BASE_URL> \
     up -d --build --wait access problems knowledge
   ```

2. Siembra los datos, que es lo mismo que hace `make seed CONFIRM_DEMO=1` en cada servicio:

   ```bash
   docker compose -p hc-uat-270 … exec -T problems python manage.py seed_demo --confirm-demo
   docker compose -p hc-uat-270 … exec -T knowledge python manage.py loaddata kb_ejemplos
   ```

3. Crea los usuarios sintéticos en Accesos con `manage.py shell`, con contraseñas aleatorias que no se guardan. Inicia sesión con `POST /api/access/v1/login` y usa el campo `acceso` como Bearer.
4. Recorre las tablas 3 y 4. Anota solo códigos HTTP, códigos de error e IDs sintéticos.
5. Limpia **solo** ese proyecto: `docker compose -p hc-uat-270 … down -v`, borra sus imágenes y el `.env` sintético.
