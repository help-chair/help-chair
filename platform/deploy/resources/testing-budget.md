# Presupuesto del chart y cuota declarada de testing

> Corte histórico del 28 de noviembre. El inventario vigente y la medición real
> del 3 de diciembre están en [resources.md](../../../docs/reports/resources.md).
> Actualmente hay 19 pods estables y 31 en la envolvente de rollout: los cinco
> procesos de fondo se incorporaron después de este corte. La cuota legada ya
> está conciliada con el perfil del chart; no aplicar dos LimitRange distintos.

Complemento de [recursos y capacidad](../../../docs/reports/resources.md) y del
[manifiesto de testing](../k8s/testing-resources.yaml), preservados.
Refs #94. Las cifras siguientes son recursos declarados calculados offline,
no consumo observado ni evidencia de una cuota aplicada.

## Revisión y reproducción

Cálculo del 28 de noviembre de 2026 sobre
[la revisión auditada del chart](https://github.com/help-chair/help-chair/tree/c495baba2306aa07bdc77677db063ee0ba35c066/platform/deploy/helm/stack),
mediante [budget.py](budget.py) integrado por PR311 y Helm 4.3.1.
Se usó export Git privado, secrets.create=false y referencia sintética solo para
render offline; no se acreditan imágenes disponibles en GHCR.
Helm oficial se verificó con su SHA256 publicado antes de ejecutarlo y se retiró
junto con el export privado. No hubo consulta Kubernetes ni medición real.

Desde la raíz, con Python 3, PyYAML y Helm disponibles:

```bash
python3 platform/deploy/resources/budget.py --environment testing
```

El comando imprime presupuestos reducidos. No archivar manifiestos ni entorno.
Cambios del chart, réplicas o tipos de workload requieren repetir el cálculo.

## Testing: recursos declarados

CPU en millicores; memoria en MiB (1Mi = 2^20 bytes).

| Componente | Pods | CPU requests / limits | Memoria requests / limits |
|---|---:|---:|---:|
| Seis APIs | 6 | 300m / 3000m | 768Mi / 1536Mi |
| Cinco PostgreSQL | 5 | 250m / 2500m | 640Mi / 1280Mi |
| BD de Events | 1 | 50m / 500m | 256Mi / 512Mi |
| Broker | 1 | 50m / 250m | 32Mi / 128Mi |
| Mailpit | 1 | 25m / 250m | 32Mi / 64Mi |
| Total estable | 14 | 675m / 6500m | 1728Mi / 3520Mi |
| Envolvente de rollout | 21 | 1000m / 9750m | 2528Mi / 5120Mi |
| Cuota declarada de testing | 30 | 4000m / 8000m | 8192Mi / 12288Mi |

El ejemplo inicial del informe canónico es una aproximación de doce contenedores.
Este inventario lo complementa incluyendo el override de Events y Broker/Mailpit.
El LimitRange aporta defaults donde faltan campos; no reemplaza los recursos
explícitos del chart. La cuota de namespace tampoco reserva memoria física.

Los init migrate secuenciales se consideran mediante el máximo entre init y
contenedores activos. La envolvente agrega maxSurge de los seis Deployments API
y Mailpit; no representa historial o pico medido. Pods terminando, HPA, operadores,
Jobs y mutaciones de admisión pueden requerir recursos adicionales.

## Comparación con la cuota del manifiesto

El estado estable no excede ninguno de los cinco límites declarados. La envolvente
de rollout concurrente excede limits.cpu por 1750m: 9750m frente a 8000m.
El resto de las dimensiones calculadas permanece por debajo de esa cuota.
Esto identifica un riesgo de admisión si el manifiesto está aplicado y la carga
coincide; no demuestra el estado actual del clúster.

Como alternativa a revisar con Plataforma, una API adicional sobre el presupuesto
estable supone 7000m de limits.cpu. Secuenciar componentes y comprobar liberación
efectiva de pods/cuota puede reducir concurrencia, pero no garantiza el rollout:
otras cargas y pods terminando pueden retener recursos. No se modifica estrategia,
disponibilidad o cuota mediante este documento.

El chart tiene quota.enabled=false por defecto en esta revisión. No se verificó
ownership o presencia de ResourceQuota/LimitRange reales, ni se añade una guarda
contra cuotas paralelas. Antes de aplicar cambios debe acordarse quién administra
los objetos; no borrar o adoptar recursos ajenos por este cálculo.

## Capacidad y pendientes operativos

Dev coincide con testing en este cálculo. Production, sin Mailpit, declara
13 pods, requests 650m/1696Mi y limits 6250m/3456Mi; su envolvente de rollout
es 19 pods, requests 950m/2464Mi y limits 9250m/4992Mi.

No hay cantidad real de stacks por nodo: faltan allocatable, cargas compartidas,
almacenamiento, pods, afinidad, fragmentación y mediciones representativas.
Para la cota de requests usar CPU y memoria allocatable, descontando solo reservas
adicionales aún no incluidas; no usar capacidad de hardware ni restar reservas dos veces.
Frontend, gateway, ingress, control plane y observabilidad quedan fuera de este
chart por empresa y requieren presupuestos separados.

Siguen pendientes cuota activa comprobada, muestras autorizadas de consumo,
carga/intervalo/duración, picos/OOM/reinicios y revisión operativa.
[El colector](README-collector.md) prepara lecturas explícitas, pero sus mocks
y este render offline no acreditan conectividad. No declarar #94 resuelta.
