# Flujo del sitio público: registro, verificación y activación (#152, #158)

Cómo funciona en el frontend el alta de una empresa, desde la landing hasta el primer inicio de sesión del administrador, qué falta para probarlo en el clúster de testing y quién lo hace.

- Diseño del flujo: [`docs/REGISTRO-EMPRESA.md`](../../../docs/REGISTRO-EMPRESA.md)
- Contrato del gateway: [`contracts/gateway/openapi.yaml`](../../../contracts/gateway/openapi.yaml)
- Contrato de Accesos (`/activate`): [`contracts/access/openapi.yaml`](../../../contracts/access/openapi.yaml)
- Capturas: [`home.png`](home.png), [`reg_mi_empresa.png`](reg_mi_empresa.png), [`entrar_mi_empresa.png`](entrar_mi_empresa.png), [`estado-aprovisionando.png`](estado-aprovisionando.png), [`estado-error-aprovisionamiento.png`](estado-error-aprovisionamiento.png), [`estado-listo.png`](estado-listo.png)

## 1. Rutas y endpoints

| Sitio                   | Ruta                | Pantalla                           | Llama a                                                                                    |
| ----------------------- | ------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------ |
| `BASE_DOMAIN`           | `/registro`         | `features/public/RegisterPage.tsx` | `GET /api/public/v1/subdomains/{subdomain}/availability` y `POST /api/public/v1/companies` |
| `BASE_DOMAIN`           | `/verificar?token=` | `features/public/VerifyPage.tsx`   | `POST /api/public/v1/companies/verify`                                                     |
| `BASE_DOMAIN`           | `/estado/:id`       | `features/public/StatusPage.tsx`   | `GET /api/public/v1/companies/{id}/status` con `X-Tracking-Token`                          |
| `BASE_DOMAIN`           | `/entrar`           | `features/public/EnterPage.tsx`    | `POST /api/public/v1/lookup`                                                               |
| `<empresa>.BASE_DOMAIN` | `/activar?token=`   | `features/desk/ActivatePage.tsx`   | `POST /api/access/v1/activate`                                                             |

Todas las llamadas usan rutas relativas desde `src/api/public.ts` y `src/api/access.ts`. La API pública nunca recibe el JWT de la sesión.

## 2. Recorrido del usuario

1. **Registro (`/registro`).** Captura empresa, subdominio y administrador. Revisa la disponibilidad del subdominio mientras se escribe y valida los campos antes de enviar. Si el gateway responde 202, guarda el `tracking_token` en `sessionStorage` (solo en esa pestaña) y abre `/estado/:id`.
2. **Verificación (`/verificar`).** El administrador abre el enlace del correo. El token se lee una sola vez, se quita de la URL y se envía por `POST` (aunque React ejecute el efecto dos veces en `StrictMode`). Si ese navegador hizo el registro, pasa directo al progreso; si no, muestra que el correo quedó verificado y que llegará el enlace de activación.
3. **Progreso en tiempo real (`/estado/:id`).** Muestra:
   - el subdominio de la empresa y una insignia con el estado: **Pendiente**, **Aprovisionando**, **Listo**, **Error** o **Suspendida**;
   - una barra de avance (`role="progressbar"`): 25 % pendiente, 60 % aprovisionando, 100 % listo; en error se queda en 60 % y en rojo;
   - los cuatro pasos, con el actual marcado con `aria-current="step"`:

   | `status` del gateway   | Registro recibido | Correo verificado | Creando tu help desk | Listo para activar |
   | ---------------------- | ----------------- | ----------------- | -------------------- | ------------------ |
   | `pending_verification` | ✓                 | en curso          | pendiente            | pendiente          |
   | `provisioning`         | ✓                 | ✓                 | en curso             | pendiente          |
   | `error`                | ✓                 | ✓                 | **falló**            | pendiente          |
   | `active`               | ✓                 | ✓                 | ✓                    | ✓                  |

   Bajo «Creando tu help desk» se listan **bases de datos, servicios del help desk y cuenta del administrador inicial** (lo que hace el aprovisionador, según `docs/ARCHITECTURE.md`). El gateway solo informa el estado general (`provisioning`), no cuál de esos sub-pasos va en curso, así que se muestran sin marcar uno; se palomean todos al llegar a `active`. Ver la sección 8.

   **Cómo se mantiene al día** (`useEstadoAlta` en `StatusPage.tsx`):

   | Situación                               | Qué hace                                                                                                                    |
   | --------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
   | `pending_verification` o `provisioning` | Consulta cada 3 s (`POLL_MS`)                                                                                               |
   | `error`                                 | Sigue consultando cada 30 s (`POLL_ERROR_MS`): cuando Plataforma reintenta a mano, la página muestra el avance sin recargar |
   | `active` o `suspended`                  | Deja de consultar                                                                                                           |
   | Pestaña oculta                          | No consulta; al volver a la pestaña consulta de inmediato                                                                   |
   | Sin red, 5xx o tiempo agotado           | Reintenta con espera creciente (6 s, 12 s… hasta 30 s) y lo dice en pantalla                                                |
   | «Consultar ahora»                       | Consulta en el momento                                                                                                      |

   Al pie se ve «Última actualización hace X s». Si el aprovisionamiento pasa de **10 minutos** (`LIMITE_APROVISIONAMIENTO_MS`) aparece un aviso de que tarda más de lo normal, con el **folio** (el `id` de la solicitud) para soporte. Si el alta queda en `error`, la pantalla muestra:
   - el `message` del gateway, o un texto por omisión;
   - el folio con un botón «Copiar folio»;
   - una indicación de que la página se actualizará sola cuando Plataforma reintente.

