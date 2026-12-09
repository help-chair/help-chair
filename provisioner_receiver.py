import json
import os
import subprocess
import threading
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.getenv("RECEIVER_HOST", "127.0.0.1")
PORT = int(os.getenv("RECEIVER_PORT", "8090"))

GATEWAY_NOTIFY_URL = os.getenv(
    "GATEWAY_NOTIFY_URL",
    "http://127.0.0.1:8000/api/internal/v1/provisioning/notifications",
)
NOTIFY_TOKEN = os.environ["PROVISIONER_NOTIFY_TOKEN"]
TRIGGER_TOKEN = os.getenv("PROVISIONER_TRIGGER_TOKEN", "")

TENANT_CREATE_SCRIPT = os.getenv(
    "TENANT_CREATE_SCRIPT",
    "/home/donitacosmica/Documents/School/help-chair/platform/deploy/cluster/tenant_create.py",
)
KUBE_CONTEXT = os.environ["KUBE_CONTEXT"]
DOMAIN = os.getenv("TENANT_DOMAIN", "help-chair.duckdns.org")
ENVIRONMENT = os.getenv("TENANT_ENVIRONMENT", "testing")
IMAGE_TAG = os.getenv("TENANT_IMAGE_TAG", "latest")
VERIFIED = os.getenv("TENANT_VERIFIED", "true").lower() in ("1", "true", "yes")
PLAN_ONLY = os.getenv("TENANT_PLAN_ONLY", "true").lower() in ("1", "true", "yes")
EXTRA_ARGS = json.loads(os.getenv("TENANT_EXTRA_ARGS_JSON", "[]"))


def to_dns_identifier(value: str, fallback: str) -> str:
    cleaned = "".join(
        ch if (ch.isascii() and (ch.isalnum() or ch == "-")) else "-"
        for ch in value.strip().lower()
    ).strip("-")
    while "--" in cleaned:
        cleaned = cleaned.replace("--", "-")
    if cleaned and cleaned[0].isalnum() and cleaned[-1].isalnum():
        return cleaned
    fb = "".join(
        ch if (ch.isascii() and (ch.isalnum() or ch == "-")) else "-"
        for ch in fallback.strip().lower()
    ).strip("-")
    while "--" in fb:
        fb = fb.replace("--", "-")
    return fb or "tenant"


def send_notification(
    request_id: str,
    subdomain: str,
    sequence: int,
    status: str,
    stage: str,
    duration_seconds: float,
    error_message: str | None = None,
) -> None:
    payload = {
        "schema_version": 1,
        "event_id": str(uuid.uuid4()),
        "request_id": request_id,
        "sequence": sequence,
        "tenant_id": subdomain,
        "environment": ENVIRONMENT,
        "namespace": f"{subdomain}-{ENVIRONMENT}",
        "host": f"{subdomain}.{DOMAIN}",
        "image_tag": IMAGE_TAG,
        "status": status,
        "stage": stage,
        "duration_seconds": round(duration_seconds, 2),
    }
    if error_message:
        payload["error"] = error_message

    req = urllib.request.Request(
        GATEWAY_NOTIFY_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {NOTIFY_TOKEN}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(
                f"[notify] req={request_id} seq={sequence} stage={stage} -> {resp.status}"
            )
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"[notify-err] req={request_id} seq={sequence} HTTP {exc.code}: {body}")
    except Exception as exc:
        print(f"[notify-err] req={request_id} seq={sequence}: {exc}")


def run_provision(data: dict) -> None:
    request_id = str(data.get("request_id", ""))
    raw_subdomain = str(data.get("subdomain", "")).strip()
    if not request_id or not raw_subdomain:
        print(f"[skip] payload incompleto: {data}")
        return

    subdomain = to_dns_identifier(raw_subdomain, "tenant")
    raw_company = str(data.get("company_name") or subdomain)
    empresa_dns = to_dns_identifier(raw_company, subdomain)

    cmd = [
        "python3",
        TENANT_CREATE_SCRIPT,
        "--empresa",
        empresa_dns,
        "--subdominio",
        subdomain,
        "--domain",
        DOMAIN,
        "--context",
        KUBE_CONTEXT,
        "--environment",
        ENVIRONMENT,
        "--image-tag",
        IMAGE_TAG,
    ]
    if VERIFIED:
        cmd.append("--verified")
    if PLAN_ONLY:
        cmd.append("--plan-only")
    cmd.extend(EXTRA_ARGS)

    print(
        f"[start] req={request_id} subdomain={subdomain} empresa={empresa_dns} cmd={' '.join(cmd)}"
    )
    send_notification(request_id, subdomain, 1, "provisioning", "preparing", 0.5)

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.stdout:
            print(f"[tenant_create stdout]\n{proc.stdout.strip()}")
        if proc.stderr:
            print(f"[tenant_create stderr]\n{proc.stderr.strip()}")

        if proc.returncode == 0:
            send_notification(request_id, subdomain, 2, "provisioning", "install", 3.0)
            send_notification(request_id, subdomain, 3, "ready", "ready", 5.0)
            print(f"[done] req={request_id} subdomain={subdomain} OK")
        else:
            err_msg = (proc.stderr or proc.stdout or f"exit code {proc.returncode}")[
                -500:
            ]
            send_notification(
                request_id, subdomain, 2, "error", "install", 3.0, err_msg
            )
            print(f"[fail] req={request_id} subdomain={subdomain} rc={proc.returncode}")
    except Exception as exc:
        send_notification(request_id, subdomain, 2, "error", "preparing", 1.0, str(exc))
        print(f"[exc] req={request_id}: {exc}")


class TriggerHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, body: dict) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self) -> None:
        if self.path != "/trigger":
            self._send_json(404, {"error": "not_found"})
            return

        if TRIGGER_TOKEN:
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {TRIGGER_TOKEN}":
                self._send_json(401, {"error": "unauthorized"})
                return

        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        try:
            data = json.loads(raw_body.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "invalid_json"})
            return

        threading.Thread(target=run_provision, args=(data,), daemon=True).start()
        self._send_json(202, {"accepted": True, "request_id": data.get("request_id")})

    def log_message(self, format: str, *args) -> None:
        return


if __name__ == "__main__":
    server = ThreadingHTTPServer((HOST, PORT), TriggerHandler)
    print(
        f"Receptor escuchando en http://{HOST}:{PORT}/trigger (plan_only={PLAN_ONLY})"
    )
    server.serve_forever()
