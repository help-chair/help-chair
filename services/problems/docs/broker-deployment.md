# Despliegue del consumidor de observaciones

La API, el consumidor y el registro de recurrencias son procesos separados de
la misma imagen Problems. KB continúa como API y PostgreSQL propio. Esta entrega
no habilita permisos de negocio ni implementa el emisor de Incidencias.

## Configuración privada

El `.env` privado del servicio o el entorno inyectado debe suministrar la
configuración Django, identidad de empresa y las entradas `OBSERVATIONS_*` de
`.env.example`. Las rutas TLS son absolutas; las claves deben ser legibles por
el UID del proceso y nunca por otros usuarios. Montar certificados al ejecutar,
sin incorporarlos a la imagen. No versionar ni imprimir `.env`, claves o DSN.

`OBSERVATIONS_NATS_URL` exige `tls://`, hostname y puerto explícitos, sin
credenciales embebidas. La CA debe verificar el hostname; el servidor exige
mTLS y TLS desde el inicio. La configuración compartida está en
[`nats.conf`](../../../platform/deploy/broker/nats.conf).

Las cuentas NATS separan los flujos existentes de Accesos/Eventos del canal de
observaciones. Los SAN DNS de los certificados deben coincidir con las
identidades declaradas en ese archivo. Cada stack debe tener sus propias claves
y CA de confianza; las identidades del archivo son nombres técnicos, no claves.
Mantener OBSERVATIONS dedicada a este flujo. Sus permisos de lectura/pull/ACK
abarcan esa cuenta; no reutilizarla para otros consumidores sin revisar ACL.

## Secuencia

1. Preparar BD/migraciones, Secrets, certificados y broker persistente.
2. Ejecutar `make provision-observations` con el certificado exclusivo del
   aprovisionador. Solo un aprovisionador debe operar sobre estos recursos a la
   vez; no ejecutar Helm y Compose contra el mismo broker simultáneamente.
3. El comando crea únicamente recursos ausentes y comprueba los existentes.
   Capacidad y retención se configuran mediante `OBSERVATIONS_MAX_BYTES` y
   `OBSERVATIONS_MAX_AGE_SECONDS`; el tiempo de ACK y límite de entregas mediante
   `OBSERVATIONS_ACK_WAIT_SECONDS` y `OBSERVATIONS_MAX_DELIVER`. Deben ser positivos;
   la capacidad debe admitir al menos un mensaje de 65 536 bytes. Una diferencia
   detiene el comando: no corrige ni elimina datos automáticamente.
4. Ejecutar `make consume-observations` con la identidad del consumidor. Esta
   identidad no administra recursos ni publica observaciones de dominio.
5. Ejecutar `python manage.py run_recurrence` con N/T/política explícitos. La
   programación Helm permanece suspendida hasta configurar esos acuerdos.

El consumidor confirma después del commit PostgreSQL. Una reentrega reutiliza
la deduplicación existente. Mensajes inválidos no reciben ACK; monitorizar los
intentos agotados y gestionar su recuperación mediante operación autorizada.

El cambio a cuentas nuevas no migra streams históricos. Conservar los datos
anteriores y planificar la transición antes de activar TLS en un stack existente.
Se necesitan imágenes de Accesos/Eventos que incluyan el transporte TLS de esta
misma contribución; cambiar únicamente la URL de imágenes antiguas no funciona.

Ver [Compose](../../../platform/deploy/local/README-observations.md) y
[Helm](../../../platform/deploy/helm/stack/README.md) para la configuración
completa. Renderizar YAML no demuestra despliegue en Kubernetes ni un recorrido
real desde Incidencias; ambos requieren comprobación en el entorno destino.
