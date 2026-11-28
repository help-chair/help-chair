"""Lecturas explícitas de testing; salida reducida, sin entorno ni Secrets."""

import argparse
import json
import subprocess
from datetime import UTC, datetime


def read(kubectl, context, args, structured=True):
    result = subprocess.run(
        [kubectl, "--context", context, "--request-timeout=15s", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if result.returncode:
        raise ValueError("Lectura Kubernetes fallida; no se guarda salida cruda")
    return (
        json.loads(result.stdout) if structured else result.stdout.strip().splitlines()
    )


def collect(kubectl, context):
    nodes = read(kubectl, context, ["get", "nodes", "-o", "json"])
    pods = read(kubectl, context, ["get", "pods", "-n", "testing", "-o", "json"])
    result = {
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "namespace": "testing",
        "nodes": [],
        "pods": [],
    }
    for node in nodes["items"]:
        result["nodes"].append(
            {
                "name": node["metadata"]["name"],
                "allocatable": {
                    key: node["status"]["allocatable"].get(key)
                    for key in ("cpu", "memory", "pods")
                },
            }
        )
    for pod in pods["items"]:
        containers = []
        for key in ("containers", "initContainers"):
            for container in pod["spec"].get(key, []):
                containers.append(
                    {
                        "name": container["name"],
                        "type": key,
                        "resources": container.get("resources", {}),
                    }
                )
        result["pods"].append(
            {
                "name": pod["metadata"]["name"],
                "node": pod["spec"].get("nodeName"),
                "containers": containers,
                "phase": pod["status"].get("phase"),
            }
        )
    # Solo tablas numéricas de kubectl top; no guarda manifiestos de pods.
    result["top_nodes"] = read(
        kubectl, context, ["top", "nodes", "--no-headers"], False
    )
    result["top_containers"] = read(
        kubectl,
        context,
        ["top", "pods", "-n", "testing", "--containers", "--no-headers"],
        False,
    )
    quotas = read(
        kubectl, context, ["get", "resourcequota", "-n", "testing", "-o", "json"]
    )
    result["quotas"] = [
        {
            "name": q["metadata"]["name"],
            "hard": q.get("status", {}).get("hard", {}),
            "used": q.get("status", {}).get("used", {}),
        }
        for q in quotas["items"]
    ]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kubectl", default="kubectl")
    parser.add_argument(
        "--context",
        required=True,
        help="Contexto de testing previamente autorizado por el operador",
    )
    args = parser.parse_args()
    try:
        result = collect(args.kubectl, args.context)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        raise SystemExit("Medición incompleta; no se emite evidencia parcial") from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
