"""Private I/O and durable ownership primitives for tenant provisioning."""

import base64
import importlib.util
import json
import re
from pathlib import Path
import secrets
import ssl
import tempfile
from urllib.parse import quote, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
    HTTPSHandler,
    ProxyHandler,
)

PREFIX = "help-chair.io/"
SPEC = importlib.util.spec_from_file_location(
    "hc_secret_files", Path(__file__).parents[1] / "secrets" / "manage.py"
)
private = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(private)


class Cluster:
    def __init__(self, command, context, namespace):
        self.command, self.context, self.namespace = command, context, namespace

    def call(self, *args, obj=None):
        return self.command(
            ["kubectl", "--context", self.context, "-n", self.namespace, *args],
            json.dumps(obj) if obj is not None else None,
        )

    def get(self, kind, name):
        return json.loads(
            self.call("get", kind, name, "--ignore-not-found", "-o", "json") or "{}"
        )

    def save(self, obj, exists=False):
        return json.loads(
            self.call(
                "replace" if exists else "create", "-f", "-", "-o", "json", obj=obj
            )
        )


def labels(args):
    return {
        PREFIX + "tenant": args.empresa,
        PREFIX + "environment": args.environment,
        PREFIX + "provision-request": args.request_id,
    }


def owned(obj, expected):
    actual = obj.get("metadata", {}).get("labels", {})
    if any(actual.get(k) != v for k, v in expected.items()):
        raise ValueError(
            "Recurso ajeno o solicitud distinta; no se adopta ni modifica."
        )


def lock(cluster, expected, holder):
    lease = cluster.get("lease", "tenant-provision-lock")
    if lease:
        owned(lease, expected)
        if lease.get("spec", {}).get("holderIdentity"):
            raise ValueError(
                "Hay una ejecución activa o interrumpida; revisar el bloqueo."
            )
        lease["spec"]["holderIdentity"] = holder
    else:
        lease = {
            "apiVersion": "coordination.k8s.io/v1",
            "kind": "Lease",
            "metadata": {"name": "tenant-provision-lock", "labels": expected},
            "spec": {"holderIdentity": holder},
        }
    return cluster.save(lease, bool(lease.get("metadata", {}).get("resourceVersion")))


def unlock(cluster, lease):
    # CAS prevents releasing a replacement lock owned by another execution.
    lease["spec"]["holderIdentity"] = ""
    cluster.save(lease, True)


def runtime_database(docs, name):
    databases = [
        d
        for d in docs
        if d["kind"] == "StatefulSet"
        and any(
            e.get("valueFrom", {}).get("secretKeyRef", {}).get("name") == name
            for c in d["spec"]["template"]["spec"]["containers"]
            for e in c.get("env", [])
        )
    ]
    if len(databases) != 1:
        raise ValueError(
            "El Secret runtime debe corresponder a una única BD del servicio."
        )
    return databases[0]


