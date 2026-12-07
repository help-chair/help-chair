apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata: {name: ${ISSUER_NAME}}
spec:
  acme:
    server: ${ACME_SERVER}
    email: ${ACME_EMAIL}
    privateKeySecretRef: {name: ${ISSUER_NAME}-account-key}
    solvers:
      - http01:
          ingress: {ingressClassName: traefik}
