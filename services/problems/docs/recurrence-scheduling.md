# Launcher y plantilla de programación — #38

`manage.py run_recurrence` obtiene corte UTC del reloj al ejecutar y llama al
registro transaccional de **PR389/#41**, no al detector solo de candidatos. Esta
contribución no incluye código/commits de PR389: mientras falte
`recurrence.registration`, falla cerrado sin crear problemas. Tras integrar #41,
usa el código canónico y sus locks/episodios. Es independiente del transporte.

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

Sin valores predeterminados, `.env` automático ni secretos en código/argumentos.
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

`suspend: true` se conserva hasta configuración/aceptación explícita. No se eligen
N, T, patrón o frecuencia ni se instalan tareas locales. `exact-service-v1` sigue
siendo candidato de servicio, **no causa común acordada**. Faltan acuerdo con
Incidencias, imagen con #41, activación y recorrido en testing; no completa #38.

## English

Scheduler launcher generates a UTC cut and invokes canonical #41 registration
under an outer durable transaction. Without that dependency it fails closed.
The independent CronJob template stays suspended, has no frequency/N/T defaults,
and refers to externally managed configuration/secrets. Nothing is deployed.
