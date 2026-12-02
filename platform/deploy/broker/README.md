# Broker seguro para Problemas y KB

El modo seguro es optativo y reutiliza un único NATS por stack. Conserva el
modo anterior cuando no se selecciona. Requiere imágenes de Accesos y Eventos
que incluyan los clientes TLS de esta contribución, además de la imagen Problems
con `provision_observations`. KB no incorpora consumidor asíncrono.

`nats.conf` es configuración pública sin claves privadas. Debe suministrarse al
runtime junto con certificados administrados fuera del repositorio; no basta
con cambiar `nats://` por `tls://`. El servidor verifica y mapea certificados de
cliente y exige TLS desde el inicio. Ver la
[documentación oficial de NATS](https://docs.nats.io/learn/security/encryption).

La cuenta LEGACY conserva los flujos Accesos/Eventos con identidades diferentes;
Accesos publica `access.>`, y Eventos administra JetStream de esa cuenta y consume
sus flujos. OBSERVATIONS está aislada, sin imports/exports: solo la identidad
del productor puede publicar el subject configurado. El consumidor lee/pull/ACK
sin administrar recursos; el aprovisionador administra esa cuenta. No añadir
flujos ajenos a OBSERVATIONS sin revisar sus permisos.

Suministrar una CA y credenciales aisladas por empresa. El SAN DNS del servidor
debe cubrir el destino utilizado: `broker` en Compose/Helm o
`host.containers.internal` en el Plan B local. Los SAN DNS de clientes coinciden
con los usuarios de `nats.conf`. No reutilizar claves entre identidades.

## Arranque y operación

- [Compose y Plan B](../local/README-observations.md).
- [Helm](../helm/stack/README.md).
- [Comandos Problems](../../../services/problems/docs/broker-deployment.md).

Primero suministrar configuración privada y persistencia; después migraciones,
broker, aprovisionamiento verificado, consumidor y, cuando corresponda, registro
de recurrencias. Helm requiere completar el Job antes de activar el consumidor;
Compose declara esa dependencia y Plan B requiere operación secuencial manual.
El CronJob Helm permanece suspendido hasta configurar N/T/política/frecuencia.

Una transición de cuentas no migra datos históricos. Conservar streams y
volúmenes existentes y definir su migración antes de activar. No ejecutar dos
aprovisionadores simultáneos. Para revertir, detener primero el consumidor y
volver a imágenes/configuración compatibles, conservando los volúmenes. No usar
reset, borrar streams ni retirar la CA de conexiones activas como rollback.

## Verificación local de esta contribución

Ejecutada el 1 de diciembre de 2026, con datos y certificados efímeros:

| Comprobación | Resultado |
|---|---|
| TLS de clientes | 21 pruebas Accesos y 23 Eventos |
| Consumidor, aprovisionamiento y scheduler | 33 pruebas con PostgreSQL 16 aislado |
| NATS 2.11 real | mTLS, cuentas, rechazo sin certificado, pull/ACK, prohibición de publicación desde consumidor, aprovisionamiento repetido y persistencia tras reinicio |
| Flujos existentes en NATS real | Accesos publica, Eventos recibe y publica en JetStream |
| Helm | 8 combinaciones lint/render, comprobaciones de cuatro ambientes y cinco configuraciones negativas |
| Compose | Fusión con podman-compose 1.6.0 y comprobación privada de servicios y dependencias |
| Generador local | Comprobación base y segura; seis pruebas de configuración |
| Permisos Plan B | Dos pods efímeros rootless comprobaron init, propietario y modo 0400 usando Python stdlib |
| Imagen Problems | Construcción correcta, UID 10001, comando presente y `.env` ausente |

Estas verificaciones no acreditan un despliegue completo en Kubernetes, Jenkins,
la emisión real desde Incidencias, ni autorización de operaciones de negocio.
Los ensayos del mecanismo de permisos Plan B usaron una imagen Python local;
no constituyen un arranque completo de las cuatro plantillas de producto.
Los registros locales no contienen credenciales y no se incorporan al producto.
