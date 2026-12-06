#!/usr/bin/env python3
"""Genera los manifiestos del plan B (podman kube play) a partir de una sola tabla.

Uso (desde cualquier carpeta):  python3 platform/deploy/local/kube/generate.py
Escribe un .yaml por servicio en esta misma carpeta. No necesita dependencias externas.

  --check   no escribe nada: sale con código 1 si algún manifiesto no coincide con lo que se generaría
            (alguien editó un .yaml a mano o cambió las tablas sin regenerar). Lo usa el CI.
Si cambias puertos, límites o imágenes, edita las tablas de abajo y vuelve a generar.
  --observations genera solo el modo seguro opt-in en secure/; no cambia el Plan B base.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# nombre, puerto de la app, puerto de la BD en el host, imagen de la BD, memoria de la BD
SERVICES = [
    ("events", 8001, 5441, "docker.io/timescale/timescaledb:latest-pg16", "512Mi"),
    ("access", 8002, 5442, "docker.io/library/postgres:16-alpine", "256Mi"),
    ("requests", 8003, 5443, "docker.io/library/postgres:16-alpine", "256Mi"),
    ("incidents", 8004, 5444, "docker.io/library/postgres:16-alpine", "256Mi"),
    ("problems", 8005, 5445, "docker.io/library/postgres:16-alpine", "256Mi"),
    ("knowledge", 8006, 5446, "docker.io/library/postgres:16-alpine", "256Mi"),
]

WAIT_AND_RUN = (
    "until python -c \"import socket; socket.create_connection(('127.0.0.1', 5432), 2)\"; "
    "do echo 'esperando a la base de datos...'; sleep 2; done; "
    "python manage.py migrate --noinput && "
    "exec gunicorn config.wsgi:application --bind 0.0.0.0:$PORT "
    "--workers $WEB_CONCURRENCY --graceful-timeout 30"
)
PROBE = (
    "import os,urllib.request; "
    "urllib.request.urlopen('http://127.0.0.1:%s/health/{kind}' % os.environ['PORT'], timeout=3)"
)

HEADER = """# GENERADO por generate.py (plan B: podman kube play). No lo edites a mano.
# Cada pod trae la app y su base de datos; dentro del pod se ven por 127.0.0.1.
"""


def service_manifest(name, port, db_port, db_image, db_mem):
    env = {
        "SERVICE_NAME": name,
        "PORT": str(port),
        "DEBUG": "true",
        "SECRET_KEY": "solo-desarrollo-local",
        "ALLOWED_HOSTS": "*",
        "LOG_LEVEL": "INFO",
        "WEB_CONCURRENCY": "2",
        "DATABASE_URL": f"postgresql://{name}:{name}@127.0.0.1:5432/{name}",
    }
    if name == "access":
        env["EMPRESA_ID"] = "empresa-demo"
    external_runtime = name in {"problems", "knowledge"}
    if external_runtime:
        # No se genera el Secret: el operador lo suministra fuera del repositorio.
        for key in ("SECRET_KEY", "ALLOWED_HOSTS", "DATABASE_URL"):
            del env[key]
    env_yaml = "\n".join(
        f'        - {{name: {k}, value: "{v}"}}' for k, v in env.items()
    )
    db_env = "\n".join(
        f'        - {{name: {key}, value: "{name}"}}'
        for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")
    )
    db_probe = f'["pg_isready", "-U", "{name}", "-d", "{name}"]'
    if external_runtime:

        def secret_env(key):
            return (
                f"        - name: {key}\n"
                "          valueFrom:\n"
                "            secretKeyRef:\n"
                f"              name: {name}-runtime\n"
                f"              key: {key}\n"
                "              optional: false"
            )

        env_yaml += "\n" + "\n".join(
            secret_env(key)
            for key in (
                "SECRET_KEY",
                "ALLOWED_HOSTS",
                "DATABASE_URL",
                "JWKS_URL",
                "JWT_ISSUER",
                "EMPRESA_ID",
            )
        )
        db_env = "\n".join(
            secret_env(key)
            for key in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB")
        )
        db_probe = json.dumps(
            ["sh", "-ec", 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"']
        )
    return f"""{HEADER}apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: {name}-data
