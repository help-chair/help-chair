# Registro transaccional de recurrencias — #41

Completa el registro local sobre el [almacenamiento canónico PR310](episode-storage.md)
y el [detector #38](recurrence-detection.md), sin cambiar modelos, migraciones o
contratos. La función `recurrence.registration.register` recalcula la proyección
propia; no recibe JSON de candidatos ni adopta problemas manuales. Usa los modelos
ingleses `Problem` y `ProblemIncident` existentes, con referencias externas de texto.

## Reglas de registro

La política explícita `exact-service-v1` conserva la población y ventana de #38:
igualdad exacta de servicio por empresa, altas en `(as_of - T días, as_of]` y primera
recepción `<= as_of`. Es un candidato, no prueba de causa común. Política, N/T y
frecuencia operativos siguen pendientes de acuerdo; no hay valores predeterminados.

Al alcanzar N incidentes admisibles distintos crea un problema con `origin=patron`
y un episodio; vincula todos sus incidentes por ID. Título y descripción indican
candidato pendiente de investigación. Estado registrado/prioridad media proceden
del modelo canónico, no de una severidad inferida; responsable vacío, sin autor
ficticio. Un episodio activo se reutiliza ante reintentos, ventanas solapadas o
cambios N/T. Se amplía con cada incidente admisible nuevo, incluso si el nuevo N
no se alcanza de nuevo. No se retiran vínculos al caducar la ventana ni se cambian
campos editados por soporte. `resuelto` sigue activo hasta `cerrado`.

Identidad: empresa confiable + política + servicio, nunca N/T/as_of. Se reutilizan
unicidades de patrón, episodio activo, número de episodio y pertenencias del esquema
integrado. Cada observación queda en un solo episodio. Se comprueba coherencia de
empresa/servicio, pertenencia, problema y referencia del vínculo. Un vínculo manual
ya válido del mismo problema se reutiliza; no se adopta otro problema/empresa. Una
pertenencia inconsistente falla sin sobrescribirse. Estas garantías presuponen la
ingesta validada, no escrituras directas arbitrarias en las tablas.

## Cierre y tiempo

`Problem` no tiene fecha de cierre. El registro no usa `updated_at`/`resolved_at`
como tal. Bloquea las filas reales, observa su estado confirmado y toma el reloj
UTC del proceso **después** del bloqueo. Ese instante de primera observación del
cierre se guarda como frontera conservadora, separada del corte histórico `as_of`.
Se observa cierre incluso sin candidatos, sin abrir sucesor en esa evaluación.

Un sucesor necesita N altas estrictamente posteriores a la frontera y dentro de
su ventana: incidentes antiguos, igualdad o recepción tardía no lo recrean.
Se pueden excluir incidentes entre cierre real y primera observación: es una regla
conservadora propuesta, no una fecha inferida. `opened_at` es el corte que justificó
la apertura. Se rechazan cortes futuros, retroceso de evaluación por patrón y del
reloj real frente a su última observación. No reconstruye estados históricos.

Una reapertura observada de cualquier episodio cerrado falla hasta conciliación
humana, incluso si existe sucesor; no crea un segundo activo. Sin historial no se
detectan cambios de estado intermedios nunca observados. Un reloj de sistema
incorrecto requiere intervención operativa, sin tolerancias inventadas.

## Atomicidad y comando

Snapshot, problema, episodio, vínculos y evidencia se escriben en un solo `atomic`.
El advisory lock por empresa de la ingesta/detección protege primeros inserts;
el lock de fila `Problem` serializa frente a su edición. Escritores que combinen
ingesta y edición deben respetar orden empresa → problema. Una excepción revierte
toda la evaluación. Un retorno dentro de otro `atomic` no confirma su commit externo
ni autoriza ACK: el transporte futuro necesita commit confirmado/`on_commit`.

Tras `make migrate`, desde `services/problems` con entorno real privado:

```text
uv run --frozen python manage.py register_patterns --as-of <corte-UTC> --verified-input
```

Requiere las variables del [servicio](../README.md): `SECRET_KEY`, `DATABASE_URL`
PostgreSQL y `ALLOWED_HOSTS`; además `PATTERNS_COMPANY_REF` (empresa confiable),
`PATTERNS_POLICY` (política soportada), `PATTERNS_THRESHOLD` y `PATTERNS_WINDOW_DAYS`
(enteros decimales ASCII positivos de hasta nueve dígitos; fecha inicial calculable).
El núcleo limita N/T a enteros positivos de 32 bits. No crea/carga `.env` ni añade
secretos o defaults de configuración. El corte requiere formato UTC con sufijo Z.

`--verified-input` reconoce operación confiable, no autentica empresa u operador.
El contexto debe proceder del stack, nunca de un payload no verificado. Solo imprime
cantidades `created`, `linked` (vínculos de dominio nuevos), `closed`; reutilizar un
vínculo añade evidencia sin aumentar `linked`. Errores fijos sin driver/payload.
Restringir acceso al comando/BD. No añade REST, JWT, consumidor, broker, scheduler,
UI o despliegue; tampoco acredita integración real con Incidencias o aislamiento RLS.

Pruebas críticas PostgreSQL: umbral, reintento, cambios N/T, empresas/servicios,
rollback, carreras de primer registro/sucesor, locks de ingesta/estado, cierre real
frente a corte histórico, no reutilización de evidencia y guardas de consistencia.
Ejecutar `uv run --frozen pytest -o addopts= -q tests/test_registration.py` con entorno
privado para esa selección; no sustituye la suite completa ni evidencia de Jenkins.

## English

The trusted operator tool recomputes local N/T candidates under one PostgreSQL
transaction/company lock and creates or reuses one problem episode, linking incident
IDs once. Closed episodes use a real observation boundary after row locking, separate
from the historical cut; successors require new evidence. Existing canonical storage
is unchanged. No transport authentication, scheduler or real Incidents integration.
