# Auditoría de seguridad — Servicio `access`

## Objetivo

Documentar los resultados de las pruebas de seguridad estática, de dependencias, de imagen OCI y de análisis dinámico (DAST) ejecutadas sobre el microservicio `access` (`services/access`, imagen `ghcr.io/help-chair/hc-access`) el 2 de diciembre de 2026, junto con las remediaciones aplicadas.

## Resumen ejecutivo

| Herramienta | Alcance | Resultado inicial | Resultado tras remediación | Estado |
| --- | --- | --- | --- | --- |
| `pip-audit` | Dependencias Python (`requirements.txt`) | 0 vulnerabilidades | 0 vulnerabilidades | Aprobado |
| `Trivy` | Imagen OCI (`debian 13.8` + `/opt/venv`) | 1 secreto `HIGH`, 1 vuln `HIGH` parcheable, 53 `HIGH` sin parche upstream | 0 secretos, 0 `HIGH`/`CRITICAL` parcheables | Aprobado |
| `OWASP ZAP baseline` | API activa (`DEBUG=false`, puerto `8002`) | 0 `High`, 2 `Medium`, 6 `Low`, 3 `Info` | 0 `High`, 0 `Medium`, 0 `Low`, 1 `Info` (`67 PASS`) | Aprobado |

## Detalle de hallazgos y remediaciones

### 1. Auditoría de dependencias (`pip-audit`)

Se ejecutó `pip-audit` sobre el entorno resuelto desde `uv.lock` / `requirements.txt` (29 paquetes instalados, incluyendo `django 5.2.19`, `djangorestframework 3.18.3`, `djangorestframework-simplejwt 5.5.1`, `cryptography 50.0.2`, `pyjwt 2.15.1` y `gunicorn 27.0.1`). No se detectaron vulnerabilidades conocidas.

### 2. Escaneo de imagen OCI y secretos (`Trivy`)

1. **Exposición de llave privada de desarrollo (`HIGH` — Secret):** Trivy detectó `/app/build/jwt-dev.pem` (`AsymmetricPrivateKey`) dentro de la imagen porque el directorio `build/` local no estaba excluido en `.dockerignore`.
   * **Remediación:** Se incorporó `build` a `services/access/.dockerignore`.
2. **Paquete del sistema base desactualizado (`HIGH` — `CVE-2026-124851`):** `libzstd1` (`1.5.7+dfsg-1`) contaba con actualización de seguridad en Debian 13 (`1.5.7+dfsg-1+deb13u1`).
   * **Remediación:** Se añadió `apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*` en la etapa final de `services/access/Dockerfile`.
3. **Vulnerabilidades sin parche upstream (`53 HIGH` en `debian 13.8`):** Corresponden a paquetes base del sistema (`util-linux`, `ncurses`, `libsqlite3-0`, `openssl`, `systemd`, `perl-base`, `libacl1`) en estado `affected` / `fix_deferred` sin actualización publicada por Debian. Se documentan como riesgo aceptado hasta la publicación oficial del parche y se filtran en CI con `--ignore-unfixed`.

### 3. Análisis dinámico web (`OWASP ZAP baseline`)

Se ejecutó `zap-baseline.py` contra un contenedor de `ghcr.io/help-chair/hc-access:dev` configurado con `DEBUG=false`, migraciones aplicadas y catálogo inicial cargado (`make seed`).

1. **Swagger UI expuesto fuera de desarrollo (`Medium` / `Low`):** `/api/docs/` permanecía accesible con `DEBUG=false`, cargando hojas de estilo y scripts externos desde `cdn.jsdelivr.net` sin atributo `integrity` (alertas `90003` SRI y `10017` Cross-Domain JS) y emitiendo la cookie `csrftoken` sin `HttpOnly` (`10010`).
   * **Remediación:** Se restringió `/api/docs/` en `config/urls.py` (`swagger_ui_view`) para responder `404` cuando `DEBUG=False`, manteniendo `/api/schema/` disponible para validación de contrato.
2. **Cabeceras HTTP defensivas faltantes (`Medium` / `Low`):** Faltaban `Content-Security-Policy` (`10038`), `Permissions-Policy` (`10063`), `Cross-Origin-Embedder-Policy` (`90004`), `Cross-Origin-Resource-Policy` (`90004`) y directivas `Cache-Control: no-store`.
   * **Remediación:** Se implementó `config.security.SecurityHeadersMiddleware` en `config/security.py` y se registró en `MIDDLEWARE` (`config/settings.py`), estableciendo `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`, `Permissions-Policy`, `Cross-Origin-Embedder-Policy: require-corp`, `Cross-Origin-Opener-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin` y `Cache-Control: no-store`.
3. **Verificación automatizada:** Se añadió `services/access/tests/test_security_headers.py` (`171 passed`, `92%` de cobertura global) y se repitió el escaneo ZAP con resultado de `0 High`, `0 Medium` y `0 Low` (únicamente `10049 Non-Storable Content` de nivel informativo por `Cache-Control: no-store`).