spec:
  accessModes: [ReadWriteOnce]
  resources:
    requests:
      storage: 1Gi
---
apiVersion: v1
kind: Pod
metadata:
  name: {name}
  labels:
    app: {name}
spec:
  restartPolicy: Always
  containers:
    - name: app
      image: ghcr.io/help-chair/hc-{name}:dev
      imagePullPolicy: Never   # se construye con make kube-build
      command: ["sh", "-c", {json.dumps(WAIT_AND_RUN)}]
      env:
{env_yaml}
      ports:
        - containerPort: {port}
          hostPort: {port}
          hostIP: 127.0.0.1
      resources:
        limits:
          cpu: 500m
          memory: 256Mi
      livenessProbe:
        exec:
          command: ["python", "-c", {json.dumps(PROBE.format(kind="live"))}]
        initialDelaySeconds: 30
        periodSeconds: 15
        timeoutSeconds: 5
      readinessProbe:
        exec:
          command: ["python", "-c", {json.dumps(PROBE.format(kind="ready"))}]
        initialDelaySeconds: 20
        periodSeconds: 10
        timeoutSeconds: 5
    - name: db
      image: {db_image}
      args: ["postgres", "-c", "shared_buffers=64MB", "-c", "max_connections=50"]
      env:
{db_env}
      ports:
        - containerPort: 5432
          hostPort: {db_port}
          hostIP: 127.0.0.1
      volumeMounts:
        - name: data
          mountPath: /var/lib/postgresql/data
      resources:
        limits:
          cpu: 500m
          memory: {db_mem}
      readinessProbe:
        exec:
          command: {db_probe}
        periodSeconds: 5
        timeoutSeconds: 3
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: {name}-data
"""


def simple_pod(name, image, args, ports, mem, cpu="250m", probe=None, env=None):
    ports_yaml = "\n".join(
        f"        - containerPort: {c}\n          hostPort: {h}\n          hostIP: 127.0.0.1"
        for c, h in ports
    )
    args_yaml = f"\n      args: {args}" if args else ""
    env_yaml = ""
    if env:
        env_yaml = "\n      env:\n" + "\n".join(
            f'        - {{name: {k}, value: "{v}"}}' for k, v in env.items()
        )
    probe_yaml = (
        f"\n      readinessProbe:\n        exec:\n          command: {probe}\n        periodSeconds: 10"
        if probe
        else ""
    )
    return f"""{HEADER}apiVersion: v1
kind: Pod
metadata:
  name: {name}
  labels:
    app: {name}
spec:
  restartPolicy: Always
  containers:
    - name: {name}
      image: {image}{args_yaml}{env_yaml}
      ports:
{ports_yaml}
      resources:
        limits:
          cpu: {cpu}
          memory: {mem}{probe_yaml}
"""


def gateway_db_manifest():
    return f"""{HEADER}apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: gateway-data
spec:
  accessModes: [ReadWriteOnce]
  resources:
    requests:
      storage: 1Gi
---
apiVersion: v1
kind: Pod
metadata:
  name: gateway-db
  labels:
    app: gateway-db
spec:
  restartPolicy: Always
  containers:
    - name: db
      image: docker.io/library/postgres:16-alpine
      args: ["postgres", "-c", "shared_buffers=64MB", "-c", "max_connections=50"]
      env:
        - {{name: POSTGRES_USER, value: "gateway"}}
        - {{name: POSTGRES_PASSWORD, value: "gateway"}}
        - {{name: POSTGRES_DB, value: "gateway"}}
      ports:
        - containerPort: 5432
          hostPort: 5447
          hostIP: 127.0.0.1
      volumeMounts:
        - name: data
          mountPath: /var/lib/postgresql/data
      resources:
        limits:
          cpu: 500m
          memory: 256Mi
      readinessProbe:
        exec:
          command: ["pg_isready", "-U", "gateway", "-d", "gateway"]
        periodSeconds: 5
  volumes:
    - name: data
      persistentVolumeClaim:
        claimName: gateway-data
