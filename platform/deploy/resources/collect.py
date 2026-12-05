"""Lecturas explícitas de testing; salida reducida, sin entorno ni Secrets."""

import argparse
import json
import re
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


def collect(kubectl, context, namespace="testing"):
    if not re.fullmatch(r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", namespace):
        raise ValueError("Namespace inválido")
    if namespace != "testing":
        if not namespace.endswith("-testing"):
            raise ValueError("Solo namespaces de testing")
        ns = read(kubectl, context, ["get", "namespace", namespace, "-o", "json"])
        if (
            ns.get("metadata", {}).get("labels", {}).get("help-chair.io/environment")
            != "testing"
        ):
            raise ValueError("El namespace no acredita ambiente testing")
    nodes = read(kubectl, context, ["get", "nodes", "-o", "json"])
    pods = read(kubectl, context, ["get", "pods", "-n", namespace, "-o", "json"])
    result = {
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "namespace": namespace,
        "nodes": [],
        "pods": [],
    }
    for node in nodes["items"]:
        result["nodes"].append(
            {
                "name": node["metadata"]["name"],
                "allocatable": {
                    key: node["status"]["allocatable"].get(key)
                    for key in ("cpu", "memory", "pods", "ephemeral-storage")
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
                "ready": any(
                    c.get("type") == "Ready" and c.get("status") == "True"
                    for c in pod["status"].get("conditions", [])
                ),
                "statuses": [
                    {
                        "name": c["name"],
                        "imageID": c.get("imageID"),
                        "ready": c.get("ready", False),
                        "restarts": c.get("restartCount", 0),
                        "last_reason": c.get("lastState", {})
                        .get("terminated", {})
                        .get("reason"),
                    }
                    for c in pod["status"].get("containerStatuses", [])
                    + pod["status"].get("initContainerStatuses", [])
                ],
            }
        )
    # Solo tablas numéricas de kubectl top; no guarda manifiestos de pods.
    result["top_nodes"] = read(
        kubectl, context, ["top", "nodes", "--no-headers"], False
    )
    result["top_containers"] = read(
        kubectl,
        context,
        ["top", "pods", "-n", namespace, "--containers", "--no-headers"],
        False,
    )
    quotas = read(
        kubectl, context, ["get", "resourcequota", "-n", namespace, "-o", "json"]
    )
    result["quotas"] = [
        {
            "name": q["metadata"]["name"],
            "hard": q.get("status", {}).get("hard", {}),
            "used": q.get("status", {}).get("used", {}),
        }
        for q in quotas["items"]
    ]
    metrics = read(
        kubectl,
        context,
        ["get", "--raw", f"/apis/metrics.k8s.io/v1beta1/namespaces/{namespace}/pods"],
    )
    running_names = {p["name"] for p in result["pods"] if p["phase"] == "Running"}
    result["metrics"] = [
        {
            "name": p["metadata"]["name"],
            "timestamp": p["timestamp"],
            "window": p["window"],
            "containers": [
                {
                    "name": c["name"],
                    "usage": {k: c["usage"][k] for k in ("cpu", "memory")},
                }
                for c in p["containers"]
            ],
        }
        for p in metrics["items"]
        if p["metadata"]["name"] in running_names
    ]
    result["metrics_coverage_complete"] = running_names <= {
        p["name"] for p in result["metrics"]
    }
    pvcs = read(kubectl, context, ["get", "pvc", "-n", namespace, "-o", "json"])
    result["pvcs"] = [
        {
            "name": p["metadata"]["name"],
            "phase": p.get("status", {}).get("phase"),
            "requested": p["spec"]
            .get("resources", {})
            .get("requests", {})
            .get("storage"),
            "storage_class": p["spec"].get("storageClassName"),
        }
        for p in pvcs["items"]
    ]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kubectl", default="kubectl")
    parser.add_argument(
        "--namespace",
        default="testing",
        help="testing o <empresa>-testing; verifica etiqueta de ambiente",
    )
    parser.add_argument(
        "--context",
        required=True,
        help="Contexto de testing previamente autorizado por el operador",
    )
    args = parser.parse_args()
    try:
        result = collect(args.kubectl, args.context, args.namespace)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        raise SystemExit("Medición incompleta; no se emite evidencia parcial") from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
