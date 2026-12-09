# Publicación por componente — #88

Los Jenkinsfile de los seis backends y del frontend encadenan lint, pruebas,
construcción y publicación. La aceptación operativa de
[#88](https://github.com/help-chair/help-chair/issues/88) exige evidencia de los
siete componentes; disponer de scripts o pruebas offline no la acredita.

Para completar los datos del entorno y registrar los resultados, usar
[la plantilla de puesta en marcha](publication-setup.template.md). No contiene
secretos ni exige editar los Jenkinsfiles para introducir credenciales.

Desde la raíz del checkout, el agente Linux ejecuta:

```bash
python3 platform/templates/ci/checks.py knowledge lint
python3 platform/templates/ci/checks.py knowledge test
python3 platform/templates/ci/revisions.py knowledge
python3 platform/templates/ci/publish.py knowledge build
python3 platform/templates/ci/publish.py knowledge push
```

Se sustituye `knowledge` por `events`, `access`, `requests`, `incidents`,
`problems` o `frontend`. Los comandos build/push repiten la validación de revisión.
Revisar también [checks](README-checks.md) y [revisiones](README-revisions.md).

## Política de revisión y credenciales

| Revisión | Lint / pruebas | Build / push | Etiquetas de imagen |
|---|---|---|---|
| PR, incluso si tiene variables de rama/tag | Sí, según filtro del componente | Omitidos | Ninguna |
| Rama de trabajo o `main` sin tag | Sí, según filtro | Omitidos | Ninguna |
| `develop` sin PR | Sí, según filtro | Tras superar lint y pruebas | SHA completo del checkout |
| `<componente>/vX.Y.Z` sobre commit alcanzable desde `origin/main` | Sí | Solo el componente correspondiente, tras superar checks | SHA completo y `X.Y.Z` |
| Tag ajeno, inválido, prerelease o metadata | Según filtro | Omitidos | Ninguna |

El destino es `ghcr.io/help-chair/hc-<componente>`; no se publica `latest`.
La comprobación usa HEAD real, no un SHA recibido como argumento. Para tags,
el checkout debe incluir la referencia del tag y `origin/main`; no hay fallback
si faltan o no concuerdan. Los filtros incluyen los helpers compartidos; el
primer build y `FORCE_CI` permiten ejecutar sin changelog previo.

Jenkins vincula `ghcr-push` como credencial username/password exclusivamente en
la etapa de publicación: nombres `GHCR_USER` y `GHCR_TOKEN`, sin valores en
documentación. No imprimir entorno, DSN, salida cruda de autenticación ni
guardar credenciales como artefactos. El publicador recibe el token por entorno
y lo entrega a login mediante stdin, con configuración de autenticación privada
temporal; el build no recibe estas variables. Eliminar esa configuración al
terminar también ante error. No crear ni cargar `.env` para ejecutar estos pasos.

Los guards del Jenkinsfile y del helper son decisiones de ejecución, no una
barrera frente a código modificable de un PR. Antes de habilitar credenciales,
Plataforma debe aislar los agentes de PR de los agentes confiables de publicación
y restringir acceso a credenciales mediante la configuración del servidor.
No compartir HOME, authfiles, cachés privadas o daemon privilegiado entre ambos.
La configuración JCasC existente mantiene credenciales globales: esta contribución
no acredita que dicho aislamiento esté aplicado en un Jenkins real.

## Configuración Jenkins

[casc.yaml](../../deploy/jenkins/casc.yaml) habilita `gitHubTagDiscovery {}`,
símbolo documentado por el
[plugin GitHub Branch Source](https://javadoc.jenkins.io/plugin/github-branch-source/org/jenkinsci/plugins/github_branch_source/TagDiscoveryTrait.DescriptorImpl.html).
El [listado de plugins](../../deploy/jenkins/plugins.txt) incluye
`basic-branch-build-strategies`: descubrir tags por sí solo no los ejecuta, porque
[Branch API excluye tags por defecto](https://plugins.jenkins.io/basic-branch-build-strategies/).
Se declaran estrategias para ramas, PR y tags, sin filtro de antigüedad de tags;
agregar solo la estrategia de tags desactivaría los builds predeterminados de
ramas/PR. La sintaxis sigue el
[ejemplo oficial JCasC](https://github.com/jenkinsci/configuration-as-code-plugin/blob/master/demos/jobs/gitea.yaml).

Plataforma debe construir/aplicar la imagen Jenkins con esos plugins y verificar
en su API Viewer la DSL generada y el resultado del escaneo. Se descubrirán tags
en los siete jobs; el guard selecciona únicamente el componente propio. El
primer escaneo también puede ejecutar tags históricos. Este cambio no aplica
JCasC, instala plugins ni inicia jobs por sí mismo.

Requiere agente Linux con Git, Python 3.12, uv, Make, Node/npm para frontend y
motor OCI operativo (Podman o Docker), red hacia dependencias/GHCR y espacio
aislado para PostgreSQL efímero. La presencia de herramientas en WSL no acredita
su disponibilidad en el agente Jenkins. Events debe verificar su requisito de
TimescaleDB: el helper selecciona una imagen con la extensión, fijada por digest.

## Evidencia necesaria antes de declarar la entrega completada

Conservar enlaces a builds y artefactos reducidos, sin secretos. Repetir la
matriz para `events`, `access`, `requests`, `incidents`, `problems`, `knowledge`
y `frontend`; registrar SHA, resultado por etapa y digest consultable en GHCR.

- [ ] Jenkins acepta los siete Jenkinsfile y aplica JCasC sin error; plugins y
  versiones instaladas registrados, jobs/ramas/PR/tags realmente descubiertos.
- [ ] PR real: lint y pruebas ejecutados; build/push omitidos y sin credencial
  GHCR accesible al agente de PR por política del servidor.
- [ ] `develop`: lint y pruebas correctos, cobertura numérica archivada,
  imagen construida y push confirmado; digest remoto corresponde al SHA.
- [ ] Tag propio SemVer sobre `main`: publicación SHA + SemVer con el mismo
  digest; tag ajeno/incorrecto y commit fuera de `main` no publican.
- [ ] Fallo controlado de lint y fallo controlado de pruebas detienen las
  etapas posteriores; suite sin reporte de cobertura falla.
- [ ] No existe publicación `latest` por este pipeline; no quedan authfiles o
  recursos privados de la ejecución ni secretos en logs/artefactos/imágenes.

Los cuatro criterios de #88 (siete pipelines, política PR/develop/tags,
fallo/cobertura, ausencia de latest) se evalúan con esta matriz. No marcar
la issue como resuelta ni cerrar por disponer solamente de la implementación.

## Acceso observado en esta revisión

El 1-dic-2026 se consultaron sin autenticación `/login`, `/api/json` y
`/pluginManager/api/json?depth=0` en `http://localhost:8090`, URL del
[runbook](../../../docs/runbooks/jenkins.md). Las tres conexiones resultaron
inaccesibles desde este proceso. No había nombres de variables de entorno
relacionados con Jenkins, GHCR, `GITHUB_TOKEN` o `CI_CONTAINER`. No se leyeron
archivos `.env`, valores de secretos, credenciales ni consolas privadas.

Esto no prueba que Jenkins esté apagado o que falten credenciales en otro host.
Impide acreditar desde esta sesión la validación real del servidor, ejecuciones
CI y pushes GHCR. Para completar la matriz hace falta un endpoint accesible,
acceso autorizado y agentes/credenciales habilitados con la separación descrita.
La evidencia histórica de otras issues no sustituye estas ejecuciones de #88.

## Validación local del ajuste integral

La versión candidata `966f7f6` se ejecutó en Jenkins 2.580.2 con los siete
Jenkinsfiles originales y un agente nativo WSL de un ejecutor. El controlador
tenía cero ejecutores. No había credencial GHCR en el entorno de las pruebas.
Los jobs usaron un perfil de PR controlado localmente: no representan un PR
activo de GitHub ni una release. Todos omitieron Build/Push por su condición,
después de superar lint y pruebas, y archivaron cobertura reducida:

| Componente | Pruebas correctas | Cobertura en Jenkins |
|---|---:|---:|
| events | 553 | 92.80 % |
| access | 169 | 92.74 % |
| requests | 65 | 92.46 % |
| incidents | 36 | 98.08 % |
| problems | 849 | 96.44 % |
| knowledge | 544 | 94.17 % |
| frontend | 238 | 95.63 % |

Events conserva cuatro skips y once casos excluidos por su configuración
existente; no se añadieron exclusiones para conseguir el resultado.
Knowledge tuvo un 401 en la primera suite ejecutada fuera de Jenkins, antes
de mutar la empresa en la prueba de propiedad. No volvió a reproducirse en la
segunda suite completa ni en Jenkins; la corrección de formato no se presenta
como solución de ese fallo intermitente.

Los ajustes de prueba conservan las aserciones: las peticiones WSGI de Accesos
usan transacciones reales entre ejemplos; los hilos de concurrencia de Problems
usan la identidad sintética ya definida por sus fixtures, sin habilitar
permisos de producción; las referencias externas de espacios se prueban como
texto literal, de acuerdo con el contrato vigente, sin añadir un trim nuevo.

Dos clones privados adicionales introdujeron fallos controlados, sin cambiar
los Jenkinsfiles: el error de sintaxis falló en Lint y omitió Test/Build/Push;
la prueba que lanza AssertionError pasó Lint, produjo exactamente una prueba
fallida y 36 correctas, archivó cobertura 98.08 % y omitió Build/Push. Los
primeros intentos del arnés que no alcanzaron la etapa prevista se descartaron
y no se cuentan como evidencia. Controladores, agentes y credenciales efímeras
se retiraron al terminar.

La imagen frontend se construyó con Podman tras calificar sus imágenes base
con el registro completo. Las rutas `/`, `/health/live`, `/health/ready` y
`/config.json` respondieron 200 y el proceso ejecutó con UID 101. Esa imagen
solo se construyó localmente; no se publicó en GHCR durante el ensayo.

La ruta GitHub Actions ahora prepara siete componentes con checks previos y
permite `validate_only=true` para validar una rama sin autenticar/publicar.
La publicación SHA solo se admite desde `develop`. Esto no sustituye las
comprobaciones de tags propios sobre `main` del pipeline Jenkins.

Persisten pendientes de evidencia remota: integración del ajuste, ejecución
del PR/develop reales y publicación autenticada SHA/SemVer de los siete
componentes. No crear tags artificiales ni alterar `origin/main` para satisfacer
la política de revisiones: esa rama debe contener realmente el código liberado.
`casc.yaml` se conservó intacto y no se aplicó como configuración del servidor
durante el ensayo; sus jobs se tomaron como referencia.
