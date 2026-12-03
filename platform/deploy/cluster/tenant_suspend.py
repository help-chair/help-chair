"""Suspender y reactivar el stack de una empresa (escala a 0 y a lo que había). #352

Solo cambia réplicas y la suspensión de los CronJob. No borra el namespace, los PVC
ni los Secrets, y no cambia el estado de la empresa en el directorio.
Solo toca objetos del chart (etiqueta app.kubernetes.io/part-of=help-chair).
"""

import argparse
import json
import os
import re
import subprocess

PART_OF = "app.kubernetes.io/part-of=help-chair"
# Réplicas (o suspensión) que tenía el objeto antes de suspenderlo.
SAVED = "help-chair.io/before-suspend"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")
ENVIRONMENTS = {"testing", "production"}
KINDS = "deployment,statefulset,cronjob"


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
    """Objetos del chart en el namespace, como {tipo: [objeto, ...]}."""
    out = json.loads(command(kube + ["get", KINDS, "-l", PART_OF, "-o", "json"]))
    groups = {"Deployment": [], "StatefulSet": [], "CronJob": []}
    for item in out["items"]:
        groups[item["kind"]].append(item)
    if not any(groups.values()):
        raise ValueError(
            "El namespace no tiene objetos del chart de Help Chair; no se toca nada."
        )
    return groups


def ref(item):
    return f"{item['kind'].lower()}/{item['metadata']['name']}"


def saved(item):
    return (item["metadata"].get("annotations") or {}).get(SAVED)


def plan_suspend(groups):
    """Lista de comandos kubectl (sin prefijo): primero apps, luego BD y broker."""
    steps = []
    for item in groups["CronJob"]:
        if not item["spec"].get("suspend"):
            steps.append(["annotate", ref(item), f"{SAVED}=running", "--overwrite"])
            steps.append(["patch", ref(item), "-p", '{"spec":{"suspend":true}}'])
    for kind in ("Deployment", "StatefulSet"):
        for item in groups[kind]:
            replicas = item["spec"].get("replicas", 1)
            if replicas > 0:
                steps.append(["annotate", ref(item), f"{SAVED}={replicas}", "--overwrite"])
                steps.append(["scale", ref(item), "--replicas=0"])
    return steps


def plan_resume(groups):
    """Primero BD y broker (y esperar a que estén listos), luego las apps."""
    steps = []
    for kind in ("StatefulSet", "Deployment"):
        for item in groups[kind]:
            before = saved(item)
            if before is None:
                continue  # estaba en 0 antes de suspender: no se enciende
            steps.append(["scale", ref(item), f"--replicas={int(before)}"])
            steps.append(["annotate", ref(item), SAVED + "-"])
        if kind == "StatefulSet":
            for item in groups[kind]:
                if saved(item) is not None:
                    steps.append(["rollout", "status", ref(item), "--timeout=300s"])
    for item in groups["Deployment"]:
        if saved(item) is not None:
            steps.append(["rollout", "status", ref(item), "--timeout=300s"])
    for item in groups["CronJob"]:
        if saved(item) is not None:
            steps.append(["patch", ref(item), "-p", '{"spec":{"suspend":false}}'])
            steps.append(["annotate", ref(item), SAVED + "-"])
    return steps


def execute(args):
    namespace = namespace_of(args)
    kube = ["kubectl", "--context", args.context, "-n", namespace]
    command(kube + ["get", "namespace", namespace])
    groups = read_workloads(kube)
    steps = (plan_suspend if args.action == "suspend" else plan_resume)(groups)
    if not steps:
        print(f"{namespace}: nada que hacer ({args.action}).")
        return
    if args.dry_run or not args.confirm:
        for step in steps:
            print("kubectl -n", namespace, *step)
        if not args.dry_run:
            raise ValueError(
                "Esto cambiaría el stack. Revisa los comandos y repite con CONFIRMAR=1."
            )
        return
    for step in steps:
        command(kube + step)
    print(
        f"{namespace}: {args.action} aplicado ({len(steps)} pasos). "
        "El estado de la empresa en el directorio no se cambió."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["suspend", "resume"])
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
