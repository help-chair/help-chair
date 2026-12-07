# Propuesta de intercambio Incidencias → Problemas (#36)

Estado al 6 de diciembre de 2026: **base v1 aceptada por Incidencias según la
comunicación compartida por Pablo; confirmación final del contexto empresarial
pendiente**. El productor confirmó esquema, ejemplo y diez pruebas, y aceptó el
subject. Problems adopta las reglas siguientes como respuesta a esa comunicación;
esto no acredita un publicador ni una integración operativa. La aceptación final
se registra en [#36](https://github.com/help-chair/help-chair/issues/36).
Revisión de contratos: Incidencias, Problems y los CODEOWNERS de
`contracts/messages` (@DonitaCosmica y @decko67); seguridad/transporte con Plataforma.
ITIL orienta la práctica, sin imponer este mensaje ni campos.

## Fuentes y decisiones

Base de lectura: develop `d68f6592a75cfef639061f6bc8c377a5b76768a1`.
El [sobre común](../event-envelope.json) se reutiliza por `$ref`, sin modificarlo.
La dirección asíncrona Incidencias → Problemas está descrita en
[ARCHITECTURE §5](../../../docs/ARCHITECTURE.md).
[ADR-87](../../../docs/ADR-87-INFRAESTRUCTURA.md) conserva estado de propuesta;
el [Compose](../../../platform/deploy/local/compose.yaml) ya selecciona NATS
con JetStream (sin volumen en local). Esto no prueba ejecución ni entrega durable
ante pérdida del contenedor. El subject aceptado como base por Incidencias es
`incidents.incident.observed`, siguiendo `<origin>.<type>` del sobre; este paquete
no configura el broker.
REST queda para consultas puntuales por contrato, sin nueva ruta de ingesta.

| Dato | Fuente actual | Decisión de este perfil (propuesta) |
|---|---|---|
| `id`, `origin`, `type`, `version` | Sobre común: ID UUID de outbox, servicio y versión | `incident.observed`, origen `incidents`, versión 1; UUID canónico en minúsculas |
| `payload.incident_ref` | [Incident.id](../../incidents/openapi.yaml), entero; [modelo](../../../services/incidents/incidents/models.py) con BigAutoField en settings | Decimal positivo canónico en texto, hasta int64; no `code` legible ni UUID. Cabe en referencia Problems de 64 caracteres |
| `payload.created_at` | Incident.created_at, alta persistida | Copia UTC con `Z`; no se infiere hora real de la interrupción |
| `occurred_at` | Sobre: fecha del hecho | En este tipo el hecho es el registro del incidente, igual a created_at |
| `timestamp` | Sobre: publicación | Primera publicación, UTC con `Z`, igual o posterior al alta; permanece al reintentar |
| `payload.affected_service` | Incident.affected_service, referencia de Eventos de hasta 100 caracteres, permite vacío | Exigir no vacío y sin espacios exteriores; conservar identidad exacta y mayúsculas. Retener para enriquecimiento si falta, sin inventar un servicio |
| `payload.source_event_id` | Incident.source_event_id, texto hasta 64, permite vacío | Opcional: omitir vacío, no asumir UUID ni usarlo para contar incidentes |
| `payload.company_ref` | Contexto confiable del stack: mismo identificador de `EMPRESA_ID`, inyectado al publicador como `COMPANY_REF` (PR504) | El publicador copia la referencia opaca de 1–64 caracteres sin espacios. Debe coincidir con la empresa del receptor; no procede del reportante. No requiere columna en Incident mientras haya un stack por empresa. Confirmación final del productor pendiente |
| `correlation_id` | Sobre común | UUID canónico opcional o null; trazabilidad, sin usarlo como identidad |

[Contrato de Incidencias](../../incidents/openapi.yaml) y modelo actuales no
exponen categoría ni código de error. Ninguno es obligatorio en este v1 ni se
requiere añadirlos para la política de #38: Incidencias propuso y Problems adopta
**tres o más incidentes distintos del mismo servicio en siete días**, separados
por empresa. Es la política `exact-service-v1`: igualdad exacta de
`affected_service`, sin normalizar mayúsculas. Identifica una recurrencia que se
investiga, no una causa raíz común confirmada.

La ventana móvil es `(corte - 7 días, corte]`, con `created_at` UTC como fecha del
alta y `occurred_at` igual a ese instante. Se cuenta `(company_ref, incident_ref)`,
nunca reentregas, `source_event_id` u `occurrence_count`. Una entrega tardía conserva
su fecha original. El subject no cambia por empresa: el aislamiento requiere
cuentas/identidades y ACL del broker verificadas, además de comparar la empresa.

El publicador de Incidencias en [PR504](https://github.com/help-chair/help-chair/pull/504)
ya lee `COMPANY_REF`. Se adapta este perfil a su interfaz: el aprovisionamiento
debe suministrar a esa variable el MISMO identificador confiable de `EMPRESA_ID`,
que Helm deriva de `global.tenantId`. En local procede de configuración privada
del stack. No se pide renombrar su variable ni modificar su implementación.
No se toma del cuerpo de una petición. Un valor ausente/inválido impide emitir
una observación válida. Si falta `affected_service`, Incidencias debe conservar el
registro para completarlo, sin inventar un identificador ni emitir el mensaje
inválido. Las referencias opcionales vacías se omiten.

La implementación del publicador corresponde a Incidencias en
[#444](https://github.com/help-chair/help-chair/issues/444), con PR504 abierto.
Su existencia no acredita integración ni ejecución del recorrido completo. Problems conserva
validación, ingesta y registro propios; no modifica el servicio ni la BD ajenos.
Una evolución futura con categoría/código requerirá sus fuentes y revisión; si
se hacen obligatorios, será una versión incompatible nueva. No derivarlos del
título, prioridad, descripción o categoría de Events sin acuerdo.

No se transmiten personas, texto libre, credenciales ni datos crudos del evento.
[Problemas](../../problems/openapi.yaml) conserva PK int64 y referencias externas
de texto; no se cambia su modelo ni se consulta/importa la BD de otro servicio.
El ejemplo [observed.json](examples/observed.json) contiene solo datos sintéticos
de dominio, no configuración de runtime.

## Consumo propuesto y límites de garantía

1. Autenticar productor y canal del stack; comprobar que la empresa autorizada
   coincide con `payload.company_ref` antes de persistir o contar. La estructura
   no autentica `origin` ni empresa. No se acreditan ACL, firmas, JWT, scopes o
   credenciales de broker; mecanismo concreto y pruebas de aislamiento pendientes.
   D-29 de [DECISIONS](../../../docs/DECISIONS.md) tampoco prueba autenticación
   de mensajería. Un subject o una referencia en el payload no concede permiso.
2. Validar perfil y semántica. Campos desconocidos se rechazan en esta comprobación
   estricta; el sobre tiene `additionalProperties: false` aunque su prosa recomienda
   ignorarlos. No se cambia esa discrepancia compartida. Ampliaciones se revisan
   explícitamente y no se aceptan silenciosamente.
3. Identidad del mensaje: UUID `id` de outbox, registro consumidor duradero por
   (empresa autorizada, productor, id). Reintento conserva TODO el mensaje, incluida
   timestamp; hora de entrega/reintento es metadato de transporte, fuera del sobre.
   Mismo id y contenido: duplicado sin efecto. Mismo id con contenido diferente:
   conflicto, retener y alertar sin sobrescribir ni contar.
4. Identidad del incidente: (empresa autorizada, incident_ref). Nuevo id de mensaje
   para el mismo incidente no suma otro incidente. Si su payload inmutable difiere
   (incluso fuente/servicio), retener conflicto para resolución explícita: este tipo
   no define actualizaciones. Incidente distinto puede compartir source_event_id;
   el contador de Events no demuestra varios incidentes. Un mensaje tardío conserva
   created_at como fecha candidata a ventana T; no se cuenta por fecha de reentrega.
5. Propuesta futura: persistir observación y marca de procesado atómicamente antes
   del ACK. Fallo transitorio: NAK/reintento limitado con backoff; inválido, empresa
   ajena o conflicto: retención segura para revisión, sin bucle infinito. Límites,
   backoff, retención, stream/consumer/ACK y recuperación ante caída requieren
   acuerdo con Plataforma; no se configura ni prueba ninguno en este paquete.

`delivery_relation` compara dos observaciones ya válidas como referencia ejecutable
de esas reglas; no almacena mensajes, no autentica, no deduplica entre procesos y
no implementa DB/ingestor/detector. Mensajes de empresas distintas devuelven
`different-incident`: esto clasifica identidad, **no autoriza su admisión**.
#38 configura la política N=3/T=7 anterior, programación y recorrido operativo;
reutiliza el registro de #41 para crear problemas y vínculos sin duplicarlos.
Este cambio documental no activa consumidores, scheduler ni despliegues. Faltan
la confirmación final del productor sobre el contexto de empresa, su publicador
#444 y la validación del canal/recorrido real; son entregas distintas del contrato.

## Validación reproducible offline

Python 3.12 y `jsonschema` 4.26.0 (incluye `referencing`), reutilizando la herramienta
ya usada en contratos de KB. Preparación opcional en entorno temporal, sin Django,
BD, variables privadas, `.env`, instalaciones globales ni cambios de locks:

```bash
uv run --offline --no-project --with jsonschema==4.26.0 python contracts/messages/incidents-problems/validate.py contracts/messages/incidents-problems/examples/observed.json
uv run --offline --no-project --with jsonschema==4.26.0 python -m unittest discover -s contracts/messages/incidents-problems -p 'test_*.py' -v
```

Requiere paquetes previamente disponibles en caché (o preparar el entorno aparte).
La validación resuelve únicamente el sobre local mediante registro explícito;
no descarga `$ref` ni el metaschema. FormatChecker verifica UUID y un comprobador
local de fechas evita depender de extras opcionales de jsonschema. Se propone
UTC con `T` y `Z` mayúsculas y hasta seis decimales (precisión de Django/Python);
segundos intercalares y precisión mayor se rechazan con diagnóstico saneado,
sin truncarlos. El schema
valida estructura, tipo/origen/versión, límites y campos; código separado comprueba
rango int64, espacios exteriores, igualdad temporal y orden de publicación. No
comprueba reloj real, igualdad con la BD original, identidad empresarial o permisos.
Errores muestran reglas/rutas del schema confiable, nunca valores ni claves del
payload; JSON ilegible, duplicado o no finito falla con diagnóstico saneado.

Las pruebas incluyen ejemplo mínimo y completo, fronteras y negativos por mutación,
compatibilidad con el sobre, rechazo de event.routed, fechas, reintentos y conflictos,
resolución offline y privacidad de errores. No acreditan broker, emisor, transacción,
deduplicación persistente, ACK, seguridad desplegada ni integración real aprobada.
