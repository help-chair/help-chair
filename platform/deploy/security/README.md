# Escaneos de seguridad — #355

Se ejecutan con `make` desde la raíz (o con el job `platform/deploy/Jenkinsfile.security`). Los reportes quedan en `.security-reports/`.

| Comando | Qué revisa | Falla cuando |
|---|---|---|
| `make security-deps` | `pip-audit` de los 6 servicios y `npm audit --omit=dev` del frontend | Hay una vulnerabilidad conocida (npm: severidad alta o crítica) |
| `make security-images IMAGE_TAG=<sha>` | Trivy sobre las 7 imágenes de GHCR | Hay una vulnerabilidad CRITICAL sin justificar en `.trivyignore` |
| `make security-zap TARGET_URL=http://<ns>.<ip>.sslip.io` | OWASP ZAP baseline (escaneo pasivo) | ZAP reporta un fallo; las advertencias solo se archivan |

ZAP solo corre contra `*.sslip.io`, `*.testing.help-chair.com` o `localhost`, nunca contra producción.

## Excepciones

Si un hallazgo crítico no se puede corregir todavía, se agrega a `.trivyignore` con su motivo, quién lo aprobó y cuándo se revisa. Una línea sin motivo hace fallar el pipeline.

## Requisitos del agente

`uv`, `node`/`npm` y `trivy` (o `podman`/`docker`, con el que se usa la imagen de Trivy y la de ZAP). La imagen actual de Jenkins trae `uv`, pero **no** `node`, `trivy` ni motor de contenedores: hay que agregarlos o usar un agente que los tenga antes de ejecutar el job.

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

`make security-deps` se ejecutó el 2 de diciembre de 2026: sin vulnerabilidades conocidas en los 6 servicios ni en el frontend. Trivy y ZAP **no se han ejecutado todavía** (necesitan un motor de contenedores, imágenes publicadas en GHCR y el ambiente de testing).
