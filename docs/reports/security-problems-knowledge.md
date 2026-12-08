# Auditoría de seguridad — Problems y Knowledge

## Alcance

Parte de seguridad de #268 (equipo 5): dependencias, imágenes y rutas propias de
`services/problems` y `services/knowledge`. La parte de aislamiento y autorización está en
[`problems-knowledge-aislamiento.md`](problems-knowledge-aislamiento.md) y la de carga en
[`load-problems-knowledge.md`](load-problems-knowledge.md).

- **Fecha:** 2026-12-07, contra `develop` en `bd044cc`.
- **Entorno:** Apple M1 con macOS 26.5.2. Imágenes construidas y ejecutadas en Colima 0.10.3 con
  Docker Engine 29.5.2, `DEBUG=false`, PostgreSQL 16.16 propio de cada servicio y datos sintéticos.
- **Identidad:** JWT RS256 de un stack de ensayo (clave efímera, JWKS sintético) con rol
  `agente_n2`. No aparece ningún token, contraseña ni secreto en este reporte.
- Es evidencia local. No sustituye el escaneo en CI ni en el entorno de testing, y no garantiza la
  ausencia de vulnerabilidades futuras.

## Resumen

| Herramienta | Versión | Qué cubre | Antes | Después de las correcciones |
| --- | --- | --- | --- | --- |
| `pip-audit` | 2.10.1 | Dependencias Python fijadas: `requirements.txt` (imagen) y `requirements-dev.txt` (desarrollo) | Imagen: 0. Desarrollo: `filelock 4.2.10` con 30 avisos | 0 en ambos archivos de los dos servicios |
| `Trivy` | 0.76.2 (BD del 2026-12-07) | Imagen OCI: paquetes Debian, paquetes Python y secretos | SO: 237 (0 críticas, 54 altas, 42 con arreglo). Python: 12 (`pip`). Secretos: 0 | SO: 195 (0 críticas, 47 altas, **0 con arreglo**). Python: 3 que no aplican (ver 2.3). Secretos: 0 |
| `OWASP ZAP baseline` | 2.17.1 + `pscanrulesBeta` 50 | Descubrimiento (contratos OpenAPI + spider) y escaneo **pasivo** de las rutas de los dos servicios | Por servicio: 0 High, 1 Medium, 2 Low, 1 Info | Por servicio: 0 High, 0 Medium, 0 Low, 1 Info |
| Revisión de errores | script propio | 11 respuestas de error: sin rastros internos ni del token | Sin fugas | Sin fugas |

Los resultados son iguales en los dos servicios porque comparten imagen base, configuración Django
y forma de errores.

## 1. Dependencias (`pip-audit`)

Se auditaron las versiones exactas fijadas, sin instalarlas (`--no-deps --disable-pip`):

```text
pip-audit -r services/<servicio>/requirements.txt --no-deps --disable-pip
pip-audit -r services/<servicio>/requirements-dev.txt --no-deps --disable-pip
```

| Servicio | `requirements.txt` | `requirements-dev.txt` |
| --- | --- | --- |
| problems | 25 paquetes, 0 vulnerabilidades | 78 paquetes: `filelock 4.2.10` con 30 avisos → 0 tras corregir |
| knowledge | 24 paquetes, 0 vulnerabilidades | 77 paquetes: `filelock 4.2.10` con 30 avisos → 0 tras corregir |

Versiones relevantes en la imagen: Django 5.2.19, Django REST Framework 3.18.3, gunicorn 27.0.1,
psycopg 3.3.9, PyJWT 2.15.1 y cryptography 50.0.2.

**Hallazgo y corrección:** `filelock 4.2.10` solo llega como dependencia de desarrollo, a través
de `virtualenv` y `python-discovery`, que usa `pre-commit`. Sus avisos (por ejemplo
GHSA-v72p-9mx4-gh3c y GHSA-qg3h-xpfc-449f) afectan a bloqueos compartidos con otras cuentas de la
misma máquina, en SQLite y en Windows. No está en la imagen.
- Se actualizó a `filelock 4.3.3` con `uv lock --upgrade-package filelock` y se regeneraron los
  `requirements*.txt` igual que `make lock`.
