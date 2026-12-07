# Launcher y plantilla de programación — #38

`manage.py run_recurrence` obtiene corte UTC del reloj al ejecutar y llama al
registro transaccional de **PR389/#41**, ya integrado, no al detector solo de
candidatos. Reutiliza su implementación canónica, locks y episodios; si falta
`recurrence.registration` en una imagen incompleta, falla cerrado. Es independiente del transporte.

Desde `services/problems`, con PostgreSQL y entorno privado real ya configurados:

```text
uv run --frozen python manage.py run_recurrence
```

| Variable | Propósito/formato |
|---|---|
| `SECRET_KEY`, `DATABASE_URL`, `ALLOWED_HOSTS` | Entorno estricto del servicio; PostgreSQL obligatorio |
| `EMPRESA_ID` | Empresa fija confiable del stack, referencia opaca sin espacios/NUL |
| `PATTERNS_POLICY` | Identificador de política soportada por el registro |
| `PATTERNS_THRESHOLD` | Decimal ASCII positivo, hasta nueve dígitos y dentro de las cotas del registro |
| `PATTERNS_WINDOW_DAYS` | Decimal ASCII positivo en días, mismas cotas y fecha inicial calculable |

El proceso admite el `.env` privado del servicio según [dotenv](dotenv.md), sin
secretos predeterminados o valores en código/argumentos.
No acepta empresa/corte por payload, header, argumento o flag de confirmación;
`PATTERNS_COMPANY_REF` no elige otro stack. Solo imprime cantidades creadas,
vinculadas y cerradas. Error implica rollback y salida no exitosa. El reloj del
sistema debe estar sincronizado. No reconstruye estados históricos ni modifica
la política conservadora de cierre/episodios del registro #41.

La [plantilla CronJob suspendida](../deploy/recurrence-cronjob.yaml.template) es
un artefacto del servicio para revisión de Plataforma, **no un despliegue**. Los
marcadores `${NOMBRE}` son referencias a resolver por el operador, sin defaults:
`PATTERNS_JOB_NAME`, `PATTERNS_JOB_NAMESPACE`, `PATTERNS_CRON_SCHEDULE`,
`PATTERNS_JOB_IMAGE` (imagen con digest inmutable que incluya PR389),
`PATTERNS_JOB_CONFIGMAP`, `PATTERNS_JOB_SECRET`, `PATTERNS_JOB_CPU_REQUEST`,
`PATTERNS_JOB_MEMORY_REQUEST`, `PATTERNS_JOB_CPU_LIMIT`, `PATTERNS_JOB_MEMORY_LIMIT`.
ConfigMap/Secret suministran los nombres de entorno necesarios sin escribir sus
valores privados en la plantilla. Revisar recursos/cuotas con #94. No usa token
de service account, privilegios o filesystem escribible del contenedor. Mantiene
concurrencia Forbid y sin retries ocultos del Job; un tick nuevo reevalúa con #41.

`suspend: true` se conserva hasta disponer del emisor/canal/contexto aceptados.
El [perfil local opt-in](../deploy/recurrence-local.values.yaml) fija la política
adoptada por Problems a propuesta de Incidencias: N=3, T=7 días, servicio exacto,
cada cinco minutos. No modifica los defaults del chart ni activa otro entorno.
La ventana es `(corte - 7 días, corte]` por created_at UTC; se cuentan incidentes
distintos de una empresa, no reintentos. Es una recurrencia de servicio que debe
investigarse, no una causa común confirmada.

Incidencias ya propone su publicador en [PR504](https://github.com/help-chair/help-chair/pull/504),
relacionado con #444. Lee COMPANY_REF: el responsable del aprovisionamiento debe
inyectarle el mismo identificador confiable de EMPRESA_ID del receptor. Esta
contribución se adapta a su interfaz, sin renombrar variables ni modificar su
código. El subject es incidents.incident.observed. Sin affected_service no hay
observación válida; la gestión del registro pendiente corresponde al productor.

Para ensayar el render del perfil desde la raíz, añadir a la invocación de Helm
`-f services/problems/deploy/recurrence-local.values.yaml`, junto a los valores
privados/públicos del laboratorio. Los secretos se suministran por referencias,
no por valores en argumentos o manifiestos versionados. Tras verificar identidad,
ACL, recursos JetStream y publicador real, la activación local explícita es
`--set recurrence.suspend=false`. Nunca aplicar ese cambio a empresa-demo ni a un
contexto compartido desde esta guía. Este PR no instala Kubernetes ni un cron local.

Faltan la integración/confirmación del productor y el recorrido real completo;
no se cierra #38 por tener el perfil renderizado. La configuración de brokers,
CNI y despliegues ajenos se conserva y cualquier dependencia se registra en #38.

## English

Scheduler launcher generates a UTC cut and invokes canonical #41 registration
under an outer durable transaction. Without that dependency it fails closed.
The independent CronJob template stays suspended, has no frequency/N/T defaults,
and refers to externally managed configuration/secrets. Nothing is deployed.
