"""Initialize an administrator through Access API; sensitive mail outbox in a Secret."""

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import uuid

from provision_support import Cluster, labels, lock, owned, private, unlock
import tenant_create
from tenant_provision import manifest_digest
import yaml

# Commands contain no credentials or registration data. Private payload travels on stdin.
BOOTSTRAP = r"""
import json,os,sys,urllib.request,urllib.error
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k): return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
p=json.load(sys.stdin); probe=p.get('probe',False)
request=urllib.request.Request('http://127.0.0.1:'+str(int(os.environ['PORT']))+('/health/ready' if probe else '/internal/v1/bootstrap-admin'),
    data=None if probe else json.dumps(p['registration']).encode(),headers={'Host':p['host'],'Content-Type':'application/json','Authorization':'Bearer '+os.environ['PROVISIONER_TOKEN']})
try:
    with opener.open(request,timeout=15) as response:
        body=response.read(8193)
        print(json.dumps({'status':response.status,'body':json.loads(body) if len(body)<=8192 else {}}))
except urllib.error.HTTPError as error:
    print(json.dumps({'status':error.code}))
"""

SEND_MAIL = r"""
import json,sys,ssl,smtplib
from email.message import EmailMessage
p=json.load(sys.stdin); c=p['smtp']; message=EmailMessage()
message['From']=c['MAIL_FROM']; message['To']=p['correo']; message['Subject']='Activa tu cuenta de Help Chair'
message['Message-ID']=p['message_id']
message.set_content(chr(10).join(['Hola '+p['nombre']+',','','Activa tu cuenta en:',p['link'],'','Vence: '+p['expires_at'],'Si no solicitaste esta cuenta, ignora este mensaje.']))
context=ssl.create_default_context()
factory=smtplib.SMTP_SSL if c['SMTP_SECURITY']=='ssl' else smtplib.SMTP
kwargs={'context':context} if c['SMTP_SECURITY']=='ssl' else {}
with factory(c['SMTP_HOST'],int(c['SMTP_PORT']),timeout=15,**kwargs) as smtp:
    if c['SMTP_SECURITY']=='starttls': smtp.starttls(context=context)
    if c.get('SMTP_USER'): smtp.login(c['SMTP_USER'],c['SMTP_PASSWORD'])
    refused=smtp.send_message(message)
    print(json.dumps({'accepted':not bool(refused)}))
"""


