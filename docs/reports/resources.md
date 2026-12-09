# Recursos y capacidad de Help Chair — #94

## Alcance y procedencia

Medición local del **3 de diciembre de 2026**, zona America/Mexico_City. Se conserva
la contribución inicial de Zteven (`testing-resources.yaml` e informe de PR248) y
se concilia con el chart de #351. El ejemplo histórico de doce contenedores y
1536Mi se sustituye por el inventario actual, incluidos los procesos de fondo.

Laboratorio: WSL2/Podman, kind 0.26.0, Kubernetes 1.32.0, Helm 3.16.4,
Calico 3.30.3, Metrics Server 0.7.2 y Traefik 3.3.3. Las seis imágenes Django
se construyeron con las fuentes de develop `7ae364ad26a35ee98ce998bca9bb80895698c4a8`.
Se usaron PostgreSQL 16 (Timescale/PG16 para Eventos), NATS 2.11 y Mailpit 1.22.0.
Son servicios reales, con migraciones y catálogos iniciales; no servidores simulados.

Las instalaciones incorporan las correcciones de arranque de #350 (PR466) y el
frontend candidato de PR467. La segunda instalación usa el chart de `60016d3`;
la primera recibió en vivo el puerto del alias frontend. Para construir Eventos
se proporcionó ALLOWED_HOSTS público durante collectstatic. Este PR no duplica
esas contribuciones y su inventario de recursos no depende de sus cambios de lógica.
No se publicaron imágenes ni se ejecutó el ensayo en el clúster compartido.

## Recursos declarados y cuotas

| Componente de testing | Cantidad | CPU request / limit por pod | Memoria request / limit por pod |
| --- | ---: | ---: | ---: |
| API Django | 6 | 50m / 500m | 128Mi / 256Mi |
| PostgreSQL | 5 | 50m / 500m | 128Mi / 256Mi |
| BD de Eventos | 1 | 50m / 500m | 256Mi / 512Mi |
| Procesos de fondo | 5 | 50m / 500m | 128Mi / 256Mi |
| NATS | 1 | 50m / 250m | 32Mi / 128Mi |
| Mailpit | 1 | 25m / 250m | 32Mi / 64Mi |

El planificador considera también initContainers, sidecars y overhead. El cálculo
incluye el máximo de migraciones por pod y maxSurge de Deployment. La envolvente
no incluye todos los pods terminando, HPA, operadores o mutaciones externas;
conservar margen y serializar actualizaciones cuando el nodo esté ajustado.

| Perfil | Pods estables / rollout | CPU requests / limits estables | RAM requests / limits estables | CPU requests / limits rollout | RAM requests / limits rollout | PVC / capacidad solicitada |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Testing | 19 / 31 | 925m / 9000m | 2368Mi / 4800Mi | 1500m / 14750m | 3808Mi / 7680Mi | 6 / 6Gi |
| Producción (solo render) | 18 / 29 | 900m / 8750m | 2336Mi / 4736Mi | 1450m / 14250m | 3744Mi / 7552Mi | 7 / 31Gi |

La cuota del chart y el manifiesto legado de `testing` ahora coinciden:
requests 4 CPU/6Gi, limits 20 CPU/12Gi, 40 pods, 12 PVC y 40Gi solicitados.
LimitRange aporta defaults de 50m/64Mi y limits 500m/256Mi a contenedores sin
valores explícitos; no sustituye los requests de las tablas. Ambos perfiles
caben en su cuota, incluida la envolvente de rollout.

La cuota previa de 8 CPU de limits no admitía los 9 CPU estables actuales;
30 pods tampoco cubrían la envolvente de 31. Varias cuotas se aplican a la vez:
no sumar sus cupos ni aplicar dos LimitRange con defaults diferentes. El archivo
legado es para `testing` sin Helm; en namespaces de empresa usar los recursos
propiedad del release. No adoptar, borrar ni renombrar recursos ajenos para migrar.

En el namespace local literal `testing` se aplicaron ResourceQuota y LimitRange.
Un Pod con server dry-run recibió los defaults esperados; otro que solicitaba
5 CPU fue rechazado por exceder la cuota de 4. No se persistieron pods de prueba.

## Medición observada

`collect.py` ejecutó `kubectl top nodes`, `kubectl top pods --containers`, lecturas
de Metrics API, readiness/reinicios/imágenes, cuotas y PVC. Solo conserva campos
reducidos, sin entorno, Secrets, ConfigMaps o logs. Muestras separadas aproximadamente
15 segundos; la tabla usa la suma de uso de contenedores de cada muestra. Son
instantáneas de CPU y working set, no historial de picos ni percentiles fiables.

