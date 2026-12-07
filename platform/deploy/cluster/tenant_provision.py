"""Restartable provisioning; ready infrastructure is separate from directory activation."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

import yaml

try:
    import tenant_create as tenant
except ModuleNotFoundError:
    tenant = None

from provision_support import (
    Cluster,
    deliver,
    labels,
    lock,
    owned,
    prepare_secrets,
    unlock,
)


def manifest_digest(docs):
    ordered = sorted(docs, key=lambda d: (d["kind"], d["metadata"]["name"]))
    return hashlib.sha256(
        json.dumps(ordered, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class Provisioner:
    def __init__(self, args, cluster, digest, host, started=None):
        self.args, self.cluster, self.digest, self.host = args, cluster, digest, host
        self.expected = labels(args)
        self.record = None
        self.current_stage = "ownership"
        self.started = time.monotonic() if started is None else started

    def load(self):
        self.record = self.cluster.get("configmap", "tenant-provision-state")
        if self.record:
            owned(self.record, self.expected)
            self.state = json.loads(self.record["data"]["state.json"])
            if self.state["digest"] != self.digest:
                raise ValueError(
                    "La configuración cambió: no es un reintento de la misma solicitud."
                )
        else:
            self.record = {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": {"name": "tenant-provision-state", "labels": self.expected},
            }
            self.state = {
                "image_tag": self.args.image_tag,
                "digest": self.digest,
                "sequence": 0,
                "outbox": [],
                "attempt": 0,
                "status": "new",
            }

    def save(self):
        self.record["data"] = {"state.json": json.dumps(self.state)}
        self.record = self.cluster.save(
            self.record, bool(self.record["metadata"].get("resourceVersion"))
        )

    def stage(self, stage, status="provisioning", notify=False):
        self.current_stage = stage
        self.state.update(
            stage=stage,
            status=status,
            duration_seconds=round(time.monotonic() - self.started, 3),
        )
        if notify:
            if len(self.state["outbox"]) >= 64:
                raise ValueError(
                    "Buzón de notificaciones lleno; resolver entregas pendientes."
                )
            self.state["sequence"] += 1
            self.state["outbox"].append(
                {
                    "schema_version": 1,
                    "image_tag": self.args.image_tag,
                    "event_id": str(uuid.uuid4()),
                    "request_id": self.args.request_id,
                    "sequence": self.state["sequence"],
                    "tenant_id": self.args.empresa,
                    "environment": self.args.environment,
                    "namespace": self.cluster.namespace,
                    "host": self.host,
                    "status": status,
                    "stage": stage,
                    "duration_seconds": self.state["duration_seconds"],
                }
            )
        self.save()

    def flush(self):
        while self.state["outbox"]:
            try:
                accepted = deliver(self.args, self.state["outbox"][0])
            except Exception:
                # External errors/response bodies can contain credentials. Retain the event.
                accepted = False
            if not accepted:
                break
            self.state["outbox"].pop(0)
            self.save()

    def release_operation(self):
        releases = json.loads(
            tenant.command(
                [
                    "helm",
                    "list",
                    "--kube-context",
                    self.args.context,
                    "-n",
                    self.cluster.namespace,
                    "--all",
                    "-o",
                    "json",
                ]
            )
        )
        if any(r["name"] != self.cluster.namespace for r in releases):
            raise ValueError("Hay un release ajeno; no se modifica.")
        if not releases:
            if self.state.get("release_started"):
                raise ValueError(
                    "Se perdió el release original; recuperar estado y datos antes de continuar."
                )
            for kind in (
                "deployment",
                "statefulset",
                "persistentvolumeclaim",
                "job",
                "pod",
                "service",
            ):
                if json.loads(self.cluster.call("get", kind, "-o", "json"))["items"]:
                    raise ValueError("Recursos sin release: no se adoptan ni borran.")
            return "install"
        if not self.record["metadata"].get("resourceVersion"):
            raise ValueError("Release sin registro original; no se adopta.")
        release = json.loads(
            tenant.command(
                [
                    "helm",
                    "status",
                    self.cluster.namespace,
                    "--kube-context",
                    self.args.context,
                    "-n",
                    self.cluster.namespace,
                    "-o",
                    "json",
                ]
            )
        )
        expected = {**self.expected, "hc-blueprint": self.digest[:60]}
        matching = json.loads(
            tenant.command(
                [
                    "helm",
                    "list",
                    "--kube-context",
                    self.args.context,
                    "-n",
                    self.cluster.namespace,
                    "--all",
                    "--selector",
                    ",".join(k + "=" + v for k, v in expected.items()),
                    "-o",
                    "json",
                ]
            )
        )
        if [r["name"] for r in matching] != [self.cluster.namespace]:
            raise ValueError("Procedencia del release desconocida.")
        actual = tenant.command(
            [
                "helm",
                "get",
                "manifest",
                self.cluster.namespace,
                "--kube-context",
                self.args.context,
                "-n",
                self.cluster.namespace,
            ]
        )
        if manifest_digest([d for d in yaml.safe_load_all(actual) if d]) != self.digest:
            raise ValueError(
                "El manifiesto del release cambió; no se actualiza automáticamente."
            )
        status = release["info"]["status"]
        if status not in {"deployed", "failed"}:
            raise ValueError(
                "Release pendiente/interrumpido: requiere recuperación revisada."
            )
        if status == "failed" and not self.args.retry:
            raise ValueError("Release fallido: el reintento debe ser explícito.")
        return "upgrade" if status == "failed" else None

    def run(self, docs, refs, values):
        self.load()
        self.flush()
        previous = self.state["status"]
        if previous == "error" and not self.args.retry:
            raise ValueError(
                "Solicitud fallida: el reintento exige RETRY=1 tras revisar el diagnóstico."
            )
        if len(self.state["outbox"]) > 60:
            raise ValueError(
                "Resolver notificaciones pendientes antes de otro intento."
            )
        self.state["attempt"] += 1
        try:
            operation = self.release_operation()
            if previous != "ready":
                self.stage("preparing", notify=True)
                self.flush()
            self.stage("secrets")
            prepare_secrets(
                self.cluster,
                self.args,
                refs,
                docs,
                allow_generate=operation == "install",
            )
            if operation:
                self.state["release_started"] = True
                self.stage("install")
                release_labels = {**self.expected, "hc-blueprint": self.digest[:60]}
                tenant.command(
                    [
                        "helm",
                        operation,
                        self.cluster.namespace,
                        str(tenant.CHART),
                        "--kube-context",
                        self.args.context,
                        "-n",
                        self.cluster.namespace,
                        *values,
                        "--wait",
                        "--wait-for-jobs",
                        "--timeout",
                        "15m",
                        "--labels",
                        ",".join(k + "=" + v for k, v in release_labels.items()),
                    ]
                )
            self.stage("verify")
            for doc in docs:
                if doc["kind"] in {"Deployment", "StatefulSet"}:
                    self.cluster.call(
                        "rollout",
                        "status",
                        doc["kind"].lower() + "/" + doc["metadata"]["name"],
                        "--timeout=120s",
                    )
            self.stage("ready", "ready", notify=previous != "ready")
        except Exception:
            self.state["failed_stage"] = self.current_stage
            self.state["error_code"] = "PROVISION_FAILED"
            self.stage("failed", "error", notify=True)
            self.flush()
            raise ValueError(
                "Aprovisionamiento fallido; estado conservado, sin eliminar datos ni secretos."
            ) from None
        self.flush()
        return {
            "request_id": self.args.request_id,
            "namespace": self.cluster.namespace,
            "status": "ready",
            "attempt": self.state["attempt"],
            "duration_seconds": round(time.monotonic() - self.started, 3),
            "notification_pending": bool(self.state["outbox"]),
        }


def execute(args):
    started = time.monotonic()
    if os.environ.get("HELM_DRIVER", "secret") not in {"secret", "configmap"}:
        raise ValueError(
            "El controlador requiere almacenamiento Helm secret/configmap para verificar procedencia."
        )
    if tenant is None:
        raise ValueError("Integrar primero #359 (PR #449); no se copia su instalador.")
    if str(uuid.UUID(args.request_id)) != args.request_id:
        raise ValueError(
            "REQUEST_ID debe ser un UUID canónico de la solicitud verificada."
        )
    namespace, host = tenant.identity(args)
    with tempfile.TemporaryDirectory() as directory:
        values = ["-f", str(tenant.CHART / f"values-{args.environment}.yaml")]
        if args.values:
            public = yaml.safe_load(Path(args.values).read_text(encoding="utf-8"))
            if not isinstance(public, dict):
                raise ValueError("Valores públicos inválidos.")
            tenant.public_values(public)
            snapshot = Path(directory) / "company.yaml"
            snapshot.write_text(yaml.safe_dump(public), encoding="utf-8")
            values += ["-f", str(snapshot)]
        fixed = Path(directory) / "identity.json"
        fixed.write_text(json.dumps(tenant.overrides(args, host)), encoding="utf-8")
        values += ["-f", str(fixed)]
        rendered = tenant.command(
            ["helm", "template", namespace, str(tenant.CHART), "-n", namespace, *values]
        )
        docs = [d for d in yaml.safe_load_all(rendered) if d]
        refs, _ = tenant.inspect_documents(docs, args.empresa)
        digest = manifest_digest(docs)
        if args.plan_only:
            return {
                "namespace": namespace,
                "status": "validated",
                "cluster_accessed": False,
            }
        cluster = Cluster(tenant.command, args.context, namespace)
        expected = labels(args)
        ns = cluster.get("namespace", namespace)
        if ns:
            owned(ns, expected)
            if ns["status"]["phase"] != "Active":
                raise ValueError("Namespace no activo.")
        else:
            cluster.save(
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {"name": namespace, "labels": expected},
                }
            )
        lease = lock(cluster, expected, str(uuid.uuid4()))
        try:
            result = Provisioner(args, cluster, digest, host, started).run(
                docs, refs, values
            )
            if getattr(args, "initialize_admin", False):
                from admin_initialize import initialize_locked

                result["admin"] = initialize_locked(cluster, args)
            return result
        finally:
            unlock(cluster, lease)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key, variable in (
        ("empresa", "EMPRESA"),
        ("subdominio", "SUBDOMINIO"),
        ("environment", "AMBIENTE"),
        ("domain", "BASE_DOMAIN"),
        ("context", "KUBE_CONTEXT"),
        ("image-tag", "IMAGE_TAG"),
        ("values", "TENANT_VALUES"),
        ("request-id", "REQUEST_ID"),
        ("secret-root", "PROVISION_SECRET_ROOT"),
        ("notify-url", "DIRECTORY_NOTIFY_URL"),
        ("notify-token-file", "DIRECTORY_NOTIFY_TOKEN_FILE"),
        ("notify-ca", "DIRECTORY_NOTIFY_CA"),
        ("admin-request-file", "ADMIN_REQUEST_FILE"),
        ("admin-smtp-file", "ADMIN_SMTP_FILE"),
    ):
        parser.add_argument("--" + key, default=os.environ.get(variable))
    for key, variable in (
        ("verified", "ALTA_VERIFICADA"),
        ("retry", "RETRY"),
        ("plan-only", "TENANT_PLAN_ONLY"),
        ("allow-local-notify", "ALLOW_LOCAL_NOTIFY"),
        ("initialize-admin", "INITIALIZE_ADMIN"),
    ):
        parser.add_argument(
            "--" + key, action="store_true", default=os.environ.get(variable) == "1"
        )
    args = parser.parse_args()
    try:
        result = execute(args)
    except Exception:
        print(
            json.dumps(
                {
                    "status": "error",
                    "detail": "Revisar dependencias, configuración y estado persistente; salida privada omitida.",
                }
            )
        )
        return 1
    print(json.dumps(result))
    return 2 if result.get("notification_pending") else 0


if __name__ == "__main__":
    raise SystemExit(main())
