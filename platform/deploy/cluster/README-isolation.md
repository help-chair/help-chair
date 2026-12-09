# Aislamiento y cuotas por instalación — #351

Una instalación se identifica por empresa **y** ambiente. Por ejemplo,
`empresa-a-testing` y `empresa-a-production` tienen namespaces, Secrets, PVC y
políticas propios. `global.tenantId` conserva `empresa-a`. No compartir claves JWT
entre ambientes. El chart debe instalarse en el namespace correcto; no lo crea
automáticamente ni modifica el CNI del clúster.

## Qué aplica el chart

En testing y producción, `networkPolicy.enabled=true` y `quota.enabled=true`.
Dev conserva activación opcional. La política existente
`allow-same-namespace-and-ingress` se actualiza con el mismo nombre:

| Tráfico | Regla |
|---|---|
| Entrada y salida no autorizadas | Denegadas para todos los Pods del namespace |
| Entre Pods del propio namespace | Permitido, incluidos BD y broker propio |
| DNS | TCP/UDP 53 a Pods DNS seleccionados en su namespace |
| Ingress | Namespace **y** etiquetas de Pod del controlador, solo API publicadas y sus puertos |
| Gateway/aprovisionador | Solo si se configura una excepción con origen, destino y puertos |
| SMTP u otros destinos externos | Denegados hasta configurar excepciones explícitas |

Los selectores namespace+Pod deben estar en **el mismo elemento** de `from` para
combinarse con AND. Dos elementos distintos permitirían cualquiera de los dos.
`allowFromNamespaces` no vacío ahora causa error, en lugar de abrir un namespace
completo. Migrar overrides privados que todavía lo utilicen.

El ingress por defecto selecciona Traefik en `kube-system` mediante
`app.kubernetes.io/name=traefik`. Verificar las etiquetas y la ruta real del
tráfico en el clúster destino; no asumirlas por el nombre del controlador.
`networkPolicy.dns` selecciona CoreDNS (`k8s-app=kube-dns` en `kube-system`).
NodeLocal DNS puede requerir `dns.ipBlocks` con la IP/CIDR exacta: comprobar el
resolver y comportamiento del CNI antes de configurarlo.

Ejemplo de acceso del aprovisionador (etiquetas ilustrativas, ajustar al despliegue):

```yaml
networkPolicy:
  ingressExceptions:
    - podSelector:
        matchLabels: {app.kubernetes.io/name: access}
      from:
        - namespaceSelector:
            matchLabels: {kubernetes.io/metadata.name: platform}
          podSelector:
            matchLabels: {app.kubernetes.io/name: provisioner}
      ports: [{protocol: TCP, port: 8002}]
```

`egressExceptions` acepta elementos `{to, ports}` del esquema NetworkPolicy.
Para SMTP usar el CIDR exacto autorizado y puerto real del proveedor, nunca
`0.0.0.0/0` como atajo. NetworkPolicy estándar no selecciona nombres DNS externos:
un proveedor con IP cambiante necesita una solución operativa compatible con el
CNI. Los secretos SMTP siguen fuera de values. No usar otras empresas como excepción.

## Cuotas

Valores iniciales ajustables por instalación, sin prometer capacidad física:

| Recurso | Cuota |
|---|---|
| Requests CPU / memoria | 4 CPU / 6Gi |
| Limits CPU / memoria | 20 CPU / 12Gi |
| Pods / PVC | 40 / 12 |
| Almacenamiento solicitado | 40Gi |
| Defaults de contenedor | request 50m/64Mi; limit 500m/256Mi |

El render actual de producción requiere 18 Pods y 8,75 CPU de límites en reposo;
durante RollingUpdate, 29 Pods y 14,25 CPU. Seis seeds concurrentes llevan el
presupuesto a 35 Pods, 17,25 CPU y 8,875Gi de límites de memoria. La cuota anterior
de 8 CPU impedía admitir incluso el stack estable. Los PVC básicos suman 31Gi.
Las pruebas comparan el render con las cuotas para detectar cambios posteriores.

