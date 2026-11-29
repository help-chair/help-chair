# Recepción JetStream — #38

El [perfil #36](../../../contracts/messages/incidents-problems/README.md), la
[ingesta](recurrence-ingestion.md) y el [detector](recurrence-detection.md) se
reutilizan sin modificar su contrato, modelos, migraciones o deduplicación.
No se añade REST ni se hereda el `AllowAny` provisional del CRUD. El transporte
usa el cliente oficial `nats-py`, acotado en pyproject/lock/exports del servicio.
No importa código de Incidencias ni lee su base.

## Confianza: requisito previo, no acuerdo acreditado

`consume_observations` requiere un broker confiable con TLS handshake-first,
certificado de servidor verificado por CA/hostname y certificado cliente privado.
El broker debe autenticar mediante mTLS **y mapear** el certificado del cliente
a la identidad y cuenta aislada del stack (`verify_and_map` o equivalente revisado).
El certificado de Problems autentica al receptor, **no al productor del mensaje**.

La autorización del productor depende de una ACL de publicación exclusiva para
la identidad autenticada de Incidencias en el subject exacto configurado. Problems
solo necesita consultar el stream/consumer, solicitar entregas, recibir su inbox
y confirmar ACK; no publicar mensajes de dominio ni crear/alterar recursos.
La cuenta debe corresponder a `EMPRESA_ID`, sin imports, puentes, mirrors o sources
que permitan otros productores/empresas. Proteger también claves/roles de operador.
Una cabecera, `origin`, subject o payload por sí solos **no autentican** al emisor.

Estas son condiciones propuestas de provisionamiento que Plataforma e Incidencias
deben revisar. El cliente no inspecciona ACL/account del servidor: comprobar
stream/consumer no demuestra esas condiciones. **No habilitar en un broker real
hasta verificar cuenta, mapeo de certificados y ACL**. No hay flag que simule esa
verificación, credenciales predeterminadas ni adopción automática del BROKER_URL
inseguro del Compose histórico. El arranque de la API no inicia este comando.
Las pruebas locales con credenciales sintéticas no prueban la infraestructura real.

## Comando receptor

Con entorno privado real y esquema migrado, ejecutar desde `services/problems`:

```text
make consume-observations
```

Todas estas variables son obligatorias al invocar el consumidor:

| Nombre | Propósito/formato |
|---|---|
| `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS` | [Entorno estricto del servicio](../README.md), PostgreSQL |
| `EMPRESA_ID` | Empresa fija del stack, referencia opaca 1–64 caracteres sin espacios/NUL |
| `OBSERVATIONS_NATS_URL` | Una URL TLS con hostname/puerto explícitos, sin credenciales, path, query o fragmento |
| `OBSERVATIONS_NATS_SUBJECT` | Subject exacto aprobado, tokens alfanuméricos/guion/underscore separados por puntos, sin wildcards |
| `OBSERVATIONS_NATS_STREAM` | Nombre del stream previamente provisionado, 1–64 caracteres alfanuméricos/guion/underscore |
| `OBSERVATIONS_NATS_CONSUMER` | Nombre del consumer durable pull existente, mismo formato |
| `OBSERVATIONS_TLS_CA` | Ruta absoluta a CA pública confiable del servidor |
| `OBSERVATIONS_TLS_CERT` | Ruta absoluta al certificado cliente Problems |
| `OBSERVATIONS_TLS_KEY` | Ruta absoluta a clave privada legible solo por propietario/grupo autorizado, sin escritura de grupo ni acceso de otros |

Valores del proceso o gestor de secretos; sin `.env` automático ni ejemplos de
secretos/configuración. Certificados y claves se montan privadamente fuera del
repositorio/contexto de build/imagen/argumentos/logs. CA/certificado también pueden
revelar nombres privados. Linux/WSL requerido; no acredita ACL de Windows nativo.
La clave se monta legible en ejecución mediante el gestor de secretos, sin prompt
de passphrase; una clave cifrada que requiera contraseña interactiva falla cerrado.

Antes de suscribirse se comprueba: stream FILE/LIMITS del único subject exacto,
sin sources/mirror y tamaño máximo positivo de hasta 64 KiB; consumer pull durable
con filtro único exacto, ACK explícito, payload completo, ack_wait/max_deliver
positivos y un mensaje pendiente máximo. El comando **solo se vincula** a esos
recursos: no configura stream, consumer, ACL, cuentas o retención. Capacidad,
replicación, ack_wait, reintentos/retención y alertas son responsabilidad de
Plataforma; se deben dimensionar al tiempo real de persistencia.

Se comprueban subject y metadata de entrega; headers del mensaje se ignoran.
El contexto empresa procede del stack y productor de la vinculación confiable
del canal a Incidencias, nunca de headers/payload. JSON limitado/requerido,
claves duplicadas/no finitos y empresa/origen inválidos se rechazan por los
validadores existentes. La persistencia corre en hilo propio, `atomic(durable=True)`:
solo tras su commit exterior se envía `ack_sync`. Perder ACK deja reentrega segura
por deduplicación. Fallo de BD, conflicto, mensaje inválido o ACK fallido detienen
el comando **sin confirmar la entrega fallida**. No se borra ni sobrescribe evidencia.

El broker reentrega según su política finita preconfigurada. Al agotarla, se
necesitan alertas y conciliación/reproceso del operador antes de caducar la retención;
no hay DLQ ni descarte `term` automático. Un supervisor puede reiniciar el comando;
no instala ese supervisor. Sin reconexión automática a destinos descubiertos.
SIGTERM/SIGINT espera el procesamiento en curso; timeouts de conexión/ACK acotados.
Errores del CLI y callback NATS se sanean sin imprimir excepciones o payload.

No configura emisor, scheduler o creación de problemas. Es independiente del
registro #41. Faltan acuerdos y recorrido real en testing; no completa toda #38.

## English

Explicit JetStream receiver using the official client and mTLS, bound to existing
resources. Producer trust requires server-side account mapping and exclusive
publish ACLs, which the client cannot inspect. No default broker/configuration,
REST route, automatic provisioning, or ACK before the outer PostgreSQL commit.
