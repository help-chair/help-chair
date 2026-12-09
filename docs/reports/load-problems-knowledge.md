# Pruebas de carga de Problems y Knowledge

## Alcance

Parte de carga de #268 (equipo 5). La parte de aislamiento y autorización está en
[`problems-knowledge-aislamiento.md`](problems-knowledge-aislamiento.md) y la de seguridad en
[`security-problems-knowledge.md`](security-problems-knowledge.md).

Se midieron las rutas de **lectura y búsqueda** de los dos servicios bajo ~50 usuarios
concurrentes, junto con su consumo de CPU y memoria, que se compara con los presupuestos de #94
([`resources.md`](resources.md)). Escenario k6:
[`services/problems/tests/load/problems_knowledge_load.js`](../../services/problems/tests/load/problems_knowledge_load.js).

Es una **medición local con datos sintéticos**, no un resultado del entorno de testing ni de
producción. **No se definieron SLA ni umbrales de aceptación**: las cifras describen lo observado
con estos recursos y no se usan para aprobar o rechazar el servicio.

## Entorno

| Elemento | Valor |
|---|---|
| Fecha | 2026-12-07, 04:54:49–04:59:45 UTC |
| Código | `develop` en `bd044cc` (imágenes construidas con sus Dockerfile) |
| Máquina | Apple M1, 8 GB RAM, macOS 26.5.2 |
| Contenedores | Colima 0.10.3 (VM de 4 CPU y 4 GiB), Docker Engine 29.5.2, cgroup v2 |
| Servicios | Python 3.12.16, Django 5.2.19, gunicorn 27.0.1 con `WEB_CONCURRENCY=2`, `DEBUG=false` |
| Bases | PostgreSQL 16.16 (`postgres:16-alpine`), una por servicio |
| Generador | k6 2.4.0 (`grafana/k6:2.4.0`), dentro de la misma red de Docker que los servicios |
| Muestreo | `docker stats --no-stream` en bucle, una muestra cada ~2 s por contenedor |

### Recursos aplicados

A cada API y a cada PostgreSQL se le aplicaron los **limits por pod de #94**:
`--cpus 0.5 --memory 256m --memory-swap 256m` (500m de CPU y 256Mi de memoria). Los *requests*
de #94 (50m / 128Mi) son una reserva para planificar en Kubernetes y Docker no los aplica; aquí
solo se comparan con el consumo real.

### Identidad y datos

- **Identidad:** JWT RS256 de un stack de ensayo, firmado con una clave efímera y validado contra
  un JWKS sintético servido en la misma red (el mismo método de `problems-knowledge-aislamiento.md`).
  Rol `agente_n2` con `tickets:ver`, `tickets:atender` y `tickets:escalar`, que pueden leer y
  buscar en los dos servicios. El token no aparece en este reporte ni en el script.
- **Datos sintéticos** cargados con semilla fija
  ([`services/problems/tests/load/datos_carga.py`](../../services/problems/tests/load/datos_carga.py) y
  [`services/knowledge/tests/load/datos_carga.py`](../../services/knowledge/tests/load/datos_carga.py)):
  - Problems: 300 problemas en los 6 estados, 940 vínculos a incidentes y 90 errores conocidos.
  - Knowledge: 6 categorías y 400 artículos (353 publicados, 31 borradores y 16 archivados).

## Escenario (definido antes de correr)

| Fase | Usuarios virtuales | Duración | Cuenta en resultados |
|---|---|---|---|
| Calentamiento | 2 por servicio | 30 s | No (`fase=calentamiento`) |
| Rampa de subida | 0 → 25 por servicio (50 en total) | 1 min | Sí (`fase=carga`) |
| Sostenido | 25 por servicio (50 en total) | 3 min | Sí |
| Rampa de bajada | 25 → 0 por servicio | 30 s | Sí |

Cada usuario pide una ruta, espera **1 s** y pasa a la siguiente, recorriendo en orden las cuatro
rutas de su servicio (25 % cada una). Las búsquedas rotan entre seis términos fijos
(`impresora`, `contraseña`, `correo`, `vpn`, `certificado`, `teléfono`).

