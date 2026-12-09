"""Create external Kubernetes Secrets without secret values in argv or output."""

import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PREFIX = "help-chair.io/"
PROFILES = {
    "runtime": {"SECRET_KEY", "POSTGRES_PASSWORD", "DATABASE_URL"},
    "jwt": {"JWT_PRIVATE_KEY"},
    "smtp": {"EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD"},
    "password": {"PASSWORD"},
}


def private_file(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Se requiere un archivo privado regular, sin enlaces.")
    if os.name == "posix" and (path.stat().st_mode & 0o077):
        raise ValueError("Los archivos privados requieren permisos 0600 o menores.")
    return path.read_text(encoding="utf-8")


def read_values(args):
    keys = PROFILES[args.profile]
    if args.directory:
        values = {key: private_file(Path(args.directory) / key) for key in keys}
    else:
        values = {}
        for line in private_file(args.env_file).splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            if not sep or key not in keys or key in values:
                raise ValueError("El archivo contiene claves desconocidas o repetidas.")
            # Deliberately no shell evaluation, interpolation or quote stripping.
            values[key] = value
    if set(values) != keys or any(not value.strip() for value in values.values()):
        raise ValueError("Faltan claves obligatorias o hay valores vacíos.")
    if args.profile == "runtime":
        from urllib.parse import unquote, urlsplit

        url = urlsplit(values["DATABASE_URL"])
        if (
            url.scheme not in {"postgres", "postgresql"}
            or url.hostname != f"{args.service}-db"
            or url.port not in {None, 5432}
            or not url.username
            or not url.path.strip("/")
            or unquote(url.password or "") != values["POSTGRES_PASSWORD"]
            or url.query
            or url.fragment
        ):
            raise ValueError("DATABASE_URL no coincide con la BD interna del servicio.")
    return values


def kubectl(args, *command, payload=None):
    result = subprocess.run(
        ["kubectl", "--context", args.context, "--namespace", args.namespace, *command],
        input=json.dumps(payload) if payload is not None else None,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode:
        # Server errors may echo submitted data: never forward stdout/stderr.
        raise ValueError(
            "kubectl falló; comprueba contexto, permisos y disponibilidad."
        )
    if command[0] == "get":
        return json.loads(result.stdout) if result.stdout.strip() else {}
    return {}


def execute(args):
    for value in (args.tenant, args.service, args.namespace):
        if len(value) > 63 or not re.fullmatch(
            r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", value
        ):
            raise ValueError("Identificador Kubernetes inválido.")
    if args.namespace != f"{args.tenant}-{args.environment}":
        raise ValueError("El namespace debe ser <empresa>-<ambiente>.")
    if args.profile == "jwt" and args.service != "access":
        raise ValueError("La clave JWT privada pertenece exclusivamente a access.")
    if bool(args.rotate) != bool(args.resource_version):
        raise ValueError("La rotación requiere --rotate y --resource-version juntos.")
    values = read_values(args)
    suffix = {"runtime": "secret", "jwt": "jwt", "smtp": "smtp", "password": "password"}
    name = (
        args.service
        if args.profile == "password"
        else f"{args.service}-{suffix[args.profile]}"
    )
    if len(name) > 63:
        raise ValueError("Nombre de Secret demasiado largo.")
    labels = {
        PREFIX + "tenant": args.tenant,
        PREFIX + "environment": args.environment,
        PREFIX + "service": args.service,
        PREFIX + "secret-manager": "external",
    }
    manifest = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name, "namespace": args.namespace, "labels": labels},
        "type": "Opaque",
        "data": {k: base64.b64encode(v.encode()).decode() for k, v in values.items()},
    }
    if args.validate_only:
        print(
            f"Validación local correcta: {args.namespace}/{name}; sin acceso al clúster."
        )
        return
    existing = kubectl(args, "get", "secret", name, "--ignore-not-found", "-o", "json")
    if existing:
        metadata = existing["metadata"]
        if any(metadata.get("labels", {}).get(k) != v for k, v in labels.items()):
            raise ValueError(
                "Secret ajeno o legado: requiere migración explícita; no se modifica."
            )
        if metadata.get("annotations", {}).get("meta.helm.sh/release-name"):
            raise ValueError("Secret administrado por Helm; no se modifica.")
        if not args.rotate:
            if existing.get("data") != manifest["data"]:
                raise ValueError(
                    "El Secret existe con otros valores; usa el procedimiento de rotación."
                )
            print(f"Sin cambios: {args.namespace}/{name}.")
            return
        if metadata.get("resourceVersion") != args.resource_version:
            raise ValueError("resourceVersion cambió; revisa el estado antes de rotar.")
        # Preserve other metadata, but never carry an old last-applied secret copy.
        manifest["metadata"] = metadata
        manifest["metadata"].get("annotations", {}).pop(
            "kubectl.kubernetes.io/last-applied-configuration", None
        )
    elif args.rotate:
        raise ValueError("No existe el Secret que se pretende rotar.")
    kubectl(args, "replace" if existing else "create", "-f", "-", payload=manifest)
    print(
        f"Secret actualizado: {args.namespace}/{name}; verifica y reinicia sus consumidores."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("context", "namespace", "tenant", "service"):
        parser.add_argument(f"--{name}", required=True)
    parser.add_argument(
        "--environment", choices=["dev", "testing", "production"], required=True
    )
    parser.add_argument("--profile", choices=PROFILES, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--env-file")
    source.add_argument("--directory")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--rotate", action="store_true")
    parser.add_argument("--resource-version")
    args = parser.parse_args()
    try:
        execute(args)
    except (ValueError, OSError, subprocess.SubprocessError):
        # Exception messages from parsing libraries can contain secret input.
        print(
            "Operación rechazada. Revisa entradas, permisos, identidad y versión; ningún valor se muestra.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