"""


def render_all():
    """Devuelve {nombre_de_archivo: contenido} de todos los manifiestos."""
    files = {f"{spec[0]}.yaml": service_manifest(*spec) for spec in SERVICES}
    files["gateway-db.yaml"] = gateway_db_manifest()
    files["broker.yaml"] = simple_pod(
        "broker",
        "docker.io/library/nats:2-alpine",
        '["-js", "-m", "8222"]',
        [(4222, 4222), (8222, 8222)],
        "128Mi",
        probe='["wget", "--spider", "-q", "http://127.0.0.1:8222/healthz"]',
    )
    files["mailpit.yaml"] = simple_pod(
        "mailpit",
        "docker.io/axllent/mailpit:latest",
        None,
        [(8025, 8025), (1025, 1025)],
        "64Mi",
    )
    files["frontend.yaml"] = simple_pod(
        "frontend",
        "ghcr.io/help-chair/hc-frontend:dev",
        None,
        [(8080, 8080)],
        "64Mi",
        env={"BASE_DOMAIN": "localhost"},
        probe='["wget", "--spider", "-q", "http://127.0.0.1:8080/health/live"]',
    ).replace(
        "      image: ghcr.io/help-chair/hc-frontend:dev",
        "      image: ghcr.io/help-chair/hc-frontend:dev\n      imagePullPolicy: Never",
    )
    return files


def render_observations():
    """Manifiestos opt-in; configuración y PKI siempre externas."""
    security = {"runAsUser": 10001, "runAsGroup": 10001}

    def pod(name, container, restart="Never"):
        return {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": name},
            "spec": {
                "restartPolicy": restart,
                "securityContext": security,
                "containers": [container],
            },
        }

    def tls_volume(secret):
        return {
            "name": "tls-source",
            "secret": {"secretName": secret, "defaultMode": 0o440},
        }

    def stage_tls(pod, certificate, filenames, uid, data=False):
        # UID0 solamente dentro del namespace rootless; no imprime material privado.
        script = (
            "import os,shutil; from pathlib import Path; "
            "target=Path('/staged'); "
            f"os.chown(target,{uid},{uid}); os.chmod(target,0o700); "
            f"names={filenames!r}; "
            "[(shutil.copy2(Path('/source')/name,target/name), "
            f"os.chown(target/name,{uid},{uid}), os.chmod(target/name,0o400)) "
            "for name in names]"
        )
        mounts = [
            {"name": "tls-source", "mountPath": "/source", "readOnly": True},
            {"name": "tls", "mountPath": "/staged"},
        ]
        if data:
            script += f"; os.chown('/data',{uid},{uid})"
            mounts.append({"name": "data", "mountPath": "/data"})
        pod["spec"]["initContainers"] = [
            {
                "name": "stage-tls",
                "image": "ghcr.io/help-chair/hc-problems:dev",
                "imagePullPolicy": "Never",
                "command": ["python", "-c", script],
                "securityContext": {"runAsUser": 0, "runAsGroup": 0},
                "volumeMounts": mounts,
                "resources": {"limits": {"cpu": "250m", "memory": "128Mi"}},
            }
        ]
        pod["spec"].setdefault("volumes", []).extend(
            [
                tls_volume(certificate),
                {"name": "tls", "emptyDir": {}},
            ]
        )

    def encode(*documents):
        return (
            "# GENERADO por generate.py --observations; secretos externos obligatorios.\n"
            + "\n---\n".join(
                json.dumps(document, indent=2, ensure_ascii=False)
                for document in documents
            )
            + "\n"
        )

    broker = pod(
        "broker",
        {
            "name": "broker",
            "image": "docker.io/library/nats@sha256:a7d440bf0240e664ed74fc17c70d616e6ff4bb9890dc26f7276589daedd1e196",
            "args": ["-c", "/etc/nats/nats.conf"],
            "env": [
                {
                    "name": "NATS_OBSERVATIONS_SUBJECT",
                    "valueFrom": {
                        "secretKeyRef": {
                            "name": "observations-runtime",
                            "key": "OBSERVATIONS_NATS_SUBJECT",
                            "optional": False,
                        }
                    },
                }
            ],
            "ports": [
                {"containerPort": port, "hostPort": port, "hostIP": "127.0.0.1"}
                for port in (4222, 8222)
            ],
            "volumeMounts": [
                {"name": "tls", "mountPath": "/etc/nats", "readOnly": True},
                {"name": "data", "mountPath": "/data"},
            ],
            "resources": {"limits": {"cpu": "250m", "memory": "128Mi"}},
            "readinessProbe": {
                "exec": {
                    "command": [
                        "wget",
                        "--spider",
                        "-q",
                        "http://127.0.0.1:8222/healthz",
                    ]
                },
                "periodSeconds": 10,
            },
        },
        "Always",
    )
    broker["spec"]["securityContext"] = {"runAsUser": 1000, "runAsGroup": 1000}
    broker["spec"]["volumes"] = [
        {"name": "data", "persistentVolumeClaim": {"claimName": "broker-data"}},
    ]
    stage_tls(
        broker,
        "broker-config",
        ("ca.crt", "server.crt", "server.key", "nats.conf"),
        1000,
        data=True,
    )
    pvc = {
        "apiVersion": "v1",
        "kind": "PersistentVolumeClaim",
        "metadata": {"name": "broker-data"},
        "spec": {
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": "1Gi"}},
        },
    }
    files = {"broker.yaml": encode(pvc, broker)}
    for name, command, certificate, restart in (
        (
            "problems-provision",
            "provision_observations",
            "observations-provisioner-tls",
            "Never",
        ),
        (
            "problems-observations",
            "consume_observations",
            "problems-observations-tls",
            "Always",
        ),
        ("problems-recurrence", "run_recurrence", None, "Never"),
    ):
        container = {
            "name": name,
            "image": "ghcr.io/help-chair/hc-problems:dev",
            "imagePullPolicy": "Never",
            "command": ["python", "manage.py", command],
            "envFrom": [
                {"secretRef": {"name": "problems-jobs-runtime", "optional": False}},
                {"secretRef": {"name": "observations-runtime", "optional": False}},
            ],
            "resources": {"limits": {"cpu": "500m", "memory": "256Mi"}},
        }
        if certificate:
            container["env"] = [
                {
                    "name": "OBSERVATIONS_NATS_URL",
                    "value": "tls://host.containers.internal:4222",
                }
            ] + [
                {
                    "name": "OBSERVATIONS_TLS_" + key,
                    "value": "/etc/broker-tls/" + filename,
                }
                for key, filename in (
                    ("CA", "ca.crt"),
                    ("CERT", "tls.crt"),
                    ("KEY", "tls.key"),
                )
            ]
            container["volumeMounts"] = [
                {"name": "tls", "mountPath": "/etc/broker-tls", "readOnly": True}
            ]
        job = pod(name, container, restart)
        # Jobs locales: conectan a publicaciones loopback sin abrirlas a la red.
        job["spec"]["hostNetwork"] = True
        job["spec"]["hostAliases"] = [
            {"ip": "127.0.0.1", "hostnames": ["host.containers.internal"]}
        ]
        if certificate:
            stage_tls(job, certificate, ("ca.crt", "tls.crt", "tls.key"), 10001)
        files[name + ".yaml"] = encode(job)
    return files


def main():
    secure = "--observations" in sys.argv[1:]
    destination = HERE / "secure" if secure else HERE
    files = render_observations() if secure else render_all()
    if "--check" in sys.argv[1:]:
        bad = [
            n
            for n, c in files.items()
            if not (destination / n).exists()
            or (destination / n).read_text(encoding="utf-8") != c
        ]
        extra = [p.name for p in destination.glob("*.yaml") if p.name not in files]
        if bad or extra:
            print(
                "Manifiestos desactualizados o editados a mano:", ", ".join(bad + extra)
            )
            print("Regenera con: python3 platform/deploy/local/kube/generate.py")
            sys.exit(1)
        print(f"OK: {len(files)} manifiestos coinciden con generate.py")
        return
    destination.mkdir(exist_ok=True)
    for name, content in files.items():
        (destination / name).write_text(content, encoding="utf-8")
    print("manifiestos escritos en", destination)


if __name__ == "__main__":
    main()
