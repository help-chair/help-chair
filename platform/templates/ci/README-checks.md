# Verificaciones aisladas por componente — aporte parcial #88

CLI Linux independiente para lint/test de los siete perfiles del aporte original.
No requiere el módulo de decisión de publicación, Jenkins o una política GHCR.
No expone fases build, push o cleanup de imágenes. Refs #88.

```bash
python3 -m unittest discover -s platform/templates/ci -p test_checks.py -v
python3 platform/templates/ci/checks.py knowledge lint
python3 platform/templates/ci/checks.py knowledge test
```

Requiere Git para uv/Make del servicio, Python 3.12, uv, GNU Make y motor OCI
operativo (Podman preferido; Docker alternativo mediante CI_CONTAINER).
Frontend requiere Node/npm y sus pruebas Vitest. Se respetan locks con uv frozen;
no se ejecuta setup, crea/copia/carga .env ni cambia dependencias de servicios.
El runner rechaza un .env preexistente en el directorio del componente.

Cada test backend crea PostgreSQL 16 privado con nombre aleatorio, puerto aleatorio
ligado a loopback y contraseña efímera. Usa solo el recurso de su invocación y
lo retira en finally junto con volúmenes anónimos. SIGTERM interrumpe hijos y
activa limpieza; caída abrupta del agente requiere retirar sus recursos externos.
No ejecutar prune global ni usar bases del operador.

Events usa TimescaleDB sobre PostgreSQL 16, fijado por digest en el helper:
sus migraciones requieren esa extensión. Los demás backends mantienen la imagen
PostgreSQL genérica. La imagen comprobada ofrece PostgreSQL 16.16 y TimescaleDB
2.32.2; no se omiten sus migraciones ni pruebas para usar un motor incompatible.

SECRET_KEY, DATABASE_URL y ALLOWED_HOSTS son explícitos en el entorno del ensayo.
JWKS_URL, JWT_ISSUER y EMPRESA_ID también se generan en memoria para el bootstrap
de pruebas de identidad, sin heredar configuración o secretos del operador.
El hostname JWKS efímero bajo .invalid no es un emisor ni servidor real: las
suites deben usar su transporte/JWKS de ensayo; no acredita una conexión a Accesos.
No se proporciona una identidad para ejecutar el servicio fuera de las pruebas.

Solo se hereda la lista de herramientas/cachés del helper safe_env original.
No se transmite credencial GHCR ni configuración runtime del operador al motor;
los seis campos de ensayo y la contraseña de PostgreSQL se redactan de la salida.
No imprimir entorno, DSN o logs crudos. Las excepciones CLI usan mensaje fijo.
La lista de entorno no es un sandbox de archivos ni una barrera frente a código
de PR: un Makefile puede leer archivos del host o recursos que se le monten.
Esta herramienta se ejecuta por un operador con código revisado y runner confiable
procedente de una rama protegida. Requiere agente efímero aislado, de un ejecutor,
HOME/cachés privados y sin credenciales de producción, authfiles GHCR o sesiones
gh accesibles; tampoco un daemon privilegiado compartido con trabajos no confiables.
No habilita forks privilegiados. Confianza y selección de agentes/credenciales
de jobs Jenkins se configuran fuera de este código y siguen pendientes.

La cobertura JSON temporal se reduce a un resumen numérico, incluso ante fallo
de suite cuando existe reporte; reporte ausente o vacío falla. Se conserva el
umbral del servicio. Los tests offline cubren limpieza, fallo, cobertura,
redacción, rechazo de .env/fases de publicación e inyección explícita.
No acreditan Jenkins, adopción de los otros cinco componentes o publicación.
Events requiere TimescaleDB; PostgreSQL genérico no ofrece esa extensión.
QA local en export del commit c495baba: nueve pruebas offline, lint y 453 pruebas
Problems, lint y 333 Knowledge. En otro export con solo los catorce archivos KB
de activación 6e3f082, lint y 372 pruebas Knowledge; los seis campos de ensayo
permiten ese bootstrap. Exports, cachés, almacenamiento OCI y recursos privados
se retiraron. Esta evidencia no equivale a Jenkins o ejecución del stack completo.
