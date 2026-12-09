"""Manual tenant installation. No secrets, upgrades or directory state changes."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml

CHART = Path(__file__).resolve().parents[1] / "helm" / "stack"
RESERVED = {"www", "api", "admin", "app", "mail", "status", "help", "support"}
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")


def command(argv, payload=None):
    result = subprocess.run(
        argv, input=payload, capture_output=True, text=True, timeout=1200, check=False
    )
    if result.returncode:
        # Helm/server errors can repeat configuration. Keep raw output private.
        raise ValueError(
            "Falló la herramienta; revisar estado por metadatos, sin volcar secretos."
        )
    return result.stdout


def identity(args):
    for name in (
        "empresa",
        "subdominio",
        "domain",
        "context",
        "image_tag",
        "environment",
    ):
        if not getattr(args, name, None):
            raise ValueError(f"Falta el parámetro {name}.")
    if not LABEL.fullmatch(args.empresa) or len(args.empresa) > 63:
        raise ValueError(
            "EMPRESA debe ser un identificador DNS válido, incluido UUID en minúsculas."
        )
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,28}[a-z0-9]", args.subdominio)
        or args.subdominio in RESERVED
    ):
        raise ValueError("SUBDOMINIO inválido o reservado.")
    if len(args.domain) > 253 or any(
        not LABEL.fullmatch(p) or len(p) > 63 for p in args.domain.split(".")
    ):
        raise ValueError("BASE_DOMAIN debe ser un dominio DNS, sin URL ni puerto.")
    if args.environment not in {"testing", "production"}:
        raise ValueError("AMBIENTE debe ser testing o production.")
    namespace = f"{args.empresa}-{args.environment}"
    host = f"{args.subdominio}.{args.domain}"
    if len(namespace) > 63 or len(host) > 253:
        raise ValueError("Namespace o host demasiado largo.")
    if not re.fullmatch(r"[0-9a-f]{40}", args.image_tag):
        raise ValueError(
            "IMAGE_TAG debe ser el SHA completo ya publicado para los servicios."
        )
    if not args.verified:
        raise ValueError(
            "Falta ALTA_VERIFICADA=1: verificar solicitud, correo, reserva de subdominio y cupo."
        )
    return namespace, host


def overrides(args, host):
    cfg = {
        "global": {
            "tenantId": args.empresa,
            "baseDomain": args.domain,
            "imageTag": args.image_tag,
        },
        "ingress": {"enabled": True, "host": host},
        "frontend": {"externalName": "frontend.frontend.svc.cluster.local"},
        "secrets": {"create": False},
        "defaults": {
            "externalRuntimeSecret": True,
            "migrate": True,
            "allowedHosts": host + ",localhost,127.0.0.1",
            "probes": {"host": host},
        },
        "seed": {"enabled": False},
        "networkPolicy": {"enabled": True},
        "quota": {"enabled": True},
        "invitations": {"returnLink": False},
        "adminActivation": {"enabled": getattr(args, "initialize_admin", False)},
    }
    smtp_host = getattr(args, "smtp_host", None)
    if smtp_host:
        smtp_cfg = {
            "host": smtp_host,
            "port": int(getattr(args, "smtp_port", None) or 587),
            "useTls": True,
            "credentialsSecret": getattr(args, "smtp_secret", None)
            or "smtp-credentials",
        }
        smtp_from = getattr(args, "smtp_from", None)
        if smtp_from:
            smtp_cfg["from"] = smtp_from
        cfg["smtp"] = smtp_cfg
    return cfg


def public_values(value, depth=0):
    if depth > 20:
        raise ValueError("Valores demasiado anidados o cíclicos.")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("Las claves de values deben ser texto.")
            reference = key in {
                "secretName",
                "secretEnv",
                "configSecret",
                "brokerTlsSecret",
                "tlsSecret",
                "credentialsSecret",
                "secret",
            }
            if not reference and (
                re.search(r"(?i)(password|secret|token|private_key)$", key)
                or key.upper() in {"DATABASE_URL", "SECRET_KEY"}
            ):
                raise ValueError(
                    "Values contiene una clave sensible; usar referencias a Secrets."
                )
            public_values(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            public_values(item, depth + 1)


def inspect_documents(docs, expected_tenant=None):
    """Derive secret references from actual workloads; never read secret values."""
    refs = {}
    deployments = []

    def require_secret(name, key=None):
        refs.setdefault(name, set())
        if key:
            refs[name].add(key)

    if any(d["kind"] == "Secret" for d in docs):
        raise ValueError(
            "El render contiene Secrets: deben existir fuera de Helm (#99)."
        )
    kinds = {d["kind"] for d in docs}
    if not {"ResourceQuota", "LimitRange"} <= kinds or not any(
        d["kind"] == "NetworkPolicy"
        and d["spec"].get("podSelector") == {}
        and {"Ingress", "Egress"} <= set(d["spec"].get("policyTypes", []))
        for d in docs
    ):
        raise ValueError(
            "Falta aislamiento Ingress/Egress y cuotas de #351; integrar su contribución antes de instalar."
        )
    for doc in docs:
        if doc["kind"] == "ConfigMap":
            for key in ("TENANT_ID", "EMPRESA_ID"):
                actual = doc.get("data", {}).get(key)
                if expected_tenant and actual is not None and actual != expected_tenant:
                    raise ValueError(
                        "La identidad de un servicio no coincide con EMPRESA."
                    )
            for key in doc.get("data", {}):
                if re.search(
                    r"(?i)(password|secret|token|private_key)$", key
                ) or key.upper() in {"DATABASE_URL", "SECRET_KEY"}:
                    raise ValueError(
                        "Configuración sensible en ConfigMap; usar secretKeyRef."
                    )
        if doc["kind"] == "Job" and doc["metadata"].get("name", "").startswith("seed-"):
            raise ValueError(
                "Los hooks de demostración están prohibidos para un alta real."
            )
        if doc["kind"] not in {"Deployment", "StatefulSet", "Job", "CronJob"}:
            continue
        spec = doc["spec"]
        if doc["kind"] == "CronJob":
            spec = spec["jobTemplate"]["spec"]
        spec = spec["template"]["spec"]
        if doc["kind"] == "Deployment":
            deployments.append(doc["metadata"]["name"])
        if any(c["name"] == "app" for c in spec["containers"]) and not any(
            c["name"] == "migrate" for c in spec.get("initContainers", [])
        ):
            raise ValueError(
                "API sin initContainer de migraciones; revisar configuración."
            )
        for container in spec["containers"] + spec.get("initContainers", []):
            for env in container.get("env", []):
                ref = env.get("valueFrom", {}).get("secretKeyRef")
                if ref:
                    require_secret(ref["name"], ref["key"])
                if "value" in env and (
                    re.search(r"(?i)(password|secret|token|private_key)$", env["name"])
                    or env["name"].upper() in {"DATABASE_URL", "SECRET_KEY"}
                ):
                    raise ValueError(
                        "Credencial literal en workload; usar Secret externo."
                    )
            for source in container.get("envFrom", []):
                if "secretRef" in source:
                    require_secret(source["secretRef"]["name"])
        for ref in spec.get("imagePullSecrets", []):
            require_secret(ref["name"])
        for volume in spec.get("volumes", []):
            if "secret" in volume:
                require_secret(volume["secret"]["secretName"])
    if not deployments:
        raise ValueError("El chart no contiene despliegues.")
    return refs, deployments


def execute(args):
    namespace, host = identity(args)
    profile = CHART / f"values-{args.environment}.yaml"
    values = ["-f", str(profile)]
    loaded = {}
    if args.values:
        path = Path(args.values)
        if not path.is_file():
            raise ValueError(
                "No existe el archivo de valores no secretos de la empresa."
            )
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("El archivo values debe contener un mapa.")
        public_values(loaded)
    with tempfile.TemporaryDirectory() as directory:
        if args.values:
            snapshot = Path(directory) / "company.yaml"
            snapshot.write_text(yaml.safe_dump(loaded), encoding="utf-8")
            values += ["-f", str(snapshot)]
        fixed = Path(directory) / "identity.json"
        fixed.write_text(json.dumps(overrides(args, host)), encoding="utf-8")
        values += ["-f", str(fixed)]
        rendered = command(
            ["helm", "template", namespace, str(CHART), "-n", namespace, *values]
        )
        refs, deployments = inspect_documents(
            [d for d in yaml.safe_load_all(rendered) if d], args.empresa
        )
        if args.plan_only:
            print(
                f"Plan local validado: {namespace}; host {host}; {len(deployments)} Deployments. Sin acceso al clúster."
            )
            return
        kube = ["kubectl", "--context", args.context, "-n", namespace]
        ns = json.loads(command(kube + ["get", "namespace", namespace, "-o", "json"]))
        # Namespace must have been prepared by the operator, along with #99 Secrets.
        if ns["status"]["phase"] != "Active":
            raise ValueError("El namespace preparado no está Active.")
        releases = json.loads(
            command(
                [
                    "helm",
                    "list",
                    "--kube-context",
                    args.context,
                    "-n",
                    namespace,
                    "--all",
                    "-o",
                    "json",
                ]
            )
        )
        if releases:
            raise ValueError(
                "El namespace ya contiene un release; no se actualiza ni reinstala."
            )
        for kind in (
            "deployment",
            "statefulset",
            "persistentvolumeclaim",
            "pod",
            "job",
            "cronjob",
            "service",
        ):
            if json.loads(command(kube + ["get", kind, "-o", "json"]))["items"]:
                raise ValueError(
                    "El namespace contiene recursos o datos; revisar recuperación manual."
                )
        for name, keys in refs.items():
            # Go template emits key NAMES, never data/base64. Metadata-only evidence.
            present = command(
                kube
                + [
                    "get",
                    "secret",
                    name,
                    "-o",
                    'go-template={{range $k,$v := .data}}{{$k}}{{"\\n"}}{{end}}',
                ]
            )
            if not keys <= set(present.splitlines()):
                raise ValueError(
                    f"Faltan claves del Secret {name}; preparar según #99."
                )
        command(
            [
                "helm",
                "install",
                namespace,
                str(CHART),
                "--kube-context",
                args.context,
                "--namespace",
                namespace,
                *values,
                "--wait",
                "--wait-for-jobs",
                "--timeout",
                "15m",
            ]
        )
        for name in deployments:
            command(
                kube + ["rollout", "status", "deployment/" + name, "--timeout=120s"]
            )
        print(
            f"Stack instalado: {namespace}; host {host}. Alta funcional PENDIENTE: completar checklist de administrador y acceso."
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option, variable in (
        ("empresa", "EMPRESA"),
        ("subdominio", "SUBDOMINIO"),
        ("domain", "BASE_DOMAIN"),
        ("context", "KUBE_CONTEXT"),
        ("image-tag", "IMAGE_TAG"),
        ("environment", "AMBIENTE"),
        ("values", "TENANT_VALUES"),
        ("smtp-host", "SMTP_HOST"),
        ("smtp-port", "SMTP_PORT"),
        ("smtp-from", "SMTP_FROM"),
        ("smtp-secret", "SMTP_CREDENTIALS_SECRET"),
    ):
        parser.add_argument("--" + option, default=os.environ.get(variable))
    parser.add_argument(
        "--verified",
        action="store_true",
        default=os.environ.get("ALTA_VERIFICADA") == "1",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        default=os.environ.get("TENANT_PLAN_ONLY") == "1",
    )
    parser.add_argument(
        "--initialize-admin",
        action="store_true",
        default=os.environ.get("INITIALIZE_ADMIN") == "1",
    )
    args = parser.parse_args()
    try:
        execute(args)
    except ValueError as error:
        print(str(error))
        return 1
    except (OSError, subprocess.SubprocessError, yaml.YAMLError, KeyError, TypeError):
        print(
            "Alta detenida. Revisar configuración y herramientas sin publicar su salida privada."
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
