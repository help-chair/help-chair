"""Suspender y reactivar el stack de una empresa (escala a 0 y a lo que había). #352

Cambia réplicas, la suspensión de los CronJob, el Ingress (hacia la página de empresa
suspendida) y el estado de la empresa en el ConfigMap estado-empresa. No borra el
namespace, los PVC ni los Secrets. Solo toca objetos del chart
(etiqueta app.kubernetes.io/part-of=help-chair).
"""

import argparse
import datetime
import json
import os
import re
import shlex
import subprocess

PART_OF = "app.kubernetes.io/part-of=help-chair"
COMPONENT = "app.kubernetes.io/component"
# Réplicas (o suspensión) que tenía el objeto antes de suspenderlo.
SAVED = "help-chair.io/before-suspend"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")
ENVIRONMENTS = {"testing", "production"}
KINDS = "deployment,statefulset,cronjob"
# Página "empresa suspendida" y registro del estado (templates/suspension.yaml del chart).
PAGE = "suspendida"
PAGE_PORT = 8080
STATE = "estado-empresa"
STATE_LABEL = "help-chair.io/estado"
# Reglas del Ingress antes de suspender, para restaurarlas tal cual.
RULES_SAVED = "help-chair.io/rules-before-suspend"


def command(argv):
    result = subprocess.run(
        argv, capture_output=True, text=True, timeout=600, check=False
    )
    if result.returncode:
        # La salida de kubectl puede incluir configuración; no se imprime.
        raise ValueError(f"Falló: {' '.join(argv[:6])} ...")
    return result.stdout


def namespace_of(args):
    """Namespace explícito o <empresa>-<ambiente>, como en alta-empresa.md."""
    if not args.context:
        raise ValueError("Falta KUBE_CONTEXT: no se usa el contexto implícito.")
    if args.namespace:
        name = args.namespace
    else:
        if not args.empresa or args.environment not in ENVIRONMENTS:
            raise ValueError("Define NAMESPACE, o bien EMPRESA y AMBIENTE (testing|production).")
        name = f"{args.empresa}-{args.environment}"
    if not LABEL.fullmatch(name) or len(name) > 63:
        raise ValueError("Namespace inválido.")
    return name


def read_workloads(kube):
    """Objetos del chart en el namespace, como {tipo: [objeto, ...]}.

    La página de suspensión va aparte (clave "page"), porque se enciende al suspender.
    """
    out = json.loads(command(kube + ["get", KINDS, "-l", PART_OF, "-o", "json"]))
    groups = {"Deployment": [], "StatefulSet": [], "CronJob": [], "page": None}
    for item in out["items"]:
        if item["kind"] == "Deployment" and item["metadata"]["name"] == PAGE:
            groups["page"] = item
        else:
            groups[item["kind"]].append(item)
    if not any(groups[k] for k in ("Deployment", "StatefulSet", "CronJob")):
        raise ValueError(
            "El namespace no tiene objetos del chart de Help Chair; no se toca nada."
        )
    return groups


def read_ingresses(kube):
    out = json.loads(command(kube + ["get", "ingress", "-l", PART_OF, "-o", "json"]))
    return out["items"]


def read_state(kube):
    """Estado registrado (activa | suspendida), o None si el chart aún no tiene estado-empresa."""
    out = json.loads(command(kube + ["get", "configmap", "-l", PART_OF, "-o", "json"]))
    for item in out["items"]:
        if item["metadata"]["name"] == STATE:
            return (item.get("data") or {}).get("estado") or "activa"
    return None


def ref(item):
    return f"{item['kind'].lower()}/{item['metadata']['name']}"


def saved(item):
    return (item["metadata"].get("annotations") or {}).get(SAVED)


def page_rules(rules):
    """Las mismas reglas (hosts) del Ingress, con todo el tráfico hacia la página."""
    backend = {"service": {"name": PAGE, "port": {"number": PAGE_PORT}}}
    page = []
    for rule in rules:
        new = {k: v for k, v in rule.items() if k != "http"}
        new["http"] = {"paths": [{"path": "/", "pathType": "Prefix", "backend": backend}]}
        page.append(new)
    return page


def shows_page(ingress):
    rules = ingress["spec"].get("rules") or []
    return bool(rules) and rules == page_rules(rules)


def replace_rules(ingress, rules):
    patch_ops = [{"op": "replace", "path": "/spec/rules", "value": rules}]
    return ["patch", ref(ingress), "--type=json", "-p", json.dumps(patch_ops)]


def set_state(state, now=None):
    now = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = {"data": {"estado": state, "desde": now}}
    return [
        ["patch", f"configmap/{STATE}", "--type=merge", "-p", json.dumps(data)],
        ["label", f"configmap/{STATE}", f"{STATE_LABEL}={state}", "--overwrite"],
    ]


def plan_page_on(groups, ingresses):
    """Enciende la página y apunta el Ingress hacia ella (antes de apagar las apps)."""
    page = groups.get("page")
    pending = [i for i in ingresses if not shows_page(i)]
    if page is None or not pending:
        return []
    steps = []
    if page["spec"].get("replicas", 0) < 1:
        steps.append(["scale", ref(page), "--replicas=1"])
    steps.append(["rollout", "status", ref(page), "--timeout=120s"])
    for ingress in pending:
        rules = ingress["spec"].get("rules") or []
        steps.append(["annotate", ref(ingress), f"{RULES_SAVED}={json.dumps(rules)}", "--overwrite"])
        steps.append(replace_rules(ingress, page_rules(rules)))
    return steps