def read_registration(path):
    data = json.loads(private.private_file(path))
    if set(data) != {"nombre", "correo", "host"} or any(
        not isinstance(v, str) or not v for v in data.values()
    ):
        raise ValueError("Solicitud privada incompleta.")
    if len(data["nombre"]) > 120 or any(
        c in data["nombre"] + data["correo"] for c in "\r\n"
    ):
        raise ValueError("Identidad de administrador inválida.")
    if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", data["correo"]):
        raise ValueError("Correo inválido.")
    if len(data["host"]) > 253 or any(
        not re.fullmatch(r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", p)
        for p in data["host"].split(".")
    ):
        raise ValueError("Host inválido.")
    return data


def read_smtp(path, environment):
    config = {}
    allowed = {
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_SECURITY",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "MAIL_FROM",
    }
    for line in private.private_file(path).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or key not in allowed or key in config:
            raise ValueError("Configuración SMTP inválida.")
        config[key] = value
    if not {"SMTP_HOST", "SMTP_PORT", "SMTP_SECURITY", "MAIL_FROM"} <= config.keys():
        raise ValueError("Faltan parámetros SMTP.")
    if not config["SMTP_HOST"] or not 1 <= int(config["SMTP_PORT"]) <= 65535:
        raise ValueError("Destino SMTP inválido.")
    if config["SMTP_SECURITY"] not in {"ssl", "starttls", "plain"} or (
        environment == "production" and config["SMTP_SECURITY"] == "plain"
    ):
        raise ValueError("SMTP requiere TLS en producción.")
    if bool(config.get("SMTP_USER")) != bool(config.get("SMTP_PASSWORD")):
        raise ValueError("Credenciales SMTP incompletas.")
    if any(c in config["MAIL_FROM"] for c in "\r\n") or "@" not in config["MAIL_FROM"]:
        raise ValueError("Remitente inválido.")
    return config


def write_record(cluster, record, envelope):
    record["data"] = {
        "envelope.json": base64.b64encode(json.dumps(envelope).encode()).decode()
    }
    return cluster.save(record, bool(record["metadata"].get("resourceVersion")))


def initialize_locked(cluster, args):
    expected = labels(args)
    registration = read_registration(args.admin_request_file)
    smtp = read_smtp(args.admin_smtp_file, args.environment)
    digest = hashlib.sha256(
        json.dumps(registration, sort_keys=True).encode()
    ).hexdigest()
    state = cluster.get("configmap", "tenant-provision-state")
    owned(state, expected)
    provision = json.loads(state["data"]["state.json"])
    if provision["status"] != "ready":
        raise ValueError("La infraestructura no está lista.")
    manifest = cluster.command(
        [
            "helm",
            "get",
            "manifest",
            cluster.namespace,
            "--kube-context",
            args.context,
            "-n",
            cluster.namespace,
        ]
    )
    if (
        manifest_digest([d for d in yaml.safe_load_all(manifest) if d])
        != provision["digest"]
    ):
        raise ValueError("La instalación cambió.")
    ingress = cluster.get("ingress", args.empresa)
    hosts = [r["host"] for r in ingress.get("spec", {}).get("rules", [])]
    if hosts != [registration["host"]]:
        raise ValueError("El host no corresponde al stack.")
    if args.environment == "production" and not any(
        registration["host"] in t.get("hosts", [])
        for t in ingress["spec"].get("tls", [])
    ):
        raise ValueError("El enlace de producción requiere ingress TLS.")
    deployment = cluster.get("deployment", "access")
    env = next(
        c["env"]
        for c in deployment["spec"]["template"]["spec"]["containers"]
        if c["name"] == "app"
    )
    if not any(
        e["name"] == "PROVISIONER_TOKEN" and "secretKeyRef" in e.get("valueFrom", {})
        for e in env
    ):
        raise ValueError("Accesos necesita PROVISIONER_TOKEN mediante Secret.")
    record = cluster.get("secret", "admin-invitation")
    if record:
        owned(record, expected)
        envelope = json.loads(base64.b64decode(record["data"]["envelope.json"]))
        if envelope["request_digest"] != digest:
            raise ValueError("La solicitud de administrador cambió.")
        if envelope["status"] == "sent":
            return {"status": "smtp_accepted", "replayed": True}
        if envelope["status"] != "pending":
            raise ValueError(
                "Resultado de creación ambiguo; recuperación de Accesos requerida."
            )
    else:
        probe = json.loads(
            cluster.call(
                "exec",
                "deployment/access",
                "-c",
                "app",
                "-i",
                "--",
                "python",
                "-c",
                BOOTSTRAP,
                obj={"probe": True, "host": registration["host"]},
            )
        )
        if probe.get("status") != 200:
            raise ValueError("Accesos no está disponible para el host de la empresa.")
        envelope = {
            **registration,
            "request_digest": digest,
            "status": "creating",
            "message_id": "<" + str(uuid.uuid4()) + "@" + registration["host"] + ">",
        }
        record = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": "admin-invitation", "labels": expected},
            "type": "Opaque",
        }
        record = write_record(cluster, record, envelope)
        # From this point a lost response must never cause another bootstrap attempt.
        reply = json.loads(
            cluster.call(
                "exec",
                "deployment/access",
                "-c",
                "app",
                "-i",
                "--",
                "python",
                "-c",
                BOOTSTRAP,
                obj={
                    "registration": {
                        "nombre": registration["nombre"],
                        "correo": registration["correo"],
                    },
                    "host": registration["host"],
                },
            )
        )
        if reply.get("status") != 201:
            raise ValueError(
                "Creación no confirmada; no se interpreta 409 como entrega."
            )
        body = reply["body"]
        uuid.UUID(body["usuario_id"])
        expiry = datetime.fromisoformat(body["expira_en"].replace("Z", "+00:00"))
        if (
            expiry.tzinfo is None
            or expiry <= datetime.now(timezone.utc)
            or not re.fullmatch(r"[A-Za-z0-9_-]{32,512}", body["token_activacion"])
        ):
            raise ValueError("Invitación inválida.")
        envelope.update(
            status="pending",
            token=body["token_activacion"],
            user_id=body["usuario_id"],
            expires_at=expiry.isoformat(),
        )
        record = write_record(cluster, record, envelope)
    if datetime.fromisoformat(envelope["expires_at"]) <= datetime.now(timezone.utc):
        raise ValueError("La invitación expiró; recuperar mediante Accesos.")
    scheme = (
        "https"
        if args.environment == "production" or ingress.get("spec", {}).get("tls")
        else "http"
    )
    message = {
        **envelope,
        "link": scheme
        + "://"
        + registration["host"]
        + "/activar#token="
        + envelope["token"],
        "smtp": smtp,
    }
    reply = json.loads(
        cluster.call(
            "exec",
            "deployment/access",
            "-c",
            "app",
            "-i",
            "--",
            "python",
            "-c",
            SEND_MAIL,
            obj=message,
        )
    )
    if reply.get("accepted") is not True:
        raise ValueError("SMTP no confirmó aceptación; invitación conservada.")
    receipt = {
        k: envelope[k]
        for k in ("request_digest", "message_id", "user_id", "expires_at")
    }
    receipt["status"] = "sent"
    write_record(cluster, record, receipt)
    return {"status": "smtp_accepted", "replayed": False}


def execute(args):
    if args.environment not in {"testing", "production"} or not re.fullmatch(
        r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?", args.empresa
    ):
        raise ValueError("Identidad inválida.")
    uuid.UUID(args.request_id)
    namespace = args.empresa + "-" + args.environment
    if len(namespace) > 63:
        raise ValueError("Namespace inválido.")
    cluster = Cluster(tenant_create.command, args.context, namespace)
    owned(cluster.get("namespace", namespace), labels(args))
    lease = lock(cluster, labels(args), str(uuid.uuid4()))
    try:
        return initialize_locked(cluster, args)
    finally:
        unlock(cluster, lease)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key, variable in (
        ("empresa", "EMPRESA"),
        ("environment", "AMBIENTE"),
        ("context", "KUBE_CONTEXT"),
        ("request-id", "REQUEST_ID"),
        ("admin-request-file", "ADMIN_REQUEST_FILE"),
        ("admin-smtp-file", "ADMIN_SMTP_FILE"),
    ):
        parser.add_argument(
            "--" + key,
            default=os.environ.get(variable),
            required=not os.environ.get(variable),
        )
    try:
        print(json.dumps(execute(parser.parse_args())))
    except Exception:
        print(
            json.dumps(
                {
                    "status": "error",
                    "detail": "Revisar invitación y estado privado; no se muestran datos sensibles.",
                }
            )
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