4. **Redirección al subdominio.** Con `active`:
   - **Plan B sin SMTP** (`activation_link` presente): cuenta 5 s y lleva sola a `https://<empresa>.BASE_DOMAIN/activar?token=…`. El usuario puede quedarse con «Quedarme aquí».
   - **Operación normal:** el enlace de activación llega por correo y la pantalla ofrece el botón de entrada directa «Entrar a mi help desk» (`url`).
   - Solo se redirige a URLs `<subdominio>.BASE_DOMAIN` (`isTenantUrl` en `src/config/runtime.ts`). Si la API devolviera otro dominio, no se redirige.
5. **Activación (`/activar` en el subdominio).** El administrador define su contraseña, que debe tener de 12 a 128 caracteres según la política del contrato de Accesos; los requisitos se marcan en vivo. El token se quita de la URL al abrir la página. Al activar, cuenta 5 s y lleva al inicio de sesión del mismo subdominio.
6. **Entrar (`/entrar`).** Busca la empresa por correo corporativo o por subdominio y redirige con la misma validación de dominio.

## 3. Errores y cómo se muestran

| Situación                            | Pantalla                  | Qué ve el usuario                                                                 |
| ------------------------------------ | ------------------------- | --------------------------------------------------------------------------------- |
| 409 subdominio ocupado               | Registro                  | Error en el campo Subdominio                                                      |
| 422 con `fields`                     | Registro                  | Cada error en su campo (`company.name`, `admin.email`, …) y el `detail` general   |
| 400 token inválido, usado o expirado | Verificación / Activación | Explica el motivo y ofrece volver al registro o pedir un enlace nuevo             |
| 400 con `campos.password`            | Activación                | Error en el campo Contraseña                                                      |
| 404 en el estado                     | Progreso                  | Deja de consultar: «No encontramos este registro» y enlace a registrarse de nuevo |
| 429                                  | Todas                     | Mensaje de espera; el progreso respeta `Retry-After`                              |
| Sin red, 5xx o tiempo agotado (15 s) | Todas                     | Mensaje claro; el progreso reintenta con espera creciente (6 s, 12 s… hasta 30 s) |
| `status: error`                      | Progreso                  | `message` del gateway, folio copiable y consulta cada 30 s hasta que se reintente |
| Aprovisionamiento de más de 10 min   | Progreso                  | Aviso de demora con el folio para soporte; sigue consultando                      |

El cliente (`src/api/client.ts`) entiende el formato de error del gateway (`{code, detail, fields}`) y el de los servicios (`{codigo, detalle, campos}`).

## 4. Seguridad

- Los tokens de `/verificar` y `/activar` son de un solo uso: se envían una vez y se quitan de la URL (`clearQuery`) para que no queden en el historial ni se reenvíen al recargar.
- Solo el `tracking_token` vive en `sessionStorage`; la contraseña nunca se guarda y se borra del estado al activar.
- Las redirecciones a otro host se validan contra `BASE_DOMAIN` (sin redirección abierta).
- El JWT no viaja a `/api/public` (`src/api/client.ts`).

## 5. Contrato: nombres en inglés

El frontend sigue `contracts/gateway/openapi.yaml` tal como está en `develop`: `available`/`reason`, `company`/`admin`/`accepts_terms`, `tracking_token`, `status` (`pending_verification`, `provisioning`, `active`, `suspended`, `error`), `message`, `activation_link` y errores `{code, detail, fields}`.

> **Para el Equipo 7:** el commit `a5d609c` («expone rutas de Eventos en el contrato del gateway») tradujo al inglés todos los campos del contrato. Dejó rastros de traducción automática (el esquema `HighEndCompany` por «AltaEmpresa», y descripciones que todavía dicen `estado`, `disponible` o `activa`), y `docs/REGISTRO-EMPRESA.md` sigue con los nombres en español. Si el cambio no era intencional y se revierte, hay que actualizar `src/api/public.ts` y sus usos.

## 6. Cómo probarlo

**Pruebas automáticas** (`src/features/public/PublicSite.test.tsx`, `src/features/desk/ActivatePage.test.tsx`, `src/api/public.test.ts`):

```bash
cd frontend
npm test
```

**Activación de punta a punta en local.** El gateway todavía no existe, pero la activación ya se puede probar contra el servicio real de Accesos:

1. Crea `platform/deploy/local/compose.override.yaml` (es solo para tu máquina: no lo subas):

   ```yaml
   services:
     access:
       environment:
         PROVISIONER_TOKEN: token-solo-para-local
   ```

2. Levanta Accesos con ese ajuste, desde la raíz del repositorio (usa `docker compose` si no tienes Podman):

   ```bash
   podman compose -p help-chair -f platform/deploy/local/compose.yaml -f platform/deploy/local/compose.override.yaml up -d access
   ```

3. Crea al administrador inicial, como lo hará el aprovisionador:

   ```bash
   curl -s -X POST http://127.0.0.1:8002/internal/v1/bootstrap-admin \
     -H "Authorization: Bearer token-solo-para-local" \
     -H "Content-Type: application/json" \
     -d '{"nombre":"Ana Ruiz","correo":"ana@acme.com"}'
   ```

   Copia el `token_activacion` de la respuesta. Solo se entrega una vez.

4. En otra terminal: `cd frontend && npm run dev`. Abre `http://localhost:5173/activar?site=desk&token=<token_activacion>`, define la contraseña y entra con `ana@acme.com`. `site=desk` hace falta porque en local `BASE_DOMAIN` es `localhost`, que es el sitio público.
5. Repetir el mismo token debe mostrar «El enlace no es válido, ya se usó o expiró».

`/registro`, `/verificar`, `/estado` y `/entrar` no se pueden probar de punta a punta hasta que exista el gateway (sección 7).

## 7. Qué falta para verlo funcionando en testing (configuración externa)

| #   | Qué                                      | Quién                 | Detalle                                                                                                                                                                                                                                                                                             |
| --- | ---------------------------------------- | --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | **Implementar el gateway**               | Equipo 7 (Plataforma) | `platform/gateway` solo tiene README y `.env.example`. Debe exponer `/api/public/v1` según el contrato, enviar los correos y pedir el aprovisionamiento al verificar.                                                                                                                               |
| 2   | **Frontend desplegado en el clúster**    | Plataforma            | Un Deployment de `hc-frontend` con `BASE_DOMAIN=<IP>.sslip.io` (manifiesto en `frontend/DEPLOYMENT.md`, sección 6). **Ojo:** el Ingress del chart envía `/` al puerto **8080** del Service `frontend`; el Service del manifiesto de ejemplo usa el **80**. Exponlo en 8080 o ajusta uno de los dos. |
| 3   | **Ruta `/` del stack hacia el frontend** | Plataforma            | En `values-testing.yaml`: `global.baseDomain: <IP>.sslip.io` y `frontend.externalName: <service>.<namespace>.svc.cluster.local`. Sin esto, `https://<empresa>.<IP>.sslip.io/activar` no carga el frontend.                                                                                          |
| 4   | **Ingress del dominio público**          | Plataforma            | `<IP>.sslip.io` → frontend en `/` y gateway en `/api/public`. El chart del stack solo crea el Ingress del subdominio de cada empresa.                                                                                                                                                               |
| 5   | **`PROVISIONER_TOKEN` en Accesos**       | Plataforma + Equipo 2 | Secreto por stack que comparten el aprovisionador y Accesos. Hoy no está en `templates/secrets.yaml`; si falta, `bootstrap-admin` responde 401 a todos.                                                                                                                                             |
| 6   | **Correo**                               | Equipo 7              | En testing Mailpit ya está activo (`mailpit.enabled: true`): el gateway debe enviar por su SMTP. Si no da tiempo, activar el plan B `PUBLIC_SHOW_ACTIVATION_LINK=true`; el frontend ya lo soporta y redirige solo a `/activar`.                                                                     |
| 7   | **DNS**                                  | Nadie                 | Con `sslip.io` no hay que configurar nada: `<IP>.sslip.io` y `<empresa>.<IP>.sslip.io` ya resuelven a la IP de la VM.                                                                                                                                                                               |

Cuando 1 a 6 estén listos, la prueba manual en testing es:

1. Abrir `http://<IP>.sslip.io/registro` y registrar una empresa de prueba.
2. Abrir el correo en Mailpit y seguir el enlace de verificación.
3. Ver el avance en `/estado/:id`.
4. Seguir el enlace de activación, definir la contraseña e iniciar sesión.

## 8. Sub-paso del aprovisionamiento en tiempo real (#158)

`GET /api/public/v1/companies/{id}/status` incluye el campo opcional `provisioning_step` en `CompanyStatus` (`contracts/gateway/openapi.yaml` y `platform/gateway/provisioning/public_services.py`):

```yaml
provisioning_step:
  type: string
  nullable: true
  enum: [databases, services, admin_user]
  description: Sub-paso en curso mientras `status` es `provisioning` (o el que falló en `error`); null en los demás estados.
```

`Subpasos` en `StatusPage.tsx` marca en tiempo real cuál sub-paso va en curso, cuáles terminaron y cuál falló; si el gateway devuelve `null`, muestra la lista general sin inventar avance.
