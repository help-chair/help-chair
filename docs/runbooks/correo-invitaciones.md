# Correo de invitaciones de Accesos

Cómo llegan a una bandeja real las invitaciones que se envían desde **Accesos → Invitar**, y qué hacer si no llegan.

## Cómo funciona

1. El administrador invita a alguien; Accesos crea la cuenta en estado `invitado` y emite un enlace de un solo uso.
2. El enlace se arma con `FRONTEND_URL`, que el chart calcula con el host real de la empresa (`https://<subdominio>.<baseDomain>`).
3. Accesos envía el correo por el SMTP configurado (`EMAIL_HOST`). Si el correo no sale, la respuesta incluye el enlace para copiarlo; con `invitations.returnLink: true` (testing) el enlace se muestra siempre.
4. Desde la tabla de usuarios, **Reenviar** emite un enlace nuevo (el anterior deja de servir) y **Eliminar** quita la invitación.

## Por qué en testing no llega a una bandeja real

Con `mailpit.enabled: true` (valor de `values-testing.yaml`), `EMAIL_HOST` es `mailpit`: un buzón de pruebas dentro del namespace de la empresa. Los correos se pueden ver con:

```bash
kubectl -n <namespace-empresa> port-forward svc/mailpit 8025:8025   # http://localhost:8025
```

## Enviar correos reales (Plataforma)

1. Crear en el namespace de la empresa el Secret con las credenciales del SMTP (las mismas que usa `platform-gateway-env`):

   ```bash
   kubectl -n <namespace-empresa> create secret generic smtp-credentials \
     --from-literal=EMAIL_HOST_USER='<usuario>' \
     --from-literal=EMAIL_HOST_PASSWORD='<contraseña>'
   ```

2. Actualizar el release desactivando Mailpit:

   ```bash
   helm upgrade <release> platform/deploy/helm/stack -n <namespace-empresa> --reuse-values \
     --set mailpit.enabled=false \
     --set smtp.host=<servidor> --set smtp.port=587 --set smtp.useTls=true \
     --set smtp.from=<remitente@dominio> \
     --set smtp.credentialsSecret=smtp-credentials \
     --set invitations.returnLink=false
   ```

3. Comprobar la configuración que recibe Accesos:

   ```bash
   kubectl -n <namespace-empresa> get cm access-config -o yaml | grep -E "EMAIL|FRONTEND_URL|INVITACION"
   ```

## Roles de un invitado

Al activar la cuenta, el invitado entra con el rol elegido y el menú se arma con sus permisos: usuario final (Dashboard, Peticiones, Base de Conocimiento), Agente N1 (+ Eventos, Incidencias), Agente N2 (+ Problemas) y Administrador (todo).