Esto no es medición de consumo ni reserva exclusiva: #94 completa la observación
real. Jobs adicionales, réplicas, Pods terminando, HPA o almacenamiento extra
requieren revisar el presupuesto. No aumentar cuotas para ocultar falta de recursos
del clúster; revisar eventos de admisión y scheduling por separado.

## Prueba funcional reproducible

Requiere Python 3 + PyYAML, Helm y kubectl; un contexto explícito con permiso para
crear/eliminar namespaces y recursos de prueba. No utiliza secretos de aplicaciones,
credenciales GHCR ni el stack real. Se ejecuta manualmente, fuera del CI de PR:

```bash
make test-isolation KUBE_CONTEXT=nombre-del-contexto
```

El comando crea cinco namespaces con un sufijo aleatorio, conserva la lista de
los que efectivamente creó y los elimina al finalizar. No usa nombres fijos ni
borra namespaces existentes. La imagen pública de prueba es BusyBox 1.36.1.
No ejecutar contra producción como operación rutinaria.

Prueba primero conectividad funcional sin políticas. Renderiza las políticas
reales del chart; comprueba salida aislada sin depender de bloqueo en destino,
ambas direcciones entre empresas, Services/Pod IP, DNS, puertos del broker propio,
ingress autorizado y rechazo de Pod/namespace/puerto no autorizado. Los listeners
son fixtures HTTP de transporte en los puertos del stack; no prueban protocolos,
autenticación NATS ni APIs de negocio. Requiere tres resultados consecutivos para
tolerar la propagación de políticas; clientes que no arrancan causan fallo.

Comprueba además defaults de LimitRange y rechazo por cuota de CPU, memoria y
almacenamiento. Para probar cantidades sin crear 40 Pods o 12 PVC, reduce solo
las cuotas del namespace de prueba a un Pod y cero PVC y exige rechazo por esos
campos. La comprobación de presupuesto del render conserva los valores reales.

`make helm-check` ejecuta cuatro regresiones offline adicionales: denegación por
defecto, selectores combinados, excepciones y margen de cuotas incluyendo seeds.
No requiere acceso al clúster para esas regresiones.

## Alcance y evidencia

Ejecución local del 2 de diciembre de 2026: kind 0.26.0 sobre Podman, Kubernetes
1.32.0 y Calico 3.30.3 (CNI predeterminado de kind desactivado). El comando completo
pasó línea base, denegación de salida independiente, aislamiento bidireccional,
DNS, transporte del broker propio, ingress selectivo, LimitRange y las cinco
categorías de cuota. Se validaron los manifiestos contra la API mediante dry-run;
Helm lint/render en tres ambientes y cuatro regresiones offline también pasaron.
No se ejecutó kubeconform localmente. Los recursos y clúster temporales fueron
retirados; esta evidencia no acredita el CNI del entorno compartido.

Una prueba local no demuestra que el CNI del clúster compartido aplique políticas.
Ejecutar el mismo comando allí y registrar versión de Kubernetes/CNI, contexto,
fecha y resultados antes de declarar completo ese criterio operativo. Un clúster
kind con su CNI predeterminado no acredita aislamiento: necesita un controlador
que aplique NetworkPolicy. No se cambia el CNI compartido desde este PR.

NetworkPolicy no reemplaza RBAC ni autenticación, ni aísla automáticamente el
tráfico originado en nodos/hostNetwork. Impedir que cuentas de empresa cambien
políticas, etiquetas de namespaces o creen Pods privilegiados/hostNetwork mediante
la configuración de permisos y admisión de Plataforma. Controlar qué namespaces
pueden actuar como ingress/gateway/aprovisionador.

Para actualizar instalaciones existentes, revisar primero excepciones reales de
DNS/ingress/SMTP, renderizar y validar las políticas. Helm sustituye la política
anterior y administra las adicionales; revisar políticas ajenas, porque sus
permisos se suman y podrían volver a abrir el tráfico. No retirar políticas de
otro equipo automáticamente. Un rollback debe restaurar una configuración
conocida; no desactivar todo el aislamiento como solución general.

Referencias: [NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/),
[ResourceQuota](https://kubernetes.io/docs/concepts/policy/resource-quotas/),
[Calico en kind](https://docs.tigera.io/calico/latest/getting-started/kubernetes/kind).