def prepare_secrets(cluster, args, refs, docs, allow_generate=True):
    expected = labels(args)
    for name, keys in sorted(refs.items()):
        if (
            len(name) > 253
            or not re.fullmatch(r"[a-z0-9](?:[-a-z0-9.]*[a-z0-9])?", name)
            or ".." in name
        ):
            raise ValueError("Nombre de Secret inválido.")
        if any(
            not re.fullmatch(r"[A-Za-z0-9._-]{1,253}", key) or key in {".", ".."}
            for key in keys
        ):
            raise ValueError("Clave de Secret inválida.")
        existing = cluster.get("secret", name)
        if existing:
            owned(existing, expected)
            if not keys <= set(existing.get("data", {})):
                raise ValueError(
                    "Secret existente incompleto: reparar fuera del reintento."
                )
            continue
        if not allow_generate:
            raise ValueError(
                "Instalación existente sin Secret: restaurar la credencial original, nunca regenerarla."
            )
        values = {}
        root = Path(args.secret_root) / cluster.namespace if args.secret_root else None
        source = root / name if root else None
        if root and (
            Path(args.secret_root).is_symlink()
            or root.is_symlink()
            or source.is_symlink()
        ):
            raise ValueError("Fuentes privadas sin enlaces simbólicos.")
        if not keys and source and source.is_dir():
            keys = {p.name for p in source.iterdir() if p.is_file()}
        if source and source.is_dir():
            values = {k: private.private_file(source / k) for k in keys}
        elif (
            root
            and (root / (name + ".env")).is_file()
            and keys == private.PROFILES["runtime"]
        ):
            options = type(
                "Source",
                (),
                {
                    "profile": "runtime",
                    "directory": None,
                    "env_file": root / (name + ".env"),
                    "service": runtime_database(docs, name)["metadata"][
                        "name"
                    ].removesuffix("-db"),
                },
            )()
            values = private.read_values(options)
        elif keys == private.PROFILES["runtime"]:
            databases = [
                d
                for d in docs
                if d["kind"] == "StatefulSet"
                and any(
                    e.get("valueFrom", {}).get("secretKeyRef", {}).get("name") == name
                    for c in d["spec"]["template"]["spec"]["containers"]
                    for e in c.get("env", [])
                )
            ]
            if len(databases) != 1:
                raise ValueError(
                    "No se puede derivar la BD del Secret; suministrar fuente privada."
                )
            db = databases[0]
            env = {
                e["name"]: e.get("value")
                for e in db["spec"]["template"]["spec"]["containers"][0]["env"]
            }
            password = secrets.token_hex(32)
            values = {
                "SECRET_KEY": secrets.token_urlsafe(64),
                "POSTGRES_PASSWORD": password,
                "DATABASE_URL": f"postgresql://{quote(env['POSTGRES_USER'], safe='')}:{password}@{db['metadata']['name']}:5432/{quote(env['POSTGRES_DB'], safe='')}",
            }
        elif name == "access-jwt" and keys == {"JWT_PRIVATE_KEY"}:
            values = {
                "JWT_PRIVATE_KEY": cluster.command(
                    [
                        "openssl",
                        "genpkey",
                        "-algorithm",
                        "RSA",
                        "-pkeyopt",
                        "rsa_keygen_bits:2048",
                    ]
                )
            }
        elif name in {"service-account", "access-provisioner"} and keys in (
            {"PASSWORD"},
            {"PROVISIONER_TOKEN"},
        ):
            values = {next(iter(keys)): secrets.token_urlsafe(48)}
        else:
            raise ValueError(
                "Falta fuente privada para credencial externa o certificado."
            )
        if (
            not keys
            or set(values) != keys
            or any(not value.strip() for value in values.values())
        ):
            raise ValueError("Secret sin claves conocidas o con valores vacíos.")
        service = "access" if name == "access-jwt" else name.removesuffix("-secret")
        if keys == private.PROFILES["runtime"]:
            service = runtime_database(docs, name)["metadata"]["name"].removesuffix(
                "-db"
            )
            with tempfile.TemporaryDirectory() as directory:
                for key, value in values.items():
                    path = Path(directory) / key
                    path.write_text(value, encoding="utf-8")
                    path.chmod(0o600)
                options = type(
                    "Source",
                    (),
                    {"profile": "runtime", "directory": directory, "service": service},
                )()
                values = private.read_values(options)
        metadata = {
            "name": name,
            "labels": {
                **expected,
                PREFIX + "secret-manager": "external",
                PREFIX + "service": service,
            },
        }
        secret_type = (
            "kubernetes.io/dockerconfigjson"
            if ".dockerconfigjson" in keys
            else "Opaque"
        )
        cluster.save(
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": metadata,
                "type": secret_type,
                "data": {
                    k: base64.b64encode(v.encode()).decode() for k, v in values.items()
                },
            }
        )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def deliver(args, payload):
    if not args.notify_url:
        return False
    url = urlsplit(args.notify_url)
    local = (
        args.allow_local_notify
        and url.scheme == "http"
        and url.hostname in {"127.0.0.1", "::1"}
    )
    if (
        (url.scheme != "https" and not local)
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError(
            "Destino de notificación inválido; HTTPS obligatorio salvo prueba local explícita."
        )
    token = private.private_file(args.notify_token_file).strip()
    if not token or "\n" in token or "\r" in token:
        raise ValueError("Credencial privada de notificación inválida.")
    context = ssl.create_default_context(cafile=args.notify_ca or None)
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context))
    request = Request(
        args.notify_url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
            "Idempotency-Key": payload["event_id"],
        },
    )
    with opener.open(request, timeout=10) as response:
        raw = response.read(8193)
        if len(raw) > 8192 or response.status != 200:
            return False
        ack = json.loads(raw)
        return (
            ack.get("accepted") is True
            and ack.get("event_id") == payload["event_id"]
            and ack.get("request_id") == payload["request_id"]
        )
