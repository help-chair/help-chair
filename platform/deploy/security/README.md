# Escaneos de seguridad — #355

Se ejecutan con `make` desde la raíz, con el job **`hc-security`** de Jenkins (`platform/deploy/Jenkinsfile.security`, registrado en `casc.yaml`) o con el workflow **Seguridad** de GitHub Actions (`.github/workflows/security.yml`). Los reportes quedan en `.security-reports/` (artefacto del build o del run).

| Dónde | Cuándo | Qué corre |
|---|---|---|
| GitHub Actions `Seguridad` | Después de cada despliegue exitoso a testing; lunes 06:00 UTC; a mano | Dependencias, Trivy del SHA desplegado y ZAP contra `https://empresa-demo.testing.help-chair.duckdns.org` (ZAP solo tras desplegar o si se da `target_url`) |
| Jenkins `hc-security` | Lunes (solo dependencias); a mano con `IMAGE_TAG` y `TARGET_URL` | Dependencias y Trivy. ZAP necesita un agente con podman/docker |

| Comando | Qué revisa | Falla cuando |
|---|---|---|
| `make security-deps` | `pip-audit` de los 6 servicios y `npm audit --omit=dev` del frontend | Hay una vulnerabilidad conocida (npm: severidad alta o crítica) |
| `make security-images IMAGE_TAG=<sha>` | Trivy sobre las 7 imágenes de GHCR | Hay una vulnerabilidad CRITICAL sin justificar en `.trivyignore` |
| `make security-zap TARGET_URL=http://<ns>.<ip>.sslip.io` | OWASP ZAP baseline (escaneo pasivo) | ZAP reporta un fallo; las advertencias solo se archivan |

ZAP solo corre contra `*.sslip.io`, `*.testing.help-chair.com`, `testing.help-chair.duckdns.org` (y sus subdominios) o `localhost`, nunca contra producción.

## Excepciones

Si un hallazgo crítico no se puede corregir todavía, se agrega a `.trivyignore` con su motivo, quién lo aprobó y cuándo se revisa. Una línea sin motivo hace fallar el pipeline.

## Requisitos del agente

`uv`, `node`/`npm` y `trivy` (o `podman`/`docker`, con el que se usa la imagen de Trivy y la de ZAP). La imagen de Jenkins (`platform/deploy/jenkins/Dockerfile`) trae `uv`, **Trivy 0.76.2** y **Node 22** con checksums fijados; no trae motor de contenedores, por eso ZAP corre en GitHub Actions. Trivy 0.58.1 (la versión anterior) ya no está publicada en GitHub.

## Ejemplo con datos de prueba

Valores de ejemplo para probar el flujo antes de que el clúster esté disponible. **Son de prueba**: cuando el clúster y las imágenes existan, se reemplazan por los reales.

```bash
# Dependencias: no necesita clúster
make security-deps

# Imágenes: IMAGE_TAG de prueba (un SHA falso falla al descargar, pero valida el flujo y las excepciones)
make security-images IMAGE_TAG=0123456789abcdef0123456789abcdef01234567

# ZAP: IP de documentación (203.0.113.10); reemplazar por la IP real de testing
make security-zap TARGET_URL=http://empresa-demo.203.0.113.10.sslip.io
```

| Dato | Valor de prueba | Valor real (cuando exista el clúster) |
|---|---|---|
| `IMAGE_TAG` | `0123456789abcdef0123456789abcdef01234567` | SHA completo publicado en GHCR |
| `TARGET_URL` | `http://empresa-demo.203.0.113.10.sslip.io` | `http://empresa-demo.<IP de testing>.sslip.io` |
| Credencial de GHCR (Jenkins) | `ghcr-push` | La misma, ya configurada por Plataforma |

## Estado

| Escaneo | Última ejecución | Resultado |
|---|---|---|
| `make security-deps` | 2 y 8 de diciembre de 2026 | Sin vulnerabilidades conocidas en los 6 servicios ni en el frontend |
| `make security-images` (Trivy) | 8 de diciembre de 2026, workflow *Seguridad* con `IMAGE_TAG=725375dbad42…` | **0 críticas sin justificar** en las 7 imágenes; `.trivyignore` sin excepciones |
| `make security-zap` | Pendiente | Necesita el ambiente de testing desplegado (el workflow *Desplegar a testing* espera los secrets de GCP) |

Los reportes JSON de cada ejecución quedan en el artefacto `security-reports` del run (30 días).

La primera ejecución real de Trivy sacó a la luz dos fallas, ya corregidas:
- el `GITHUB_TOKEN` no puede leer los paquetes privados de GHCR, así que ahora se usan `GHCR_USER`/`GHCR_TOKEN`;
- `upload-artifact` ignoraba la carpeta oculta `.security-reports/`, que ahora se incluye con `include-hidden-files`.

Además, `scan.sh` distingue un fallo del escaneo de un hallazgo.