def plan_page_off(groups, ingresses):
    """Restaura el Ingress (después de que las apps están listas) y apaga la página."""
    steps = []
    for ingress in ingresses:
        saved_rules = (ingress["metadata"].get("annotations") or {}).get(RULES_SAVED)
        if shows_page(ingress) and saved_rules:
            steps.append(replace_rules(ingress, json.loads(saved_rules)))
        if saved_rules:
            steps.append(["annotate", ref(ingress), RULES_SAVED + "-"])
    page = groups.get("page")
    if page is not None and page["spec"].get("replicas", 0) > 0:
        steps.append(["scale", ref(page), "--replicas=0"])
    return steps


INFRA_COMPONENTS = {"broker"}  # Deployments que se tratan como infraestructura, igual que las BD


def is_infra(item):
    labels = item["metadata"].get("labels") or {}
    return item["kind"] == "StatefulSet" or labels.get(COMPONENT) in INFRA_COMPONENTS


def layers(groups):
    """(apps, infraestructura): la infraestructura son las BD (StatefulSet) y el broker."""
    workloads = groups["Deployment"] + groups["StatefulSet"]
    return [i for i in workloads if not is_infra(i)], [i for i in workloads if is_infra(i)]


def plan_suspend(groups, ingresses=(), state=None):
    """Lista de comandos kubectl (sin prefijo).

    Primero la página (para que nadie vea errores), luego CronJobs y apps, luego BD y
    broker, y al final el estado.
    """
    steps = plan_page_on(groups, ingresses)
    for item in groups["CronJob"]:
        if not item["spec"].get("suspend"):
            steps.append(["annotate", ref(item), f"{SAVED}=running", "--overwrite"])
            steps.append(["patch", ref(item), "-p", '{"spec":{"suspend":true}}'])
    apps, infra = layers(groups)
    for item in apps + infra:
        replicas = item["spec"].get("replicas", 1)
        if replicas > 0:
            steps.append(["annotate", ref(item), f"{SAVED}={replicas}", "--overwrite"])
            steps.append(["scale", ref(item), "--replicas=0"])
    if state is not None and (steps or state != "suspendida"):
        steps += set_state("suspendida")
    return steps


def plan_resume(groups, ingresses=(), state=None):
    """Primero BD y broker (y esperar a que estén listos), luego las apps,
    luego el Ingress de vuelta y al final el estado."""
    steps = []
    for layer in layers(groups)[::-1]:  # infraestructura, luego apps
        restored = [item for item in layer if saved(item) is not None]
        for item in restored:  # lo que estaba en 0 antes de suspender no se enciende
            steps.append(["scale", ref(item), f"--replicas={int(saved(item))}"])
            steps.append(["annotate", ref(item), SAVED + "-"])
        for item in restored:
            steps.append(["rollout", "status", ref(item), "--timeout=300s"])
    for item in groups["CronJob"]:
        if saved(item) is not None:
            steps.append(["patch", ref(item), "-p", '{"spec":{"suspend":false}}'])
            steps.append(["annotate", ref(item), SAVED + "-"])
    steps += plan_page_off(groups, ingresses)
    if state is not None and (steps or state != "activa"):
        steps += set_state("activa")
    return steps


def execute(args):
    namespace = namespace_of(args)
    kube = ["kubectl", "--context", args.context, "-n", namespace]
    command(kube + ["get", "namespace", namespace])
    groups = read_workloads(kube)
    ingresses = read_ingresses(kube)
    state = read_state(kube)
    if args.action == "status":
        print(f"{namespace}: {state or 'sin registro (chart anterior a #352)'}")
        return
    if state is None or (ingresses and groups["page"] is None):
        print(
            "Aviso: el chart instalado es anterior a #352 (sin página de suspensión o sin "
            "estado-empresa). Solo se escalan las cargas; actualiza el chart para el resto."
        )
    plan = plan_suspend if args.action == "suspend" else plan_resume
    steps = plan(groups, ingresses, state)
    if not steps:
        print(f"{namespace}: nada que hacer ({args.action}).")
        return
    if args.dry_run or not args.confirm:
        for step in steps:  # se puede copiar tal cual a una shell
            print(shlex.join(kube + step))
        if not args.dry_run:
            raise ValueError(
                "Esto cambiaría el stack. Revisa los comandos y repite con CONFIRMAR=1."
            )
        return
    for step in steps:
        command(kube + step)
    final = "suspendida" if args.action == "suspend" else "activa"
    print(f"{namespace}: {args.action} aplicado ({len(steps)} pasos). Estado: {final}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["suspend", "resume", "status"])
    for option, variable in (
        ("empresa", "EMPRESA"),
        ("environment", "AMBIENTE"),
        ("namespace", "NAMESPACE"),
        ("context", "KUBE_CONTEXT"),
    ):
        parser.add_argument("--" + option, default=os.environ.get(variable))
    parser.add_argument(
        "--confirm", action="store_true", default=os.environ.get("CONFIRMAR") == "1"
    )
    parser.add_argument(
        "--dry-run", action="store_true", default=os.environ.get("DRY_RUN") == "1"
    )
    args = parser.parse_args()
    try:
        execute(args)
    except ValueError as error:
        print(str(error))
        return 1
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, json.JSONDecodeError):
        print("Operación detenida. Revisa el contexto, los permisos y el estado del stack.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
