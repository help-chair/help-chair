# Runbook: qué hacer si la plataforma falla

## Objetivo

Diagnosticar y recuperar la plataforma de testing y su CI cuando algo deja de responder, sin depender de una sola persona. Relacionado con el issue #364. Complementa `docs/runbooks/deploy-testing.md` (sección 9) y `docs/runbooks/jenkins.md`.

Hoy solo existe el entorno **testing**. Este runbook no cubre producción, que todavía no existe.

## 1. No hay conexión con Kubernetes

El entorno testing es una VM de Google Cloud llamada `hc-testing` (zona `us-central1-a`) con k3s. Revisa en este orden:

1. **¿La VM está encendida?** Plataforma puede apagarla para ahorrar costos. Para encenderla (requiere permisos sobre la VM):

make testing-up

Después hay que restablecer el túnel IAP y comprobar que el nodo y los servicios estén disponibles.
2. **¿El túnel IAP sigue abierto?** Debe permanecer abierto mientras se usa `kubectl`:

gcloud compute start-iap-tunnel hc-testing 6443 --local-host-port=localhost:6443 --zone us-central1-a

3. **¿`KUBECONFIG` apunta al archivo correcto?** Es el archivo que dio Plataforma para tu equipo.
4. Comprueba el acceso:

kubectl get namespaces
kubectl get pods -A


No apagues testing mientras otro equipo esté haciendo pruebas sin avisarle (`make testing-down`).

## 2. Los pods no inician o un servicio no responde

kubectl -n <namespace> get pods
kubectl -n <namespace> describe pod <nombre-del-pod>
kubectl -n <namespace> logs <nombre-del-pod>


Causas frecuentes:

| Síntoma | Qué revisar |
|---|---|
| `CreateContainerConfigError` | Falta el Secret del servicio. Problems y Knowledge necesitan un Secret externo (`problems-secret`, `knowledge-secret`) con `SECRET_KEY`, `POSTGRES_PASSWORD` y `DATABASE_URL`. |
| La imagen no se descarga | Que la etiqueta exista en GHCR y que el clúster tenga permiso para descargarla. |
| El servicio no responde | Estado de los pods, Service, Ingress y logs de la aplicación. |
| Una actualización reciente falló | Revertirla: ver `docs/runbooks/rollback.md`. |

## 3. Jenkins no arranca o no responde

Jenkins corre en contenedor con el perfil `ci` (hoy local, en `http://localhost:8090`; moverlo a una VM depende de la decisión D-19).

1. Estado: `docker compose -f platform/deploy/local/compose.yaml --profile ci ps`
2. Errores de arranque: `docker compose -f platform/deploy/local/compose.yaml --profile ci logs jenkins` y busca `SEVERE`.
3. Si el log dice `Failed ConfigurationAsCode.init`, el error está en `platform/deploy/jenkins/casc.yaml` (por ejemplo, una sangría mal puesta). Como `casc.yaml` se copia dentro de la imagen, tras corregirlo hay que reconstruir con `up -d --build jenkins`.
4. Si dice que el puerto 8090 ya está ocupado, hay otro Jenkins o programa usándolo: identifícalo con `docker ps -a` antes de detener nada.
5. Si Jenkins levanta pero no escanea el repositorio, revisa que `GITHUB_USER` y `GITHUB_TOKEN` del `.env` sean válidos y que el token esté aprobado por la organización.

## Antes de escalar

Registra el servicio afectado, la fecha, el mensaje de error y los pasos que lo provocaron (sin contraseñas ni tokens). Después escala a Plataforma.

## Validación del runbook

Las secciones 1 y 2 reúnen procedimientos ya descritos en `deploy-testing.md` y **no se han ejecutado paso a paso en el clúster real**. La sección 3 se comprobó localmente. Antes de darlo por válido, una persona de otro equipo debe seguirlo y registrar el resultado en el issue #364.