- `requirements.txt` no cambió. Con el cambio, `pip-audit` da 0 en los dos archivos.

## 2. Imágenes (`Trivy`)

```text
trivy image --scanners vuln,secret hc-<servicio>:<etiqueta>
```

Base de las dos imágenes: `python:3.12-slim` (Debian 13.8), en el digest
`sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` usado en este escaneo.

### 2.1 Paquetes del sistema

| | Total | Críticas | Altas | Medias | Bajas | Sin clasificar | Con arreglo publicado |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Antes | 237 | 0 | 54 | 82 | 89 | 12 | 42 (7 altas) |
| Después | 195 | 0 | 47 | 64 | 72 | 12 | **0** |

- Las 42 con arreglo eran actualizaciones de Debian 13 ya publicadas pero no incluidas en la imagen
  base, por ejemplo `openssl` 3.5.9 → 3.5.10 y `libzstd1` (CVE-2026-124851).
  **Corrección:** `apt-get update && apt-get upgrade -y --no-install-recommends` en la etapa final
  del Dockerfile, igual que en `services/access`.
- Las 47 altas restantes no tienen parche publicado por Debian. Son de `util-linux`, `ncurses`,
  `libsqlite3-0`, `systemd`, `perl-base` y `libacl1`. Se documentan como riesgo aceptado hasta que
  salga el parche; reconstruir la imagen las irá cerrando.

### 2.2 Paquetes Python

Antes, 12 avisos (10 medios y 2 bajos): todos de `pip 25.0.1`, 6 CVE contados en las dos copias
de pip (la de la imagen base y la del entorno virtual). pip no se usa al ejecutar el servicio.
**Corrección:** se actualiza pip en las dos copias durante la construcción (pip 26.3).

### 2.3 Hallazgos residuales que no aplican

Después aparecen 3 avisos de `setuptools 70.3.0` (CVE-2025-47273 alta, CVE-2026-59890 media y
GHSA-xmj3-9gf7-h52w baja). No es un paquete instalado:
- Trivy los toma de la lista de materiales que trae pip 26.3 (`pip/_vendor/vendor.txt` y
  `bom.cdx.json`), porque pip copia de setuptools solo el módulo `pkg_resources`.
- El código afectado (`PackageIndex`, `sdist` e instalación legacy de wheels en Windows) no está en
  la imagen.
- Se dejan registrados aquí para no ocultarlos.

### 2.4 Secretos

0 en las dos imágenes, antes y después. La construcción no necesita ninguna llave:
`collectstatic` usa `config.static_settings`, que no carga la configuración de ejecución.

## 3. Rutas en ejecución (`OWASP ZAP baseline`)

Plan de ZAP Automation Framework equivalente a `zap-baseline`: descubrimiento y escaneo pasivo,
sin ataques activos.
- **Descubrimiento:** se importaron `contracts/problems/openapi.yaml` (14 URLs) y
  `contracts/knowledge/openapi.yaml` (13 URLs), y se pasó el spider desde `/`, `/api/docs/`,
  `/api/schema/` y `/health/*`. Se recorrieron 26 URLs en Problems y 34 en Knowledge.
- **Token:** las peticiones llevan el JWT de ensayo mediante una regla `replacer`.
- **Reglas pasivas:** las *release* de ZAP 2.17.1 más `pscanrulesBeta`, las mismas familias que usa
  `zap-baseline`.

### 3.1 Antes

Resultado por servicio, igual en los dos:

