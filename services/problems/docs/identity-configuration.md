# Preparación del contexto de identidad — #255

`config.environment.identity_config()` valida y devuelve el contexto fijo del
integrador JWT. Las variables siguientes son obligatorias **al autenticar**;
`ACCESS_IDENTITY` difiere esa evaluación para conservar el arranque y salud.
Véase [activación y límites](authentication-activation.md), incluido el requisito381.

| Nombre | Propósito y formato |
|---|---|
| JWKS_URL | Destino HTTP(S) confiable con host y puerto válido, terminado en `/.well-known/jwks.json` |
| JWT_ISSUER | Emisor esperado del token, texto no vacío |
| EMPRESA_ID | Empresa fija del stack, texto no vacío |

El destino no admite credenciales, espacios, query ni fragmento. El helper exige
valores explícitos del entorno del proceso: sin defaults, `.env` automático ni
fallback. Ausencia, vacío o formato inválido produce `ImproperlyConfigured` con
el nombre de la variable, sin su valor. El operador debe proteger el destino y
su contexto; el solicitante y las cabeceras JWT no deben elegirlos.

El resultado tiene claves `url`, `issuer` y `company`. No descarga JWKS ni modifica
ajustes Django/DRF, Compose, logging, rutas, errores HTTP o permisos. El inventario
`.env.example` conserva asignaciones vacías; no copiarlo ni cargarlo para ejecutar.
La activación DRF deniega todas las operaciones cuyo permiso siga pendiente.
Visibilidad, autoría y permisos requieren acuerdos; no se acreditan por este helper.

Con entorno privado real y PostgreSQL aislado suministrados, ejecutar `make lint`
y `make test` desde el servicio. Las pruebas usan contexto de ensayo explícito y
comprueban entradas inválidas, ausencia y errores sin valores. Las pruebas de
runtime comprueban que los nombres siguen sin ser obligatorios durante el
arranque y sí lo son al autenticar. El helper es independiente del cliente JWKS y del validador JWT;
no los importa ni requiere que estén integrados. #255 sigue incompleta.
