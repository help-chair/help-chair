"""#349: dispara un job real y guarda solo evidencia reducida en archivos privados."""

import argparse
import base64
import http.cookiejar
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

PARAMETERS = {
    "EMPRESA",
    "SUBDOMINIO",
    "REQUEST_ID",
    "AMBIENTE",
    "BASE_DOMAIN",
    "KUBE_CONTEXT",
    "IMAGE_TAG",
    "TENANT_VALUES",
    "ALTA_VERIFICADA",
    "RETRY",
    "INITIALIZE_ADMIN",
}
APIS = {"access", "events", "requests", "incidents", "problems", "knowledge"}


class ValidationError(Exception):
    pass


def require(condition, code):
    if not condition:
        raise ValidationError(code)


def private_json(path):
    source = Path(path)
    info = source.lstat()
    require(stat.S_ISREG(info.st_mode) and not info.st_mode & 0o077, "PRIVATE_FILE")
    return json.loads(source.read_text(encoding="utf-8"))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Jenkins:
    def __init__(self, url, auth_file):
        parsed = urlsplit(url)
        require(
            parsed.hostname
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment
            and (
                parsed.scheme == "https"
                or (
                    parsed.scheme == "http"
                    and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            ),
            "JENKINS_URL",
        )
        self.url = url.rstrip("/") + "/"
        auth = private_json(auth_file)
        require(
            set(auth) == {"username", "password"}
            and all(
                isinstance(value, str)
                and value
                and "\n" not in value
                and "\r" not in value
                for value in auth.values()
            )
            and ":" not in auth["username"],
            "JENKINS_AUTH",
        )
        self.headers = {
            "Authorization": "Basic "
            + base64.b64encode(
                (auth["username"] + ":" + auth["password"]).encode()
            ).decode()
        }
        self.opener = build_opener(
            ProxyHandler({}),
            NoRedirect(),
            HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        crumb = self.get("crumbIssuer/api/json")
        self.headers[crumb["crumbRequestField"]] = crumb["crumb"]

    def request(self, path, data=None):
        destination = urljoin(self.url, path)
        require(urlsplit(destination)[:2] == urlsplit(self.url)[:2], "JENKINS_ORIGIN")
        headers = {**self.headers, "Content-Type": "application/x-www-form-urlencoded"}
        return self.opener.open(
            Request(destination, data=data, headers=headers), timeout=20
        )

    def get(self, path):
        with self.request(path) as response:
            return json.load(response)

    def build(self, job, parameters, deadline):
        require(re.fullmatch(r"[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*", job), "JOB_NAME")
        job_path = "/".join("job/" + part for part in job.split("/")) + "/"
        public = {
            key: str(value).lower() if isinstance(value, bool) else value
            for key, value in parameters.items()
        }
        # No seguir la redirección que Jenkins usa al encolar el build.
        with self.request(
            job_path + "buildWithParameters", urlencode(public).encode()
        ) as response:
            queue = response.headers["Location"]
        require(urlsplit(queue)[:2] == urlsplit(self.url)[:2], "QUEUE_ORIGIN")
        while time.monotonic() < deadline:
            queued = self.get(queue.rstrip("/") + "/api/json")
            require(not queued.get("cancelled"), "QUEUE_CANCELLED")
            if queued.get("executable"):
                number = queued["executable"]["number"]
                break
            time.sleep(1)
        else:
            raise ValidationError("QUEUE_TIMEOUT")
        tree = "building,result,number,duration,actions[lastBuiltRevision[SHA1]]"
        while time.monotonic() < deadline:
            build = self.get(
                job_path + f"{number}/api/json?" + urlencode({"tree": tree})
            )
            if not build["building"]:
                return build
            time.sleep(2)
        raise ValidationError("BUILD_TIMEOUT")


def kube(context, namespace, *args):
    result = subprocess.run(
        ["kubectl", "--context", context, "-n", namespace, *args, "-o", "json"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    require(result.returncode == 0, "KUBERNETES_READ")
    return json.loads(result.stdout) if result.stdout.strip() else None


def snapshot(context, namespace, parameters):
    record = kube(context, namespace, "get", "configmap", "tenant-provision-state")
    state = json.loads(record["data"]["state.json"])
    request_id = record["metadata"]["labels"]["help-chair.io/provision-request"]
    require(
        request_id == parameters["REQUEST_ID"]
        and state["image_tag"] == parameters["IMAGE_TAG"],
        "STATE_IDENTITY",
    )
    # Kubectl filtra en el cliente; solo se captura la salida de metadatos, nunca data.
    result = subprocess.run(
        [
            "kubectl",
            "--context",
            context,
            "-n",
            namespace,
            "get",
            "secrets",
            "-o",
            (
                'go-template={"items":[{{range $i,$s := .items}}{{if $i}},{{end}}'
                '{"name":{{printf "%q" $s.metadata.name}},"uid":{{printf "%q" $s.metadata.uid}},'
                '"version":{{printf "%q" $s.metadata.resourceVersion}}}{{end}}]}'
            ),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    require(result.returncode == 0, "SECRET_METADATA")
    all_secrets = json.loads(result.stdout)["items"]
    secrets = {
        s["name"]: {"uid": s["uid"], "version": s["version"]}
        for s in all_secrets
        if not s["name"].startswith("sh.helm.release.")
    }
    revisions = sorted(
        "secret/" + s["name"]
        for s in all_secrets
        if s["name"].startswith("sh.helm.release.")
    )
    revisions += sorted(
        "configmap/" + item["metadata"]["name"]
        for item in kube(context, namespace, "get", "configmaps", "-l", "owner=helm")[
            "items"
        ]
    )
    pvcs = {
        p["metadata"]["name"]: p["metadata"]["uid"]
        for p in kube(context, namespace, "get", "pvc")["items"]
    }
    deployments = kube(context, namespace, "get", "deployments")["items"]
    present = {d["metadata"]["name"] for d in deployments}
    ready = all(
        d.get("status", {}).get("readyReplicas", 0) == d["spec"]["replicas"]
        for d in deployments
    )
    completed = set()
    for pod in kube(context, namespace, "get", "pods")["items"]:
        app = pod["metadata"].get("labels", {}).get("app.kubernetes.io/name")
        if app in APIS and any(
            s["name"] == "migrate"
            and s.get("state", {}).get("terminated", {}).get("exitCode") == 0
            for s in pod["status"].get("initContainerStatuses", [])
        ):
            completed.add(app)
    return {
        "status": state["status"],
        "attempt": state["attempt"],
        "request_id": request_id,
        "pending_notifications": len(state["outbox"]),
        "phase": state["stage"],
        "failed_stage": state.get("failed_stage"),
        "version": record["metadata"]["resourceVersion"],
        "secrets": secrets,
        "pvcs": pvcs,
        "helm_revisions": revisions,
        "all_deployments_ready": ready,
        "six_apis_present": APIS <= present,
        "six_migrations_completed": APIS <= completed,
    }


def validate_result(expected, result, state, before):
    require(
        state["attempt"] == before["attempt"] + 1
        and state["version"] != before["version"],
        "ATTEMPT_NOT_ADVANCED",
    )
    require(state["status"] == expected, "PROVISION_STATUS")
    if expected == "ready":
        wanted = "UNSTABLE" if state["pending_notifications"] else "SUCCESS"
        require(result == wanted, "BUILD_RESULT")
        require(
            state["all_deployments_ready"]
            and state["six_apis_present"]
            and state["six_migrations_completed"],
            "STACK_READINESS",
        )
    else:
        require(
            result == "FAILURE" and state["failed_stage"] == "install",
            "INSTALL_FAILURE",
        )


def validate_baseline(state, before, replay):
    require(before["request_id"] == state["request_id"], "BASELINE_IDENTITY")
    for kind in ("secrets", "pvcs"):
        require(
            all(state[kind].get(k) == v for k, v in before[kind].items()),
            "PERSISTENCE_CHANGED",
        )
    if replay:
        require(state["helm_revisions"] == before["helm_revisions"], "REINSTALLED")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "jenkins-url",
        "job",
        "auth-file",
        "parameters-file",
        "context",
        "source-sha",
        "output",
    ):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--expect", choices=("ready", "error"), required=True)
    parser.add_argument("--baseline")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    try:
        parameters = private_json(args.parameters_file)
        output = Path(args.output)
        require(
            not output.exists() and not output.parent.stat().st_mode & 0o077,
            "PRIVATE_OUTPUT",
        )
        require(
            re.fullmatch(r"[0-9a-f]{40}", args.source_sha)
            and parameters.get("IMAGE_TAG") == args.source_sha,
            "SOURCE_SHA",
        )
        require(not args.replay or args.baseline, "REPLAY_BASELINE")
        baseline = private_json(args.baseline)["state"] if args.baseline else None
        if baseline:
            require(
                baseline["request_id"] == parameters.get("REQUEST_ID"),
                "BASELINE_IDENTITY",
            )
        require(
            set(parameters) == PARAMETERS
            and parameters["AMBIENTE"] == "testing"
            and parameters["KUBE_CONTEXT"] == args.context,
            "TESTING_PARAMETERS",
        )
        require(
            all(isinstance(v, (str, bool)) for v in parameters.values()),
            "PARAMETER_TYPES",
        )
        require(
            re.fullmatch(r"[a-z0-9][a-z0-9-]*", parameters["EMPRESA"]), "TENANT_NAME"
        )
        namespace = parameters["EMPRESA"] + "-testing"
        record = kube(
            args.context,
            namespace,
            "get",
            "configmap",
            "tenant-provision-state",
            "--ignore-not-found",
        )
        previous = {"attempt": 0, "version": None}
        if record:
            require(
                record["metadata"]["labels"]["help-chair.io/provision-request"]
                == parameters["REQUEST_ID"],
                "STATE_IDENTITY",
            )
            previous = {
                "attempt": json.loads(record["data"]["state.json"])["attempt"],
                "version": record["metadata"]["resourceVersion"],
            }
        start = time.monotonic()
        client = Jenkins(args.jenkins_url, args.auth_file)
        build = client.build(args.job, parameters, start + 1800)
        source = {
            a["lastBuiltRevision"]["SHA1"]
            for a in build.get("actions", [])
            if a and a.get("lastBuiltRevision")
        }
        require(source == {args.source_sha}, "SCM_REVISION")
        state = snapshot(args.context, namespace, parameters)
        validate_result(args.expect, build["result"], state, previous)
        if args.baseline:
            validate_baseline(state, baseline, args.replay)
        receipt = {
            "job": args.job,
            "build": build["number"],
            "result": build["result"],
            "checkout_sha": next(iter(source)),
            "image_sha": parameters["IMAGE_TAG"],
            "namespace": namespace,
            "seconds": round(time.monotonic() - start, 3),
            "jenkins_seconds": build["duration"] / 1000,
            "state": state,
        }
        with output.open("x", encoding="utf-8") as target:
            os.chmod(output, 0o600)
            json.dump(receipt, target, indent=2)
            target.write("\n")
        print(
            json.dumps(
                {
                    "build": build["number"],
                    "result": build["result"],
                    "status": state["status"],
                    "notification_pending": bool(state["pending_notifications"]),
                }
            )
        )
    except Exception as error:  # noqa: BLE001 - errores externos pueden contener credenciales.
        code = (
            str(error) if isinstance(error, ValidationError) else type(error).__name__
        )
        parser.exit(1, "Verificación fallida: " + code + ". Sin salida privada.\n")


if __name__ == "__main__":
    main()
