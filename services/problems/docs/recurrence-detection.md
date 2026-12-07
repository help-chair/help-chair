# Candidatos de recurrencia — aporte parcial de #38

El detector consulta la proyección local integrada y devuelve candidatos;
no crea problemas, episodios ni vínculos. La política `exact-service-v1`, adoptada por Problems para el perfil N=3/T=7,
agrupa por igualdad exacta del servicio afectado, sin normalizar mayúsculas.
No acredita una causa raíz común ni el recorrido operativo de consumidores.

El [registro local #41](registration.md) es una operación separada: recalcula esta
proyección bajo el mismo bloqueo y registra problemas/episodios/vínculos atómicamente.
No importa ni confía en el archivo JSON de candidatos como evidencia externa.

El operador suministra empresa, umbral N, ventana T en días, política y corte UTC
explícitos. No hay N/T predeterminados ni se configura un scheduler.
La ventana es `(as_of - T, as_of]` según fecha de alta del incidente; también
excluye observaciones recibidas después del corte. Los incidentes distintos se
cuentan desde la proyección deduplicada, nunca por número de mensajes o eventos.
Los candidatos se ordenan por servicio y las referencias por su valor numérico.

El detector comparte con la ingesta el bloqueo transaccional PostgreSQL de la
empresa. Espera su commit antes de consultar y no cambia el estado de dominio.
La empresa debe proceder del contexto confiable del operador; este comando no
autentica al operador ni implementa un consumidor, broker o confirmación de entrega.

`manage.py detect_patterns` requiere `--as-of` (UTC con sufijo Z) y `--output`.
Lee del entorno real `PATTERNS_COMPANY_REF` (empresa), `PATTERNS_THRESHOLD`
(entero decimal positivo), `PATTERNS_WINDOW_DAYS` (entero decimal positivo) y
`PATTERNS_POLICY` (política soportada). Todos son obligatorios. La configuración privada del servicio admite .env;
no se versionan valores secretos. El perfil local opt-in documenta N=3/T=7.

El resultado contiene referencias locales sensibles: se crea exclusivamente con
permisos 0600, sin sobrescribir archivos existentes ni seguir symlinks existentes.
Solo se imprime el total de candidatos; los errores del comando usan un mensaje
fijo sin datos de entrada. El resultado se mantiene fuera de Git y de evidencias.

El comando original `manage.py observe_incident <archivo> --verified-input`
importa una observación individual desde un operador confiable. Exige además
`PATTERNS_PRODUCER` (origen de Incidencias), sin valor por defecto. El indicador
es una confirmación explícita del operador, no autenticación de la entrada.
El loader original limita el archivo a 65536 bytes, rechaza claves JSON repetidas,
constantes no finitas y UTF-8 inválido; la ingesta valida después el perfil.
Solo imprime el resultado de ingesta y preserva su deduplicación transaccional.
No existe loader de lotes ni comando `ingest_observations` en la fuente original.

Las pruebas preparadas cubren umbral, bordes temporales, recepción tardía,
separación de empresas/servicios, orden, parámetros inválidos, bloqueo real y CLI.
Ejecutar `make lint` y `make test` con PostgreSQL y entorno privado explícito.
