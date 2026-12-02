# Plantilla de puesta en marcha — #88

Completar los campos entre `<...>` con los datos del entorno. Esta plantilla
es una lista operativa; no configura Jenkins por sí misma. Nunca sustituir
campos con tokens o contraseñas dentro del repositorio o del PR.

## Datos del entorno

| Dato | Sustituir por |
|---|---|
| URL Jenkins | `<URL_HTTPS_JENKINS>` |
| Responsable de configurar Jenkins | `<RESPONSABLE>` |
| Agente confiable de publicación | `<NOMBRE_AGENTE>` |
| Agente aislado para PR | `<NOMBRE_AGENTE_PR>` |
| Motor disponible en publicación | `<podman_o_docker>` |
| Versión de Python | `<VERSION_3_12>` |
| Versiones Node/npm | `<VERSIONES_FRONTEND>` |
| Registro | `ghcr.io/help-chair` |
| Credencial del repositorio | `github-readonly` |
| Credencial de publicación username/password | `ghcr-push` |
| Usuario de GHCR | `<USUARIO_GITHUB_AUTORIZADO>` |
| Permiso del token privado de GHCR | `write:packages` |
| Visibilidad de paquetes | `<PUBLICA_O_PRIVADA>` |

Guardar el token exclusivamente en Jenkins Credentials o en el `.env` privado
de administración que alimenta JCasC. La plantilla existente es
[`platform/deploy/jenkins/.env.example`](../../deploy/jenkins/.env.example):
copiarla fuera de Git y completar localmente JENKINS_URL, usuarios, contraseñas,
GITHUB_TOKEN y GHCR_TOKEN. Los valores vacíos son obligatorios, no defaults.
No enviar esos archivos como evidencia.

## Aplicación

1. Construir/aplicar la imagen Jenkins con el `plugins.txt` del PR.
2. Aplicar `casc.yaml` con la configuración privada del entorno.
3. Comprobar que existen los siete jobs y que descubren ramas, PR y tags.
4. Configurar herramientas y motor OCI en el agente indicado. CI_CONTAINER
   permite seleccionar Podman/Docker; sin esa variable se detecta el motor.
5. Aplicar separación de agentes y acceso a credenciales en Jenkins; anotar
   aquí únicamente la referencia a esa configuración: `<REFERENCIA_POLITICA>`.
6. Validar los Jenkinsfiles y ejecutar la matriz siguiente tras integrar el PR.

## Registro de aceptación

Sustituir cada celda cuando exista evidencia. No adjuntar logs sin sanear.

| Componente | Build PR: sin imagen | Build develop y SHA | Tag propio y SemVer | Cobertura | Digest GHCR |
|---|---|---|---|---|---|
| events | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |
| access | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |
| requests | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |
| incidents | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |
| problems | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |
| knowledge | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |
| frontend | `<URL_BUILD>` | `<URL_BUILD_SHA>` | `<URL_BUILD_TAG>` | `<PORCENTAJE>` | `<DIGEST>` |

- Fallo de lint detiene build/push: `<URL_BUILD_FALLIDO>`.
- Fallo de pruebas detiene build/push: `<URL_BUILD_FALLIDO>`.
- Tag ajeno/inválido no publica: `<URL_BUILD>`.
- Imagen SHA/SemVer corresponde al mismo digest: `<REFERENCIA_VERIFICACION>`.
- Sin latest, secretos en artefactos o authfiles persistentes: `<REFERENCIA_VERIFICACION>`.

Marcar Done y SOLVED únicamente después de completar y verificar los criterios.