| Escenario | Ventana local | Muestras completas | CPU media / máxima | RAM media / máxima | Disponibilidad |
| --- | --- | ---: | ---: | ---: | --- |
| Un stack, reposo | 00:23:28–00:25:14 (106s) | 8/8 | 240,4m / 295,7m | 1216,3Mi / 1248,0Mi | 19/19 |
| Un stack, lecturas autenticadas | 00:26:13–00:27:58 (106s) | 8/8 | 291,5m / 454,2m | 1226,1Mi / 1265,2Mi | 19/19 |
| Primer stack durante alta del segundo | 00:31:18–00:32:36 (78s) | 6/6 | 299,1m / 401,4m | 1228,3Mi / 1249,9Mi | 19/19 |
| Dos stacks, reposo (suma) | 00:33:51–00:35:14 (83s) | 6/6 | 507,4m / 545,0m | 2508,3Mi / 2523,2Mi | 38/38 |

Referencia real de `kubectl top nodes` al comenzar el reposo: **580m CPU,
3819Mi memoria**. Con dos stacks: **902m CPU, 5244Mi memoria**. El consumo del nodo
incluye componentes compartidos y del sistema; no dividir toda esa cifra entre
empresas ni sumar otra vez reservas ya descontadas de allocatable.

El lector secuencial hizo 131 consultas por ruta en 135,7s: `/me` devolvió 200,
KB devolvió 401 y Problemas 503. Esa ventana acredita solicitudes reales, **no una
carga funcional satisfactoria de KB/Problemas**. Requiere diagnóstico de integración
y autorización antes de dimensionar operaciones de negocio. No se debilitó la
seguridad para convertir esos errores en respuestas correctas.

Actualización progresiva en la segunda empresa: KB 11,29s y Problemas 11,41s,
una después de otra. Cada actualización llegó a 20 pods del namespace, mantuvo
al menos un pod del servicio Ready y pasó seis consultas de `/health/ready`
(cero fallos; doce consultas entre ambas). La ventana de métricas de rollout tuvo
4 de 6 muestras completas; se excluyen las dos incompletas de cualquier estimación
de consumo. Estas instantáneas no acreditan el pico de arranque. No se observaron
OOMKilled en las ventanas; el publicador de Eventos tuvo reintentos al arrancar
antes de estar disponible su esquema. No confundir readiness con integraciones sanas.

## Estimación por nodo

Nodo del ensayo: **12 CPU, 8026892Ki (7838,76Mi) de memoria allocatable y 110 pods**.
Trece pods compartidos declaraban 1300m y 504Mi de requests. Como presupuesto
adicional de planificación se reservan 1500m/2816Mi para sistema y compartidos,
más 10% redondeado del allocatable (1200m/784Mi). La reserva de memoria supera
los requests compartidos porque las instantáneas del nodo muestran más uso.
Son supuestos explícitos para este laboratorio, no una reserva configurada de Kubernetes.

- CPU para stacks: 12000 − 2700 = 9300m; cota de rollout: floor(9300/1500) = 6.
- RAM para stacks: 7838,76 − 3600 = 4238,76Mi; cota de rollout: floor(4238,76/3808) = **1**.
- Pods: reservando 13 compartidos y 11 de margen, floor((110−24)/31) = 2.
- Testing necesita 6 PVC/6Gi por stack; producción, 7 PVC/31Gi. Verificar capacidad
  física, StorageClass, IOPS, crecimiento y respaldos antes de aceptar más empresas.
  El almacenamiento local de kind y su disco virtual no garantizan esa reserva física.

La cota resultante por requests es **un stack de testing por este nodo**, condicionada
al almacenamiento y al perfil. Dos stacks arrancaron y consumieron unos 2,45Gi en
reposo, pero eso no convierte dos en capacidad segura. Si todos los contenedores
alcanzan simultáneamente sus limits, ni el stack más la reserva cabe garantizado
por esa cuenta: requests permiten planificar y limits no aseguran memoria libre.
No extrapolar el resultado a una VM productiva ni a carga concurrente de negocio.

## Reproducción y límites pendientes

```bash
make resource-check  # 12 pruebas críticas, incluida igualdad de cuotas y render de ambos perfiles
python3 platform/deploy/resources/budget.py --environment testing
python3 platform/deploy/resources/collect.py --context "$HC_TESTING_CONTEXT" --namespace "$HC_TESTING_NAMESPACE"
```

Usar exclusivamente un contexto y namespace autorizados: `testing` o una empresa
con sufijo y etiqueta de ambiente testing. El colector rechaza producción. Para
replicar la cota: `budget.py --environment testing --allocatable-cpu 12
--allocatable-memory 8026892Ki --reserved-cpu 2700m --reserved-memory 3600Mi`.
`--values` permite calcular overrides públicos del perfil medido; nunca fuentes privadas.

Conservar muestras e identificadores completos de imagen en directorio privado
0700/archivos 0600, fuera de Git. Antes de publicar, revisar nombres y metadatos.
El informe publica agregados; no correos, tokens, contraseñas, kubeconfig ni correo
Mailpit. Los PVC de ambas empresas quedaron Bound durante el ensayo.

Falta repetir las mediciones en el destino compartido, con las integraciones
KB/Problemas resueltas y datos/carga representativos, ajustar por servicio con sus
responsables y ensayar límites/retención de disco. Producción aquí solo se renderizó;
no se hizo benchmark productivo ni prueba prolongada de agotamiento. La revisión,
integración y cierre de #94 corresponden al flujo del equipo; no se alteró el Kanban.
