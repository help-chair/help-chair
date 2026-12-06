# Recorridos integrados de Problems — #267

`tests/test_module_journeys.py` conecta rutas, autenticación, serializers,
transacciones y persistencia del servicio. Complementa las pruebas de cada
operación y las iniciales de #135; no vuelve a ejecutar sus suites completas.

## Preparación y ejecución

Usar Python 3.12, dependencias de `uv.lock` y una copia privada de las fuentes
versionadas. No copiar el `.env` operativo. Preparar allí un `.env` exclusivo
de ensayo según [dotenv.md](dotenv.md), o inyectar configuración efímera desde
un lanzador privado. `DATABASE_URL` debe apuntar a un PostgreSQL desechable y
exclusivo de Problems, con un rol autorizado a crear la base de pruebas.
`SECRET_KEY` y `ALLOWED_HOSTS` siguen siendo obligatorias; admitir `testserver`
en este último. No guardar ni imprimir sus valores. Los fixtures configuran la
identidad de ensayo sin contactar a Accesos.

Desde la carpeta de **esa copia** de `services/problems`:

```bash
uv sync --frozen
uv run --frozen pytest -o addopts= -q --tb=short tests/test_module_journeys.py
```

Se esperan **4 pruebas aprobadas**, sin skips y con PostgreSQL. `-o addopts=`
selecciona QA crítica sin medición de cobertura global; no modifica `make test`
ni su umbral. No usar `--reuse-db`. Pytest aplica migraciones y revierte los datos
de cada prueba; la retirada del servidor y sus volúmenes corresponde al lanzador.
Este debe registrar `finally` o `trap` **antes** de iniciar recursos: ante éxito,
error o interrupción retirar solo su contenedor, sus volúmenes y su directorio
privado; no usar limpieza global de Podman ni borrar bases operativas. Si no se
confirma la retirada, registrarla como pendiente sin afirmar limpieza completada.

## Aserciones del recorrido

| Recorrido | Resultado esperado |
|---|---|
| Sin identidad / JWT válido sin matriz acordada | 401 / 403; no crea filas, incluso con rol administrador |
| Alta → detalle → edición → listado | 201/200; título e ID coinciden entre HTTP y PostgreSQL |
| Vincular referencia literal y repetir | 201/409; conserva espacios, acento y signo `+`, una sola fila |
| Desvincular y repetir | 204/404; listado vacío |
| Análisis sin causa → causa documentada → error conocido | 400 antes de documentarla; después 200, alta/consulta/edición del error persistidas |
| Resolver → cerrar → intentar reabrir | 200/200/409; fecha de resolución conservada y detalle sin cambios tras rechazo |
| Observación local → detector → registro → consulta API | Dos incidentes, un problema/episodio y dos vínculos; reintentos sin duplicados |
| Eliminar vínculo de episodio / cerrar y reevaluar | 409; evidencia preservada, frontera de cierre persistida y sin recrear con incidentes antiguos |

## Evidencia y límites

La firma RS256 y validación JWT son reales, con RSA efímera generada en memoria;
solo la descarga JWKS está simulada, reutilizando el fixture `token` existente.
La política positiva, incluida la visibilidad de objetos, es **sintética y local
a fixtures**. La matriz de producción permanece cerrada y pendiente de acuerdo.

`APIClient` realiza HTTP **en proceso** contra el URLconf real, no TCP, gateway,
UI ni Accesos remoto. La ingesta invoca `ingest` con un mensaje sintético y un
contexto controlado: `origin=incidents` no acredita un productor real, transporte
JetStream, mTLS o ACL. N=2/T=1 son parámetros de este escenario, no configuración
operativa acordada. Solo consulta la BD de Problems; no importa código de KB ni
Incidencias. El [recorrido de KB](../../knowledge/docs/module-journeys.md) se
ejecuta por separado con su propia BD. Registrar commit, versiones, comandos,
conteos y fallos por issue, sin sumar evidencia histórica ni atribuir esta QA
local a Jenkins, testing o despliegue. #267 no queda completa por estas pruebas.
