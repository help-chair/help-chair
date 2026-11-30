# Configuración privada con .env

Desde la carpeta del servicio, crear una copia privada de la plantilla:

```bash
cp .env.example .env
chmod 600 .env
```

Completarla con un editor privado. Solo `.env.example` se versiona, con nombres
y asignaciones vacías. No publicar `.env`, su contenido, volcados de configuración,
salida de `inspect` ni comandos con valores secretos. No ejecutar `source .env`.

Django y Gunicorn leen exclusivamente `.env` junto a `manage.py`, aunque se
invoquen desde otra carpeta. Usan django-environ sin sobrescribir variables ya
inyectadas por CI o el contenedor. Sin archivo siguen aceptando ese entorno;
una variable obligatoria ausente/vacía impide arrancar sin revelar su valor.
El build de estáticos no carga `.env`. Git y el contexto de build lo excluyen.

Escribir una asignación `NOMBRE=valor` por línea y comentarios en líneas separadas;
se admiten valores entre comillas simples o dobles. No se admiten espacios alrededor
del nombre o `=` ni valores multilínea. Eliminar o dejar comentadas las variables
opcionales no configuradas: una asignación vacía no equivale a una variable ausente.
Las líneas inválidas producen un error saneado, sin registrar su contenido.

SECRET_KEY, DATABASE_URL y ALLOWED_HOSTS son obligatorias. Las operaciones
autenticadas requieren además JWKS_URL, JWT_ISSUER y EMPRESA_ID del stack real.
Compose exige también POSTGRES_USER, POSTGRES_PASSWORD y POSTGRES_DB coherentes
con DATABASE_URL. PostgreSQL sigue siendo obligatorio; no hay fallback SQLite.
La contraseña de una URI debe codificarse como componente URL si contiene
caracteres reservados. No copiar claves privadas de Accesos a este servicio.

Para ejecutar Django directamente, DATABASE_URL usa el host/puerto accesibles
desde WSL. Para Compose, usa el hostname de la BD del servicio y el puerto 5432.
Consultar los nombres y puertos específicos en el README; al cambiar de modo,
ajustar la configuración privada. El archivo `.env` no configura variables de Make.

Compose utiliza `.env` para interpolación y su bloque `environment` suministra
únicamente las variables declaradas a cada contenedor; no copia el archivo a la
imagen. Desde la carpeta del servicio, con el proveedor oficial Docker Compose
y su conexión privada al motor Podman configurados:

```bash
"$COMPOSE_PROVIDER" --env-file .env -f compose.yaml config --quiet
"$COMPOSE_PROVIDER" --env-file .env -f compose.yaml up --build -d
```

Usar `config --quiet` para validar sin imprimir secretos. No usar proveedores que
expandan credenciales en argumentos de procesos. En ejecución directa con Podman,
`--env-file .env` inyecta el archivo privado sin incluir valores en los argumentos.
Las pruebas deben usar configuración y archivos privados de ensayo, nunca la BD
operativa. El Compose compartido de Plataforma conserva sus nombres prefijados;
este flujo utiliza el Compose propio del servicio, sin modificar otros módulos.