| Servicio | Ruta medida | Petición |
|---|---|---|
| Problems | `problemas_lista` | `GET /api/problems/v1/problemas/` |
| Problems | `problemas_filtro` | `GET /api/problems/v1/problemas/?estado=en_analisis&prioridad=alta` |
| Problems | `errores_lista` | `GET /api/problems/v1/errores-conocidos/?activo=true` |
| Problems | `errores_busqueda` | `GET /api/problems/v1/errores-conocidos/?q=<término>` |
| Knowledge | `articulos_lista` | `GET /api/knowledge/v1/articulos/` |
| Knowledge | `articulos_busqueda` | `GET /api/knowledge/v1/articulos/?q=<término>` |
| Knowledge | `soluciones` | `GET /api/knowledge/v1/soluciones/?q=<término>` |
| Knowledge | `articulos_categoria` | `GET /api/knowledge/v1/articulos/?categoria=red` |

Cada respuesta se comprueba: HTTP `200` y un arreglo `results` en el cuerpo. Los *thresholds* del
script siempre se cumplen: solo sirven para que k6 desglose las métricas por ruta.

## Resultados (fase de carga, sin calentamiento)

**11 028 peticiones** en 4 min 30 s (≈37,3 por segundo), **0 errores** y **100 %** de
comprobaciones correctas. p95 global: **36,4 ms**.

| Ruta | Peticiones | p50 | p95 | p99 | Máximo | Errores |
|---|---:|---:|---:|---:|---:|---:|
| `problemas_lista` | 1 388 | 11,0 ms | 40,0 ms | 141,1 ms | 380,7 ms | 0 % |
| `problemas_filtro` | 1 382 | 11,9 ms | 29,3 ms | 106,5 ms | 300,6 ms | 0 % |
| `errores_lista` | 1 375 | 11,1 ms | 45,7 ms | 234,5 ms | 379,3 ms | 0 % |
| `errores_busqueda` | 1 370 | 11,3 ms | 38,1 ms | 192,1 ms | 304,5 ms | 0 % |
| `articulos_lista` | 1 389 | 11,6 ms | 26,8 ms | 118,1 ms | 493,6 ms | 0 % |
| `articulos_busqueda` | 1 381 | 15,7 ms | 43,5 ms | 121,3 ms | 422,7 ms | 0 % |
| `soluciones` | 1 375 | 15,8 ms | 38,5 ms | 147,9 ms | 278,2 ms | 0 % |
| `articulos_categoria` | 1 368 | 12,1 ms | 28,9 ms | 106,4 ms | 416,4 ms | 0 % |

Las búsquedas de texto de Knowledge (`articulos_busqueda`, `soluciones`) tienen la mediana más
alta (~16 ms frente a ~11–12 ms). En todas las rutas la cola es larga: el p99 llega a 106–234 ms y
el máximo a 278–494 ms, entre 3 y 6 veces el p95.

## CPU y memoria comparadas con #94

`docker stats` informa la CPU como porcentaje de un núcleo: 100 % = 1000m. 135 muestras por
contenedor en la fase de carga.

| Contenedor | CPU media | CPU p95 | CPU máxima | Máx. / limit 500m | RAM media | RAM máxima | Máx. / limit 256Mi |
|---|---:|---:|---:|---:|---:|---:|---:|
| `problems` (API) | 144m | 185m | 314m | 63 % | 128,6Mi | 132,9Mi | 52 % |
| `knowledge` (API) | 157m | 196m | 457m | 91 % | 132,1Mi | 135,3Mi | 53 % |
| `problems-db` | 106m | 140m | 271m | 54 % | 28,6Mi | 32,0Mi | 13 % |
| `knowledge-db` | 144m | 186m | 408m | 82 % | 28,6Mi | 32,9Mi | 13 % |

En reposo, antes de la carga, cada API usaba ~124–126Mi y cada PostgreSQL ~25–28Mi.

### Lectura frente a los presupuestos de #94

- **Limits (500m / 256Mi):** ningún contenedor los alcanzó. No hubo reinicios ni OOM.
  - La memoria de las APIs quedó al 52–53 % del limit.
  - La CPU de `knowledge` llegó en un pico al **91 %** de su limit y la de `knowledge-db` al 82 %.
    Con más carga o búsquedas más pesadas, Knowledge sería el primero en quedar limitado por CPU.
  - Los picos coinciden con la cola larga de latencias, aunque esta prueba no demuestra la causa.
