#!/usr/bin/env python3
"""Comprueba, sobre el chart ya renderizado, lo que la tarea de Eventos exige.

Uso:  python3 check_events.py <renderizado.yaml> [<renderizado.yaml> ...]
Lo ejecuta check.sh (y por tanto `make helm-check` y Jenkins). Sale con código 1 si algo no se cumple.
"""

import sys

import yaml

PROBE_PATHS = {
    "startupProbe": "/health/live",
    "livenessProbe": "/health/live",
    "readinessProbe": "/health/ready",
}


def check(path: str) -> list[str]:
    docs = [d for d in yaml.safe_load_all(open(path, encoding="utf-8")) if d]
    by = {(d["kind"], d["metadata"]["name"]): d for d in docs}
    errors: list[str] = []

    def need(kind: str, name: str):
        doc = by.get((kind, name))
        if doc is None:
            errors.append(f"falta {kind}/{name}")
        return doc

    for (kind, name), doc in by.items():  # todos los servicios, no solo Eventos
        if kind == "ConfigMap" and name.endswith("-config"):
            raw = doc.get("data", {}).get("WEB_CONCURRENCY", "")
            if not raw.isdigit() or int(raw) < 1:
                errors.append(
                    f"{name}: WEB_CONCURRENCY debe ser un entero >= 1 (vale {raw!r})"
                )

    dep = need("Deployment", "events")
    if dep:
        spec = dep["spec"]["template"]["spec"]
        app = next(c for c in spec["containers"] if c["name"] == "app")
        for probe, expected in PROBE_PATHS.items():
            got = (app.get(probe) or {}).get("httpGet", {}).get("path")
            if got != expected:
                errors.append(
                    f"events: {probe} debe apuntar a {expected} (apunta a {got})"
                )
        for kind in ("requests", "limits"):
            res = (app.get("resources") or {}).get(kind) or {}
            if not (res.get("cpu") and res.get("memory")):
                errors.append(f"events: resources.{kind} debe declarar cpu y memory")
        inits = [c["name"] for c in spec.get("initContainers", [])]
        migrate_job = any(k == "Job" and "migrate" in n for (k, n) in by)
        if "migrate" not in inits and not migrate_job:
            errors.append(
                "events: las migraciones deben correr como initContainer o como Job"
            )
        names = {e["name"] for e in app.get("env", [])}
        for var in ("SECRET_KEY", "DATABASE_URL"):
            if var not in names:
                errors.append(f"events: falta la variable {var} en el contenedor")
        if not any("hc-events" in c.get("image", "") for c in spec["containers"]):
            errors.append("events: la imagen debe ser hc-events")
    cfg = by.get(("ConfigMap", "events-config"), {}).get("data", {})
    if cfg.get("ALLOW_ACTOR_HEADER", "false") != "false":
        errors.append(
            "events: ALLOW_ACTOR_HEADER debe ser false (la cabecera X-Actor-Ref es falsificable)"
        )
    if cfg.get("DEBUG") != "false":
        errors.append("events: DEBUG debe ser false")
    for name in ("events-routing", "events-outbox"):
        worker = need("Deployment", name)
        if worker:
            c = worker["spec"]["template"]["spec"]["containers"][0]
            if not c.get("command"):
                errors.append(f"{name}: sin comando")
    seed = need("Job", "events-seed-priority")
    if seed and "helm.sh/hook" not in seed["metadata"].get("annotations", {}):
        errors.append("events-seed-priority: debe ser un hook de Helm")
    if ("Service", "events") not in by:
        errors.append("falta el Service events")
    return errors


def main() -> int:
    failed = False
    for path in sys.argv[1:]:
        errors = check(path)
        if errors:
            failed = True
            print(f"{path}: Eventos no cumple:")
            for error in errors:
                print(f"  - {error}")
        else:
            print(
                f"OK ({path.rsplit('/', 1)[-1]}): sondas, recursos, migraciones, workers y Job de Eventos"
            )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
