# Presupuestos de recursos de #94

Herramienta offline de planificación. Requiere Python 3 y PyYAML; para el comando
de inventario requiere Helm. No modifica dependencias ni locks de los servicios.

Desde la raíz del repositorio:

```bash
python3 -m unittest discover -s platform/deploy/resources -p test_budget.py -v
python3 platform/deploy/resources/budget.py --environment testing
```

El comando ejecuta `helm template` con `secrets.create=false` y una referencia
sintética de imagen solo para render offline. Imprime presupuestos reducidos,
sin manifiestos, entorno o secretos. No acredita imágenes existentes en GHCR,
admisión Kubernetes, recursos aplicados ni consumo medido.

CPU se expresa en millicores y memoria en bytes, conservando decimales exactos.
Incluye Deployment/StatefulSet, Jobs con parallelism/completions, réplicas, contenedores normales, init secuenciales,
sidecars init persistentes y overhead. Rechaza workloads no soportados y recursos
ausentes para evitar subtotales incompletos. `rollout_envelope` agrega maxSurge
de Deployment RollingUpdate; pods terminando pueden necesitar margen adicional.
HPA, operadores, mutaciones de admisión y cargas compartidas requieren revisión.

`--values` admite overrides públicos y `--namespace` el namespace del render,
para calcular el mismo perfil que se mide. No pasar archivos con credenciales.
`storage` cuenta los PVC y capacidad solicitada de la instalación nueva, incluidos
volumeClaimTemplates; no representa espacio ocupado ni PVC retenidos de réplicas
anteriores. `quota_checks_rollout` comprueba cada cuota por separado contra la
envolvente: varias cuotas restringen simultáneamente, no suman su capacidad.
Rechaza cuotas con scopes y CronJobs/DaemonSets sin modelo de concurrencia;
los Jobs se incluyen conservadoramente como si coincidieran con el resto.

La cota por requests de un nodo exige las cuatro entradas explícitas
`--allocatable-cpu`, `--allocatable-memory`, `--reserved-cpu` y `--reserved-memory`.
Usa allocatable, descontando solo reservas adicionales aún no incluidas.
No garantiza capacidad operativa: faltan límites, pods, almacenamiento, cuotas,
afinidad, fragmentación y mediciones reales de carga.

Las seis pruebas usan documentos sintéticos y no invocan Helm ni Kubernetes.
La herramienta no modifica cuotas; el informe canónico distingue el render de
las mediciones y comprobaciones de admisión ejecutadas en el laboratorio.
