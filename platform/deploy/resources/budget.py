"""Inventario de recursos del chart; nunca imprime manifiestos ni secretos."""

import argparse
import json
import re
import subprocess
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

import yaml


def quantity(value, resource):
    """Normaliza CPU a millicores y memoria a bytes, sin redondeo intermedio."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([a-zA-Z]*)", str(value))
    if not match:
        raise ValueError("Cantidad inválida")
    number, unit = match.groups()
    units = (
        {"": 1000, "m": 1, "u": Decimal(".001"), "n": Decimal(".000001")}
        if resource == "cpu"
        else {
            "": 1,
            "Ki": 2**10,
            "Mi": 2**20,
            "Gi": 2**30,
            "Ti": 2**40,
            "k": 1000,
            "M": 10**6,
            "G": 10**9,
            "T": 10**12,
            "m": Decimal(".001"),
        }
    )
    if unit not in units:
        raise ValueError("Unidad no soportada")
    return Decimal(number) * units[unit]


def container_budget(container, kind, resource):
    value = container.get("resources", {}).get(kind, {}).get(resource)
    if value is None:
        raise ValueError("Contenedor sin requests/limits explícitos")
    return quantity(value, resource)


def pod_budget(spec, kind, resource):
    # Los sidecars nativos (init restartPolicy Always) permanecen activos.
    running = sum(container_budget(c, kind, resource) for c in spec["containers"])
    sidecars = Decimal(0)
    init_peak = Decimal(0)
    for container in spec.get("initContainers", []):
        value = container_budget(container, kind, resource)
        if container.get("restartPolicy") == "Always":
            sidecars += value
            init_peak = max(init_peak, sidecars)
        else:
            init_peak = max(init_peak, sidecars + value)
    return max(running + sidecars, init_peak) + quantity(
        spec.get("overhead", {}).get(resource, 0), resource
    )


def inventory(documents):
    rows = []
    for doc in documents:
        if doc and doc.get("kind") in {
            "DaemonSet",
            "Pod",
            "ReplicaSet",
            "ReplicationController",
        }:
            raise ValueError("Tipo de workload no soportado; ampliar inventario")
        if not doc or doc.get("kind") not in {
            "Deployment",
            "StatefulSet",
            "Job",
            "CronJob",
        }:
            continue
        if "spec" not in doc:
            raise ValueError("Documento sin spec")
        if doc["kind"] == "CronJob":
            spec = doc["spec"]["jobTemplate"]["spec"]["template"]["spec"]
        else:
            spec = doc["spec"]["template"]["spec"]
        if "resources" in spec:
            raise ValueError("Recursos a nivel pod no soportados")
        replicas = doc["spec"].get("replicas", 1)
        if doc["kind"] == "Job":
            replicas = doc["spec"].get("parallelism", 1)
            if doc["spec"].get("completions") is not None:
                replicas = min(replicas, doc["spec"]["completions"])
        elif doc["kind"] == "CronJob":
            replicas = 0 if doc["spec"].get("suspend") else 1
        if not isinstance(replicas, int) or replicas < 0:
            raise ValueError("Réplicas inválidas")
        row = {"name": doc["metadata"]["name"], "pods": replicas, "surge": 0}
        for kind in ("requests", "limits"):
            for resource in ("cpu", "memory"):
                for c in spec["containers"] + spec.get("initContainers", []):
                    if container_budget(c, "requests", resource) > container_budget(
                        c, "limits", resource
                    ):
                        raise ValueError("Request excede limit")
                row[f"{kind}.{resource}"] = pod_budget(spec, kind, resource)
        if doc["kind"] == "Deployment" and replicas:
            strategy = doc["spec"].get("strategy", {})
            if strategy.get("type", "RollingUpdate") == "RollingUpdate":
                surge = strategy.get("rollingUpdate", {}).get("maxSurge", "25%")
                row["surge"] = (
                    int(
                        (Decimal(surge[:-1]) * replicas / 100).to_integral_value(
                            rounding=ROUND_CEILING
                        )
                    )
                    if isinstance(surge, str) and surge.endswith("%")
                    else int(surge)
                )
        rows.append(row)
    if not rows:
        raise ValueError("Sin workloads para calcular")
    return rows


def totals(rows, rollout=False):
    return {
        key: sum(
            row[key] * (row["pods"] + (row["surge"] if rollout else 0)) for row in rows
        )
        for key in ("requests.cpu", "requests.memory", "limits.cpu", "limits.memory")
    } | {"pods": sum(r["pods"] + (r["surge"] if rollout else 0) for r in rows)}


def capacity(budget, allocatable, reserved):
    """Cota por requests de UN nodo; no afirma capacidad operativa segura."""
    bounds = []
    for resource in ("cpu", "memory"):
        available = quantity(allocatable[resource], resource)
        reserve = quantity(reserved[resource], resource)
        if reserve > available or budget[f"requests.{resource}"] <= 0:
            raise ValueError("Capacidad/reserva inválida")
        bounds.append(int((available - reserve) // budget[f"requests.{resource}"]))
    return min(bounds)


def storage(documents):
    """PVC de instalación nueva; no confunde capacidad solicitada con disco usado."""
    claims = []
    for doc in documents:
        if not doc:
            continue
        if doc["kind"] == "PersistentVolumeClaim":
            claims.append((doc, 1))
        elif doc["kind"] == "StatefulSet":
            claims.extend(
                (c, doc["spec"].get("replicas", 1))
                for c in doc["spec"].get("volumeClaimTemplates", [])
            )
    return {
        "persistentvolumeclaims": sum(n for _, n in claims),
        "requests.storage": sum(
            quantity(c["spec"]["resources"]["requests"]["storage"], "memory") * n
            for c, n in claims
        ),
    }


def quota_checks(documents, demand):
    checks = []
    for doc in documents:
        if not doc or doc["kind"] != "ResourceQuota":
            continue
        if doc["spec"].get("scopes") or doc["spec"].get("scopeSelector"):
            raise ValueError("Cuota con scope no soportado")
        for source_key, hard in doc["spec"]["hard"].items():
            key = {"cpu": "requests.cpu", "memory": "requests.memory"}.get(
                source_key, source_key
            )
            if key not in demand:
                continue
            limit = (
                quantity(hard, "cpu" if key.endswith("cpu") else "memory")
                if key not in {"pods", "persistentvolumeclaims"}
                else Decimal(hard)
            )
            checks.append(
                {
                    "quota": doc["metadata"]["name"],
                    "resource": source_key,
                    "demand": demand[key],
                    "hard": limit,
                    "fits": demand[key] <= limit,
                }
            )
    return checks


def render(helm, environment, values=None, namespace=None):
    chart = Path(__file__).resolve().parents[1] / "helm" / "stack"
    # Sintético solo para render offline; jamás afirmar que existe en GHCR.
    args = [
        helm,
        "template",
        "hc94",
        str(chart),
        "-n",
        namespace or ("testing" if environment == "testing" else "empresa-ci"),
        "-f",
        str(chart / f"values-{environment}.yaml"),
    ]
    if values:
        args.extend(["-f", str(values)])
    args.extend(
        ["--set", "global.imageTag=" + "0" * 40, "--set", "secrets.create=false"]
    )
    result = subprocess.run(args, capture_output=True, text=True, check=False)
    if result.returncode:
        raise ValueError("Helm no pudo renderizar (salida privada omitida)")
    return list(yaml.safe_load_all(result.stdout))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helm", default="helm")
    parser.add_argument(
        "--values", help="Overrides públicos; nunca fuentes con credenciales"
    )
    parser.add_argument("--namespace", help="Namespace del render offline")
    parser.add_argument(
        "--environment", choices=["dev", "testing", "production"], default="testing"
    )
    parser.add_argument("--allocatable-cpu")
    parser.add_argument("--allocatable-memory")
    parser.add_argument("--reserved-cpu")
    parser.add_argument("--reserved-memory")
    args = parser.parse_args()
    documents = render(args.helm, args.environment, args.values, args.namespace)
    rows = inventory(documents)
    result = {
        "environment": args.environment,
        "workloads": rows,
        "steady": totals(rows),
        "rollout_envelope": totals(rows, True),
        "storage": storage(documents),
        "quota_checks_rollout": quota_checks(
            documents, totals(rows, True) | storage(documents)
        ),
    }
    supplied = [
        args.allocatable_cpu,
        args.allocatable_memory,
        args.reserved_cpu,
        args.reserved_memory,
    ]
    if any(v is not None for v in supplied):
        if not all(v is not None for v in supplied):
            parser.error("Capacidad requiere allocatable y reserva de CPU y memoria")
        result["request_bound_per_node"] = capacity(
            totals(rows, True),
            dict(zip(("cpu", "memory"), supplied[:2])),
            dict(zip(("cpu", "memory"), supplied[2:])),
        )
    print(json.dumps(result, default=str, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, yaml.YAMLError):
        raise SystemExit(
            "No se pudo calcular: comprueba herramientas y recursos"
        ) from None
