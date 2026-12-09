# Guía operativa: Aprovisionamiento y verificación E2E de tenant (`empresa-e2e-a-testing`)

## 1. Prerrequisitos y conectividad
- **Helm 3:** El flujo de aprovisionamiento está validado con **Helm 3** (Helm 4 puede provocar incompatibilidades). Verifica con `helm version --short` (`v3.x`).
- **Túnel IAP y reenvío TCP:**
  - Levanta el túnel IAP hacia la VM `hc-testing` (`us-central1-a`):
    ```bash
    gcloud compute start-iap-tunnel hc-testing 6443 \
      --local-host-port=127.0.0.1:16443 \
      --zone us-central1-a
    ```
  - Si Jenkins corre en contenedor (`host.containers.internal:6443`), mantén activo el forwarder TCP (`192.168.100.11:6443 -> 127.0.0.1:16443`) y asegúrate de que el contexto `default` en tu `kubeconfig` apunte al endpoint activo (`127.0.0.1:16443` o `192.168.100.11:6443`).
- **Credenciales en Jenkins (`http://127.0.0.1:8090`):**
  - `kubeconfig-provisioner` configurado con la URL alcanzable desde el contenedor de Jenkins (`https://host.containers.internal:6443` y `insecure-skip-tls-verify: true` si aplica en ese entorno).

## 2. Ejecutar el aprovisionamiento E2E (Alta A)
Desde la raíz del repositorio (`~/Documents/School/help-chair`):

```bash
cd ~/Documents/School/help-chair
rm -f /tmp/hc-provision-e2e/receipt-alta-a.json
SOURCE_SHA="\$(git rev-parse HEAD)"

python3 platform/deploy/cluster/tests/run_provisioning_e2e.py \
  --jenkins-url "[http://127.0.0.1:8090](http://127.0.0.1:8090)" \
  --job "provision_e2e" \
  --auth-file "/tmp/hc-provision-e2e/jenkins-auth.json" \
  --parameters-file "/tmp/hc-provision-e2e/params-alta-a.json" \
  --context "default" \
  --source-sha "\$SOURCE_SHA" \
  --expect ready \
  --output "/tmp/hc-provision-e2e/receipt-alta-a.json"
```

### Interpretación del resultado
- status: "ready" significa que el release Helm (hc-stack-1.0.0), secretos, PVCs, migraciones y workloads se desplegaron correctamente.
- result: "UNSTABLE" con notification_pending: true (pending_notifications: 2) ocurre cuando quedan eventos en state["outbox"] dentro del ConfigMap tenant-provision-state (por ejemplo, cuando DIRECTORY_NOTIFY_URL no está configurado). Reejecutar con DIRECTORY_NOTIFY_URL y directory-provisioner-token configurados permite que tenant_provision.py intente drenar outbox mediante flush().

## 3. Verificación del tenant (empresa-e2e-a-testing)

- Pods y release Helm:
```bash
kubectl get pods -n empresa-e2e-a-testing -o wide --context default
helm list -n empresa-e2e-a-testing --kube-context default
```
- Ingress, servicios y políticas de red:
```bash
kubectl get ingress,svc,endpointslices -n empresa-e2e-a-testing --context default
kubectl get networkpolicy -n empresa-e2e-a-testing --context default
```
Prueba HTTPS vía Traefik (usando Python si no hay curl):
```bash
python3 - << 'EOF'
import ssl, urllib.request, urllib.error

ctx = ssl._create_unverified_context()
host = "empresa-e2e-a.help-chair.duckdns.org"
url = "[https://35.184.129.204/api/access/v1/.well-known/jwks.json](https://35.184.129.204/api/access/v1/.well-known/jwks.json)"
req = urllib.request.Request(url, headers={"Host": host})
with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
    print("JWKS status:", resp.status)
EOF
```
## 4. Limpieza al finalizar la prueba
Es un entorno de pruebas (testing), no producción. Limpia al terminar para liberar recursos en hc-testing:

```bash
helm uninstall empresa-e2e-a-testing -n empresa-e2e-a-testing --kube-context default || true
kubectl delete namespace empresa-e2e-a-testing --wait=false --context default || true
rm -f /tmp/hc-provision-e2e/receipt-alta-a.json
```
