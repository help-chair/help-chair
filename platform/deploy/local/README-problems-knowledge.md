# Entorno del proceso de Problems y Knowledge

Configuración propia de las APIs problems/knowledge y sus PostgreSQL en el
Compose base. El modo de observaciones y el Plan B se documentan por separado.
Esta guía no acredita arranque real, despliegue o cumplimiento operativo completo.

Los nombres de la tabla existen por cada prefijo PROBLEMS_ y KNOWLEDGE_.
Los valores proceden de un `.env` privado o gestor privado; no se versionan
valores, ejemplos, secretos o URLs con credenciales. Usar `--env-file` con la
ruta del archivo privado para interpolación Compose; los contenedores reciben
solo las variables declaradas. Los servicios también admiten su `.env` privado
local junto a `manage.py`; no montarlo ni copiarlo dentro de las imágenes.
No imprimir entorno, config resuelto o argumentos con secretos como evidencia.

| Sufijo del nombre de proceso | Destino | Propósito y formato | Obligatoriedad |
|---|---|---|---|
| SECRET_KEY | API: SECRET_KEY | Cadena privada Django no vacía | Siempre al arrancar API |
| DATABASE_URL | API: DATABASE_URL | URL PostgreSQL válida con usuario, contraseña y base explícitos | Siempre al arrancar API |
| ALLOWED_HOSTS | API: ALLOWED_HOSTS | Lista de hosts separada por comas | Siempre al arrancar API |
| JWKS_URL | API: JWKS_URL | URL HTTP/HTTPS confiable terminada en /.well-known/jwks.json; sin credenciales, query o fragmento | Al activar la validación JWT del módulo |
| JWT_ISSUER | API: JWT_ISSUER | Emisor exacto de Accesos, cadena no vacía | Al activar la validación JWT del módulo |
| EMPRESA_ID | API: EMPRESA_ID | Identificador de empresa coherente con el claim del stack | Al activar la validación JWT del módulo |
| POSTGRES_USER | BD: POSTGRES_USER | Nombre de rol PostgreSQL no vacío | Siempre antes del entrypoint oficial |
| POSTGRES_PASSWORD | BD: POSTGRES_PASSWORD | Contraseña privada no vacía | Siempre antes del entrypoint oficial |
| POSTGRES_DB | BD: POSTGRES_DB | Nombre de la base no vacío | Siempre antes del entrypoint oficial |

La URL se administra fuera de Git y debe concordar con las tres variables de su
BD. Las APIs se conectan por problems-db o knowledge-db y puerto interno 5432;
los puertos publicados en el host son conexiones distintas. No copiar valores
entre módulos ni cambiar credenciales de volúmenes existentes automáticamente.

Las expresiones de Compose reenvían vacío si falta un nombre. Así se puede
renderizar la configuración de otros equipos sin exigir valores propios.
El runtime de las APIs exige SECRET_KEY, DATABASE_URL y ALLOWED_HOSTS; los tres
nombres JWT se reenvían en ambos módulos para su activación explícita, sin
afirmar que esa activación ya esté integrada.

## Guardas de arranque de las BD propias

La imagen oficial PostgreSQL aporta defaults internos para usuario/base vacíos
y puede reutilizar un volumen ya inicializado. La guarda POSIX de cada BD propia
exige los tres nombres antes de delegar a docker-entrypoint.sh; solo informa
nombres, sin valores, eval o trazas. Conserva el command heredado y evita esos
defaults incluso antes de reutilizar un volumen existente.

Los healthchecks heredados ya consultan POSTGRES_USER y POSTGRES_DB del contenedor;
no se cambia el anchor. Revisar por separado la transición de credenciales de
volúmenes existentes, sin resetear, borrar datos o rotar valores por este archivo.
El Compose base conserva la configuración original de los demás equipos.
El Plan B actualizado exige Secrets externos para Problems/Knowledge y el modo
opt-in de observaciones añade mTLS; consultar [su guía](README-observations.md).

Pruebas con Python 3, PyYAML y /bin/sh, desde la raíz:

```bash
python3 -m unittest discover -s platform/deploy/local -p test_module_process_environment.py -v
```

Prueban la guarda real con campos ausentes/vacíos y un delegado de ensayo; no
resuelven entorno, imprimen valores o levantan contenedores. El cotejo externo
debe confirmar que el árbol YAML restante coincide exactamente con la base.
Para validar el proveedor, usar `--env-file` privado y `config` con captura privada;
no guardar su salida resuelta en logs o artefactos públicos. Cualquier prueba real
de dos BD nuevas debe usar puertos efímeros y volúmenes propios autorizados.