- **Requests (50m / 128Mi):** el consumo real los supera.
  - CPU media de las APIs ≈ 150m, unas 3 veces el request.
  - La memoria de las APIs bajo carga (133–135Mi) supera los 128Mi reservados.
  - Es una **observación para Plataforma** (#94): con este perfil, el presupuesto de planificación
    subestima a Problems y Knowledge. No se cambió ningún valor de #94 en este PR.

## Incidencia durante la medición

La primera corrida (04:49–04:54 UTC) **se descartó**: todas las peticiones recibieron `400`.
k6 llamaba a los servicios por su nombre en la red (`problems:8005`) y el `ALLOWED_HOSTS` del
contenedor no lo incluía (`DisallowedHost` en el log). Fue un error de configuración del ensayo,
no del servicio. Se agregaron los nombres de contenedor a `ALLOWED_HOSTS` y se repitió la
corrida completa, que es la que se reporta.

## Límites de esta medición

- Es una VM local en una laptop. k6 y los servicios comparten los 4 CPU de la VM; los limits por
  contenedor sí se aplicaron.
- `docker stats` da instantáneas cada ~2 s, no picos exactos ni percentiles de uso.
- 50 usuarios con 1 s de espera generan ≈37 peticiones por segundo: es un **uso concurrente
  moderado, no una prueba de estrés**. No se buscó el punto de saturación.
- Solo lecturas y búsquedas: no incluye altas, cambios de estado ni registro de usos.
- Los términos de búsqueda son fijos, y los datos son sintéticos y de volumen moderado.
- Las imágenes medidas son las de `develop` (`bd044cc`). El middleware de cabeceras de seguridad
  que agrega este mismo PR no se volvió a medir con carga: solo añade cabeceras a cada respuesta.

## Cómo repetirlo

Solo contra un stack de ensayo con datos sintéticos, nunca contra testing compartido o producción.

```bash
# 1. Imágenes y stack con los limits de #94 (repetir para knowledge, puerto 8006)
docker build -t hc-problems:carga services/problems
docker network create hc268
docker run -d --name problems-db --network hc268 --cpus 0.5 --memory 256m \
  -e POSTGRES_USER=carga -e POSTGRES_PASSWORD="$PG_PASSWORD" -e POSTGRES_DB=problems postgres:16-alpine
docker run -d --name problems --network hc268 --cpus 0.5 --memory 256m -p 127.0.0.1:8005:8005 \
  -e DEBUG=false -e ALLOWED_HOSTS=localhost,127.0.0.1,problems -e SECRET_KEY="$SECRET_KEY" \
  -e DATABASE_URL="postgres://carga:$PG_PASSWORD@problems-db:5432/problems" \
  -e JWKS_URL="$JWKS_URL" -e JWT_ISSUER="$JWT_ISSUER" -e EMPRESA_ID="$EMPRESA_ID" hc-problems:carga
docker exec problems python manage.py migrate --noinput

# 2. Datos sintéticos (borra los existentes del servicio)
docker exec -i problems python manage.py shell < services/problems/tests/load/datos_carga.py
docker exec -i knowledge python manage.py shell < services/knowledge/tests/load/datos_carga.py

# 3. Muestreo de recursos en otra terminal
while true; do
  docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' \
    problems knowledge problems-db knowledge-db | sed "s/^/$(date +%s),/"
done > docker-stats.csv

# 4. Carga, desde la red de los servicios (AUTH_TOKEN: JWT del stack de ensayo)
docker run --rm --network hc268 -v "$PWD/services/problems/tests/load:/scripts" \
  -e AUTH_TOKEN -e PROBLEMS_URL=http://problems:8005/api/problems/v1 \
  -e KNOWLEDGE_URL=http://knowledge:8006/api/knowledge/v1 \
  grafana/k6:2.4.0 run /scripts/problems_knowledge_load.js
```

El resumen por ruta sale en pantalla y en `load-summary-problems-knowledge.json`.

## Pendiente

- Repetir en el entorno de testing con Accesos real, midiendo con `kubectl top` como en #94.
- Una prueba de estrés aparte, con más usuarios o sin espera, para encontrar la saturación.
  Prioridad: Knowledge, por los picos de CPU.
- Que Plataforma valore ajustar los *requests* de las APIs de Problems y Knowledge en #94 con estos
  datos.
