# Ingesta de eventos por webhook (`X-API-Key`)

Las fuentes de tipo `WEBHOOK` y `SERVICE` registradas en `/sources` pueden autenticar el registro de eventos mediante la cabecera `X-API-Key` usando el token entregado al crear la fuente o al rotar su clave (`hcev_...`)[cite: 6].

## Reglas de autenticación y payload

* **Origen obligatorio:** con `X-API-Key`, el campo `origin` del evento debe ser `SYSTEM` (de lo contrario se rechaza con `422`)[cite: 7].
* **Coincidencia de `source_name`:** si envías `source_name` en el cuerpo, debe coincidir con el nombre de la fuente dueña de la clave (`422` si no coincide)[cite: 7]. Si lo omites, el evento queda asociado automáticamente a la fuente de la clave[cite: 6, 7].
* **Fuentes con clave no aceptan uso solo por nombre:** si una fuente `WEBHOOK` o `SERVICE` tiene clave configurada, enviar `source_name` sin `X-API-Key` responde `422`[cite: 7].
* **Credenciales excluyentes:** no envíes `Authorization: Bearer <jwt>` y `X-API-Key` en la misma petición[cite: 6, 7].
* **Estado de la fuente:** si la fuente está inactiva (`is_active=false`), la clave se rechaza con `401` hasta reactivarla (`PATCH /sources/{id}`)[cite: 6, 7].

## Ejemplo con `curl`

A través del gateway externo (`<tenant>.<baseDomain>/api/events/v1/events`):

```bash
curl -sS -X POST "[https://empresa-demo.help-chair.com/api/events/v1/events](https://empresa-demo.help-chair.com/api/events/v1/events)" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: hcev_tu_clave_aqui" \
  -d '{
    "origin": "SYSTEM",
    "event_type": "WARNING",
    "category": "FAILURE",
    "title": "Uso de disco elevado en nodo-01",
    "message": "La partición /var alcanzó el 90% de uso.",
    "action_required": true,
    "payload": {
      "host": "nodo-01",
      "usage_percent": 90
    }
  }'
```
En llamada directa al servicio interno (:8000/api/v1/events), usa la misma cabecera X-API-Key y cuerpo JSON.
