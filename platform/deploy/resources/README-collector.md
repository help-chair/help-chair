# Recogida autorizada de recursos de #94

Herramienta independiente con Python 3 y `kubectl`. Las pruebas solo usan mocks:

```bash
python3 -m unittest discover -s platform/deploy/resources -p test_collect.py -v
```

`collect.py --context` exige un contexto de testing previamente comprobado y
autorizado por el operador. No descubre ni selecciona un clúster automáticamente;
el namespace está fijado a `testing`. Tener el script no autoriza su ejecución
contra un clúster.

En un terminal privado, una vez autorizado:

```bash
python3 platform/deploy/resources/collect.py --context "$HC_TESTING_CONTEXT"
```

`HC_TESTING_CONTEXT` contiene un nombre de contexto autorizado. El script ejecuta
get nodes/pods/resourcequota y top nodes/pods --containers, con timeout.
No aplica recursos, instala Metrics Server ni consulta Secrets o ConfigMaps.
La salida reduce los documentos a fecha UTC, nombres, allocatable, recursos,
fase de pods, tablas top y cuotas; no conserva entorno ni manifiestos completos.
Cualquier fallo aborta sin emitir evidencia parcial o salida cruda del proceso.

Revisar la salida antes de guardarla o compartirla: los nombres de infraestructura
pueden ser privados. Guardar resultados fuera de Git, en directorio privado con
permisos 0700 y archivo 0600. No guardar métricas en esta carpeta.

Registrar varias muestras, intervalo, duración/carga, commit/chart, réplicas,
referencias de imagen comprobadas y errores/OOM/reinicios. `top` no ofrece
historial ni p95. Los mocks no acreditan conectividad, métricas reales ni cierre
de #94. El script no depende del calculador ni del PR248.
