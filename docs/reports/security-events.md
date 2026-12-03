# Informe de seguridad: Events

## Alcance y fecha

- **Fecha:** 2026-12-02
- **Issue:** #339, “Seguridad de Eventos: auditoría de dependencias e imagen”.
- **Práctica ITIL v4:** Information Security Management.
- **Alcance local:** dependencias de `services/events` y revisión estática de su [Dockerfile](../../services/events/Dockerfile).
- **Fuera del alcance local:** escaneo Trivy de la imagen publicada y OWASP ZAP contra `testing`; requieren coordinación con Plataforma.
- **Entorno de auditoría:** Windows, Python 3.12.16, uv 0.13.9 y pip-audit 2.10.1.

Los resultados reflejan las fuentes de vulnerabilidades disponibles durante esta ejecución; no garantizan la ausencia de vulnerabilidades futuras ni sustituyen el análisis de la imagen construida.

## Auditoría de dependencias

`requirements.txt` contiene las dependencias de ejecución fijadas. `requirements-dev.txt`, exportado desde `uv.lock`, contiene las dependencias de ejecución y desarrollo.

Comandos ejecutados desde `services/events`:

```text
uv run pip-audit --version
pip-audit 2.10.1

uv run pip-audit --strict -r requirements.txt
No known vulnerabilities found

uv run pip-audit --strict -r requirements-dev.txt
No known vulnerabilities found
```

Ambos comandos finalizaron con código `0`. No se aplicaron excepciones ni ignores. En esta auditoría no se encontraron vulnerabilidades conocidas en los archivos examinados.

Versiones relevantes fijadas en `uv.lock`:

| Dependencia | Versión |
|---|---:|
| Django | 5.2.19 |
| Django REST Framework | 3.18.3 |
| djangorestframework-simplejwt | 5.5.1 |
| PyJWT | 2.15.1 |
| cryptography | 50.0.2 |
| pip-audit | 2.10.1 |

El objetivo `make audit` ejecuta la auditoría estricta de `requirements-dev.txt`, que incluye el conjunto de ejecución. En entornos sin `make`, el comando equivalente es `uv run pip-audit --strict -r requirements-dev.txt`.

## Revisión estática del Dockerfile

Revisado: [services/events/Dockerfile](../../services/events/Dockerfile).

- Usa dos etapas (builder y runtime), ambas basadas en la etiqueta `python:3.12-slim`.
- La etiqueta es mutable: la base **no está fijada por digest**. No se afirma que la imagen esté libre de vulnerabilidades de sistema operativo.
- El contenedor final cambia al usuario no privilegiado `app` (UID/GID 10001).
- La instalación de producción usa `requirements.txt`, con versiones fijadas; el export actual no incluye hashes.
- `SECRET_KEY=build-only` solo se establece para ejecutar `collectstatic` durante la construcción. No se encontró una clave real en el Dockerfile.

## Trivy: imagen publicada

**Estado: pendiente de escaneo externo; no es un resultado limpio.**

No se ejecutó Trivy: el ejecutable no está disponible localmente. Docker tampoco está disponible. Podman está instalado, pero no pudo conectarse a su socket/máquina, por lo que no se pudo inspeccionar ni construir una imagen local.

El workflow [publish-images.yml](../../.github/workflows/publish-images.yml) publica imágenes con etiquetas basadas en el SHA de GitHub. Antes de escanear `ghcr.io/help-chair/hc-events`, Plataforma debe confirmar el tag o digest inmutable que corresponde a la imagen desplegada y proporcionar acceso al registro o ejecutar el escaneo en su pipeline. No se usó la etiqueta implícita `latest`.

## OWASP ZAP baseline: entorno `testing`

**Estado: pendiente de coordinación; no se ejecutó ZAP.**

ZAP no está disponible localmente y no se encontró una ejecución configurada en los workflows revisados. Plataforma debe proporcionar una instancia activa de `testing`, la URL autorizada y el procedimiento de ejecución del baseline. No se escanearon objetivos sin autorización.

## Hallazgos, remediaciones y pendientes

| Área | Hallazgo/resultado | Estado | Acción |
|---|---|---|---|
| Dependencias de ejecución | pip-audit 2.10.1 no encontró vulnerabilidades conocidas en `requirements.txt`. | Verificado | Repetir en las siguientes actualizaciones del lock. |
| Dependencias de desarrollo | pip-audit 2.10.1 no encontró vulnerabilidades conocidas en `requirements-dev.txt`. | Verificado | Mantener `make audit` en el flujo de desarrollo/CI. |
| Dockerfile | Base `python:3.12-slim` sin digest inmutable; usuario final no privilegiado; sin secretos reales identificados. | Revisión estática completada; imagen no escaneada | Revisar el pin por digest con la versión/digest que recomiende Plataforma y el resultado de Trivy. |
| Imagen GHCR | Trivy no disponible y no se pudo conectar al motor Podman local. | Bloqueado, no aprobado | Plataforma debe facilitar un digest/tag y ejecutar o habilitar Trivy. Registrar sus hallazgos antes de cerrar este criterio. |
| Entorno `testing` | No hay URL/autorización ni ejecución local de ZAP. | Bloqueado, no aprobado | Coordinar con Plataforma la URL objetivo autorizada y adjuntar el resultado del baseline. |

## Estado de aceptación

- **Dependencias:** verificado; cero vulnerabilidades conocidas reportadas por pip-audit en los dos archivos auditados.
- **Trivy y ZAP:** pendientes; no se puede concluir que la imagen o el servicio desplegado estén libres de hallazgos.
- **Reporte:** creado con resultados, límites de la auditoría y acciones pendientes.

La issue no debe considerarse completamente satisfecha hasta registrar los resultados de Trivy y ZAP, o vincular cada bloqueo/hallazgo pendiente a su seguimiento y justificación acordados con Plataforma.