| Riesgo | Alerta (ID) | Dónde | Causa |
| --- | --- | --- | --- |
| Medium | CSP Header Not Set (10038) | `/api/docs/`, páginas 404 en HTML (`/`, `/api`, `/robots.txt`, `/sitemap.xml`) | Sin `Content-Security-Policy` |
| Low | Permissions Policy Header Not Set (10063) | Las mismas | Sin `Permissions-Policy` |
| Low | Cross-Origin-Resource-Policy Header Missing (90004) | `/health/live`, `/health/ready` | Sin `Cross-Origin-Resource-Policy` |
| Info | Non-Storable Content (10049) | Rutas de la API | Informativo |

Además, `GET /api/docs/` respondía `200` con `DEBUG=false`. Ahí se sirve Swagger UI, que carga
scripts y estilos de `cdn.jsdelivr.net/npm/swagger-ui-dist@latest`, sin versión fija ni `integrity`.

### 3.2 Correcciones (las mismas de `services/access`, PR #458)

- `config/security.py` (`SecurityHeadersMiddleware`), registrado en `MIDDLEWARE` justo después de
  `SecurityMiddleware`. Añade a todas las respuestas, sin pisar las que ya existan:
  - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`
  - `Permissions-Policy`
  - `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Opener-Policy: same-origin` y
    `Cross-Origin-Resource-Policy: same-origin`
  - `Cache-Control: no-store`
- `config/urls.py`: `/api/docs/` responde `404` si `DEBUG` es falso. `/api/schema/` sigue
  disponible para validar el contrato.
- Pruebas nuevas en `tests/test_security_headers.py` de cada servicio:
  - las cabeceras en `/health/live`, `/health/ready` y en un 404;
  - Swagger en 404 sin `DEBUG`;
  - el esquema en 200.

### 3.3 Después

Por servicio: **0 High, 0 Medium, 0 Low** y 1 informativa: `Non-Storable Content` (10049). Esa
alerta es el efecto buscado de `Cache-Control: no-store`, que evita guardar en caché respuestas con
datos de la empresa. Se acepta, igual que en `access`.

## 4. Errores sin detalles internos

Con `DEBUG=false` se mandaron 11 peticiones que deben fallar a los dos servicios. En el cuerpo y en
las cabeceras se buscaron rastros de traceback, rutas del código (`/app/`, `site-packages`), SQL,
nombres de variables de configuración y el propio token.

| Caso | Respuesta |
| --- | --- |
| Sin token / token alterado | `401`, JSON con `codigo` y `detalle` |
| ID numérico o UUID inexistente | `404`, JSON |
| Ruta inexistente | `404`, página HTML genérica de Django; con las correcciones lleva CSP |
| `page=abc`, filtro `estado` inválido, búsqueda vacía | `400`, JSON con `codigo`, `detalle` y `campos` |
| `PUT` no permitido | `405`, JSON |
| JSON mal formado en `POST` | `400`, JSON |

Ninguna respuesta filtró detalles internos, antes ni después de las correcciones.

## 5. Verificación de las correcciones

| Servicio | `make lint` | `make test` (PostgreSQL 16) | Cobertura |
| --- | --- | --- | --- |
| problems | sin errores, 123 archivos formateados | 1117 passed | 96,75 % |
| knowledge | sin errores, 89 archivos formateados | 728 passed | 95,19 % |

Las imágenes con las correcciones se reconstruyeron y se volvieron a escanear con Trivy y ZAP
(resultados "Después" de las secciones 2 y 3).

## 6. Límites y pendientes

- ZAP corrió en modo pasivo. No se hizo escaneo activo (inyección, fuzzing) contra los servicios.
- Escaneo local de imágenes construidas desde `develop`; las publicadas en GHCR no se escanearon.
  Conviene repetir Trivy en CI con `--ignore-unfixed` sobre cada imagen que publique Jenkins.
- La base `python:3.12-slim` no está fijada por digest, así que cada construcción puede traer
  paquetes distintos. Fijarla, o no, es una decisión común a todos los servicios con Plataforma.
- La validación contra Accesos real y en el entorno de testing queda fuera de esta evidencia.
