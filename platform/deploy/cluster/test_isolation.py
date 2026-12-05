"""Exercise rendered tenant policies on disposable namespaces in an explicit context."""

import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

import yaml

DEPLOY_DIR = Path(__file__).resolve().parents[1]
CHART = DEPLOY_DIR / "helm" / "stack"
IMAGE = "docker.io/library/busybox:1.36.1"


def load_budget():
    path = DEPLOY_DIR / "resources" / "budget.py"
    spec = importlib.util.spec_from_file_location("budget", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"No se pudo cargar budget.py desde {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True)
    args = parser.parse_args()
    prefix = "hc-isolation-" + uuid.uuid4().hex[:10]
    namespaces = {
        key: prefix + "-" + key for key in ("a", "b", "edge", "outside", "quota")
    }
    created = []

    def kube(*command, obj=None, ok=True):
        result = subprocess.run(
            ["kubectl", "--context", args.context, *command],
            input=json.dumps(obj) if obj is not None else None,
            capture_output=True,
            text=True,
            timeout=150,
            check=False,
        )
        if ok and result.returncode:
            raise RuntimeError("kubectl falló: " + result.stderr[:500])
        return result

    def create(ns, obj):
        return kube("-n", ns, "create", "-f", "-", obj=obj)

    def render(ns, ingress=True):
        overrides = {
            "global": {"imageTag": "isolation-fixture"},
            "secrets": {"create": False},
            "seed": {"enabled": True},
            "networkPolicy": {
                "enabled": True,
                "ingressController": {
                    "enabled": ingress,
                    "namespace": namespaces["edge"],
                    "podLabels": {"app.kubernetes.io/name": "traefik"},
                },
            },
            "quota": {"enabled": True},
        }
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json") as private:
            json.dump(overrides, private)
            private.flush()
            rendered = subprocess.run(
                [
                    "helm",
                    "template",
                    "isolation",
                    str(CHART),
                    "-n",
                    ns,
                    "-f",
                    str(CHART / "values-production.yaml"),
                    "-f",
                    private.name,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
        return [doc for doc in yaml.safe_load_all(rendered.stdout) if doc]

    def pod(ns, name, labels, server=False):
        command = "sleep 3600"
        if server:
            command = (
                "mkdir -p /www; echo ready > /www/index.html; "
                + " ".join(
                    f"httpd -p {port} -h /www;"
                    for port in [*range(8001, 8007), 5432, 4222, 8222]
                )
                + " sleep 3600"
            )
        create(
            ns,
            {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {"name": name, "labels": labels},
                "spec": {
                    "automountServiceAccountToken": False,
                    "containers": [
                        {
                            "name": "probe",
                            "image": IMAGE,
                            "command": ["sh", "-c", command],
                        }
                    ],
                },
            },
        )
        kube("-n", ns, "wait", "--for=condition=Ready", "pod/" + name, "--timeout=120s")

    def address(ns, kind, name, field):
        return json.loads(kube("-n", ns, "get", kind, name, "-o", "json").stdout)[
            field[0]
        ][field[1]]

    def probe(ns, client, host, port):
        result = kube(
            "-n",
            ns,
            "exec",
            client,
            "--",
            "wget",
            "-q",
            "-O",
            "/dev/null",
            "-T",
            "1",
            f"http://{host}:{port}/",
            ok=False,
        )
        if result.returncode not in (0, 1):
            raise RuntimeError(
                "El proceso de prueba no pudo ejecutarse; no cuenta como bloqueo."
            )
        if result.returncode:
            status = json.loads(
                kube("-n", ns, "get", "pod", client, "-o", "json").stdout
            )
            if status["status"]["phase"] != "Running":
                raise RuntimeError("El cliente dejó de estar Running.")
        return result.returncode == 0

    def expect(ns, client, host, port, allowed):
        # Policy propagation is asynchronous; require three consecutive outcomes.
        consecutive = 0
        for _ in range(12):
            consecutive = (
                consecutive + 1 if probe(ns, client, host, port) == allowed else 0
            )
            if consecutive == 3:
                return
            time.sleep(0.3)
        raise RuntimeError(
            f"Resultado incorrecto: {ns}/{client} -> {host}:{port}; permitido={allowed}"
        )

    try:
        for ns in namespaces.values():
            kube("create", "namespace", ns)
            created.append(ns)
        docs = render(namespaces["a"])
        services = [
            d
            for d in docs
            if d["kind"] == "Service" and d["spec"].get("type") != "ExternalName"
        ]
        endpoints = {}
        for key in ("a", "b"):
            ns = namespaces[key]
            pod(
                ns,
                "server",
                {"app.kubernetes.io/name": "problems", "isolation-server": "true"},
                True,
            )
            pod(ns, "client", {})
            endpoints[key] = []
            for svc in services:
                ports = [p["port"] for p in svc["spec"]["ports"]]
                create(
                    ns,
                    {
                        "apiVersion": "v1",
                        "kind": "Service",
                        "metadata": {"name": svc["metadata"]["name"]},
                        "spec": {
                            "selector": {"isolation-server": "true"},
                            "ports": [
                                {
                                    "name": f"tcp-{port}",
                                    "port": port,
                                    "targetPort": port,
                                }
                                for port in ports
                            ],
                        },
                    },
                )
                host = address(
                    ns, "service", svc["metadata"]["name"], ("spec", "clusterIP")
                )
                endpoints[key].extend((host, port) for port in ports)
            pod_ip = address(ns, "pod", "server", ("status", "podIP"))
            endpoints[key].extend(
                (pod_ip, port) for port in sorted({p for _, p in endpoints[key]})
            )
        for key in ("edge", "outside"):
            pod(namespaces[key], "allowed", {"app.kubernetes.io/name": "traefik"}, True)
        pod(namespaces["edge"], "untrusted", {})
        for source, target in (("a", "b"), ("b", "a")):
            for host, port in endpoints[target]:
                expect(namespaces[source], "client", host, port, True)
        print(
            "PASS: línea base; todos los destinos accesibles antes de políticas",
            flush=True,
        )
        # Egress-only phase proves blocking is not just caused by the destination ingress.
        for doc in docs:
            if (
                doc["kind"] == "NetworkPolicy"
                and "Egress" in doc["spec"]["policyTypes"]
            ):
                doc["spec"].pop("ingress", None)
                doc["spec"]["policyTypes"] = ["Egress"]
                create(namespaces["a"], doc)
        for host, port in endpoints["b"]:
            expect(namespaces["a"], "client", host, port, False)
        print(
            "PASS: denegación de salida independiente de la entrada del destino",
            flush=True,
        )
        for key in ("a", "b"):
            for doc in render(namespaces[key]):
                if doc["kind"] == "NetworkPolicy":
                    kube("-n", namespaces[key], "apply", "-f", "-", obj=doc)
        for source, target in (("a", "b"), ("b", "a")):
            for host, port in endpoints[target]:
                expect(namespaces[source], "client", host, port, False)
            for host, port in endpoints[source]:
                expect(namespaces[source], "client", host, port, True)
            kube(
                "-n",
                namespaces[source],
                "exec",
                "client",
                "--",
                "nslookup",
                f"problems.{namespaces[source]}.svc.cluster.local",
            )
        ip = address(namespaces["a"], "pod", "server", ("status", "podIP"))
        expect(namespaces["edge"], "allowed", ip, 8005, True)
        expect(namespaces["edge"], "untrusted", ip, 8005, False)
        expect(namespaces["outside"], "allowed", ip, 8005, False)
        expect(namespaces["edge"], "allowed", ip, 5432, False)
        outside_ip = address(
            namespaces["outside"], "pod", "allowed", ("status", "podIP")
        )
        expect(namespaces["a"], "client", outside_ip, 8005, False)
        print(
            "PASS: aislamiento bidireccional, DNS, broker propio, ingress selectivo y salida externa bloqueada",
            flush=True,
        )
        budget = load_budget()
        rows = budget.inventory(docs)
        demand = budget.totals(rows, rollout=True) | budget.storage(docs)
        failed_quotas = [
            check for check in budget.quota_checks(docs, demand) if not check["fits"]
        ]
        if failed_quotas:
            raise RuntimeError(
                f"Los workloads renderizados (incluidos CronJobs) exceden ResourceQuota: {failed_quotas}"
            )
        print(
            f"PASS: inventario renderizado ({demand['pods']} pods en rollout) cabe en ResourceQuota",
            flush=True,
        )
        for doc in docs:
            if doc["kind"] in ("ResourceQuota", "LimitRange"):
                create(namespaces["quota"], doc)
        pod(namespaces["quota"], "defaulted", {})
        admitted = json.loads(
            kube(
                "-n", namespaces["quota"], "get", "pod", "defaulted", "-o", "json"
            ).stdout
        )
        defaults = next(d for d in docs if d["kind"] == "LimitRange")["spec"]["limits"][
            0
        ]
        resources = admitted["spec"]["containers"][0]["resources"]
        if (
            resources["limits"] != defaults["default"]
            or resources["requests"] != defaults["defaultRequest"]
        ):
            raise RuntimeError("LimitRange no aplicó los valores predeterminados.")
        for resource, amount in (("cpu", "100000"), ("memory", "100000Gi")):
            obj = {
                "apiVersion": "v1",
                "kind": "Pod",
                "metadata": {"name": "over-quota"},
                "spec": {
                    "containers": [
                        {
                            "name": "probe",
                            "image": IMAGE,
                            "resources": {
                                "requests": {resource: amount},
                                "limits": {resource: amount},
                            },
                        }
                    ]
                },
            }
            rejected = kube(
                "-n", namespaces["quota"], "create", "-f", "-", obj=obj, ok=False
            )
            if rejected.returncode == 0 or "exceeded quota" not in rejected.stderr:
                raise RuntimeError("No se comprobó el rechazo por cuota.")
        pvc = {
            "apiVersion": "v1",
            "kind": "PersistentVolumeClaim",
            "metadata": {"name": "over-storage"},
            "spec": {
                "storageClassName": "",
                "accessModes": ["ReadWriteOnce"],
                "resources": {"requests": {"storage": "100000Gi"}},
            },
        }
        rejected = kube(
            "-n", namespaces["quota"], "create", "-f", "-", obj=pvc, ok=False
        )
        if (
            rejected.returncode == 0
            or "requests.storage" not in rejected.stderr
            or "exceeded quota" not in rejected.stderr
        ):
            raise RuntimeError("No se comprobó el rechazo por almacenamiento.")
        # Exercise count admission without creating forty Pods or twelve PVCs.
        kube(
            "-n",
            namespaces["quota"],
            "patch",
            "resourcequota",
            "stack-quota",
            "--type=merge",
            "-p",
            json.dumps(
                {"spec": {"hard": {"pods": "1", "persistentvolumeclaims": "0"}}}
            ),
        )
        obj["spec"]["containers"][0].pop("resources")
        rejected = kube(
            "-n", namespaces["quota"], "create", "-f", "-", obj=obj, ok=False
        )
        if (
            rejected.returncode == 0
            or "exceeded quota" not in rejected.stderr
            or "pods=" not in rejected.stderr
        ):
            raise RuntimeError("No se comprobó el rechazo por cantidad de Pods.")
        pvc["spec"]["resources"]["requests"]["storage"] = "1Mi"
        rejected = kube(
            "-n", namespaces["quota"], "create", "-f", "-", obj=pvc, ok=False
        )
        if (
            rejected.returncode == 0
            or "exceeded quota" not in rejected.stderr
            or "persistentvolumeclaims=" not in rejected.stderr
        ):
            raise RuntimeError("No se comprobó el rechazo por cantidad de PVC.")
        print(
            "PASS: LimitRange y rechazo de CPU, memoria, almacenamiento, Pods y PVC por ResourceQuota",
            flush=True,
        )
    finally:
        for ns in created:
            kube("delete", "namespace", ns, "--wait=false", ok=False)


if __name__ == "__main__":
    main()
