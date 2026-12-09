#!/usr/bin/env python3
"""Despliegue a producción con aprobación previa (#360).

Lo ejecuta platform/deploy/Jenkinsfile.production después de la aprobación manual.
Guía completa: docs/runbooks/despliegue-produccion.md

  images  Comprueba que las 7 imágenes existan en GHCR con el SHA y con la versión, y que las
          dos etiquetas apunten al mismo digest. Puede esperar a que el workflow las publique.
  plan    Imprime los comandos de un despliegue sin tocar el clúster.
  deploy  Actualiza los releases existentes (frontend global y cada empresa), ejecuta los smoke
          tests y, si algo falla, revierte todo lo actualizado a su revisión anterior.

Solo actualiza releases que ya existen: una empresa nueva se instala con `make tenant-create`.
Conserva los valores propios de cada empresa (host, tenantId, Secrets externos) con
--reset-then-reuse-values y solo cambia la etiqueta de imagen y el perfil de producción.

Salida: 0 desplegado · 1 falló y se revirtió · 2 datos o estado inválidos (no se tocó nada) ·
3 el rollback también falló (revisión manual inmediata).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STACK = "platform/deploy/helm/stack"
FRONTEND = "platform/deploy/helm/frontend"
PROFILE = f"{STACK}/values-production.yaml"
SMOKE = "platform/deploy/smoke-ready.sh"
REPORTS = ".release-reports"

REGISTRY = "ghcr.io"
OWNER = "help-chair"
IMAGES = ("events", "access", "requests", "incidents", "problems", "knowledge", "frontend")
MANIFEST_TYPES = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)

VERSION = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
SHA = re.compile(r"[0-9a-f]{40}")
TENANT = re.compile(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?-production")
APPROVER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@-]{0,63}")
# JCasC no admite valores vacíos: estas palabras significan "sin configurar".
UNSET = {"", "pendiente", "ninguna"}

OK, ROLLED_BACK, INVALID, ROLLBACK_FAILED = 0, 1, 2, 3


class ReleaseError(Exception):
    def __init__(self, message: str, code: int = INVALID):
        super().__init__(message)
        self.code = code


class CommandError(Exception):
    def __init__(self, argv: list[str], returncode: int, output: str):
        tail = "\n".join(output.strip().splitlines()[-15:])
        super().__init__(f"'{' '.join(argv[:3])} …' terminó con código {returncode}\n{tail}".rstrip())
        self.returncode = returncode


class CheckError(Exception):
    pass


@dataclass
class Release:
    name: str
    namespace: str
    chart: str
    values: tuple[str, ...]
    image_key: str
    smoke: bool
    previous: int | None = None
    current: int | None = None
    result: str = "pendiente"


# --------------------------------------------------------------------------- validación


def parse_tenants(text: str | None) -> list[str]:
    raw = (text or "").strip()
    if raw.lower() in UNSET:
        raise ReleaseError(
            "Sin empresas que desplegar: define PRODUCTION_TENANTS (namespaces <empresa>-production)."
        )
    tenants: list[str] = []
    for item in re.split(r"[\s,]+", raw):
        if not item:
            continue
        if not TENANT.fullmatch(item) or len(item) > 63:
            raise ReleaseError(f"Namespace de producción inválido: {item!r} (formato <empresa>-production).")
        if item not in tenants:
            tenants.append(item)
    return tenants


def validate(args: argparse.Namespace, approver: bool = True) -> None:
    if not VERSION.fullmatch(args.version or ""):
        raise ReleaseError(f"Versión inválida: {args.version!r}. Se esperaba vMAYOR.MENOR.PARCHE, p. ej. v1.0.0.")
    if not SHA.fullmatch(args.image_tag or ""):
        raise ReleaseError("IMAGE_TAG debe ser el SHA completo (40 caracteres hexadecimales) del commit etiquetado.")
    if approver and not APPROVER.fullmatch(args.approver or ""):
        raise ReleaseError("Falta el aprobador (usuario de Jenkins que aprobó el despliegue).")


def description(args: argparse.Namespace) -> str:
    text = f"{args.version} sha={args.image_tag[:12]} aprobado por {args.approver}"
    if getattr(args, "build_url", None):
        text += f" build {args.build_url}"
    return text


def build_releases(args: argparse.Namespace) -> list[Release]:
    releases: list[Release] = []
    if not args.skip_frontend:
        releases.append(Release("frontend", "frontend", FRONTEND, (), "image.tag", smoke=False))
    for ns in parse_tenants(args.tenants):
        releases.append(Release(ns, ns, STACK, ("-f", PROFILE), "global.imageTag", smoke=True))
    return releases


# --------------------------------------------------------------------------- ejecución


class Runner:
    """Ejecuta comandos desde la raíz del repo; con dry_run solo los imprime."""

    def __init__(self, dry_run: bool = False):
        self.dry_run = dry_run

    def run(self, argv: list[str], env: dict[str, str] | None = None, show: bool = False) -> str:
        prefix = "".join(f"{k}={v} " for k, v in (env or {}).items())
        print(f"$ {prefix}{shlex.join(argv)}", flush=True)
        if self.dry_run:
            return ""
        code, out, err = self._execute(argv, env or {})
        if show and out.strip():
            print(out.rstrip(), flush=True)
        if code:
            raise CommandError(argv, code, err or out)
        return out

    def _execute(self, argv: list[str], env: dict[str, str]) -> tuple[int, str, str]:
        result = subprocess.run(
            argv,
            cwd=ROOT,
            env={**os.environ, **env},
            capture_output=True,
            text=True,
            timeout=3600,
            check=False,
        )
        return result.returncode, result.stdout, result.stderr


def check_url(url: str, attempts: int = 5, pause: float = 6.0) -> None:
    last = ""
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=15) as resp:  # noqa: S310 (URL de configuración)
                if resp.status < 400:
                    print(f"OK: {url} -> HTTP {resp.status}", flush=True)
                    return
                last = f"HTTP {resp.status}"
        except urllib.error.HTTPError as exc:
            last = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = str(getattr(exc, "reason", exc))
        if attempt + 1 < attempts:
            time.sleep(pause)
    raise CheckError(f"{url} no responde correctamente ({last})")


def helm_status(runner: Runner, release: Release) -> dict:
    out = runner.run(["helm", "status", release.name, "--namespace", release.namespace, "-o", "json"])
    return json.loads(out) if out else {}


def preflight(runner: Runner, releases: list[Release]) -> None:
    for r in releases:
        try:
            info = helm_status(runner, r)
        except CommandError as exc:
            raise ReleaseError(
                f"El release {r.namespace}/{r.name} no existe o no es accesible. "
                "Una empresa nueva se instala con make tenant-create; el frontend, con el procedimiento de Plataforma.\n"
                f"{exc}"
            ) from exc
        if runner.dry_run:
            continue
        status = info.get("info", {}).get("status")
        if status != "deployed":
            raise ReleaseError(
                f"El release {r.namespace}/{r.name} está en estado {status!r}: resolverlo antes "
                "(docs/runbooks/rollback.md). No se desplegó nada."
            )
        r.previous = int(info["version"])


def upgrade_command(r: Release, args: argparse.Namespace) -> list[str]:
    return [
        "helm", "upgrade", "--install", r.name, r.chart,
        "--namespace", r.namespace,
        "--reset-then-reuse-values",
        *r.values,
        "--set", f"{r.image_key}={args.image_tag}",
        "--description", description(args),
        "--wait", "--wait-for-jobs",
        "--timeout", args.timeout,
    ]  # fmt: skip


def smoke(runner: Runner, releases: list[Release]) -> None:
    for r in releases:
        if r.smoke:
            runner.run(["bash", SMOKE], env={"SMOKE_NAMESPACE": r.namespace}, show=True)


def rollback(runner: Runner, upgraded: list[Release], args: argparse.Namespace) -> bool:
    """Revierte en orden inverso. Devuelve False si algún rollback o su verificación falló."""
    ok = True
    for r in reversed(upgraded):
        if r.previous is None:
            continue
        try:
            runner.run(
                ["helm", "rollback", r.name, str(r.previous), "--namespace", r.namespace,
                 "--wait", "--timeout", args.timeout]
            )  # fmt: skip
            r.result = f"revertido a la revisión {r.previous}"
        except CommandError as exc:
            print(f"ERROR en el rollback de {r.namespace}/{r.name}: {exc}", file=sys.stderr, flush=True)
            r.result = "ROLLBACK FALLIDO"
            ok = False
            continue
        if r.smoke:
            try:
                smoke(runner, [r])
            except CommandError:
                r.result += " (smoke test fallido tras revertir)"
                ok = False
    return ok


def history(runner: Runner, releases: list[Release]) -> None:
    print("\n== Historial (versión, SHA y aprobador en DESCRIPTION)", flush=True)
    for r in releases:
        try:
            runner.run(["helm", "history", r.name, "--namespace", r.namespace, "--max", "3"], show=True)
        except CommandError as exc:
            print(f"(no se pudo leer el historial de {r.namespace}/{r.name}: {exc})", flush=True)


def write_report(args: argparse.Namespace, releases: list[Release], outcome: str, error: str | None) -> Path:
    path = Path(args.report) if args.report else ROOT / REPORTS / f"production-{args.version}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "version": args.version,
        "image_tag": args.image_tag,
        "approver": args.approver,
        "build_url": args.build_url,
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "outcome": outcome,
        "error": error,
        "releases": [
            {
                "release": r.name,
                "namespace": r.namespace,
                "from_revision": r.previous,
                "to_revision": r.current,
                "result": r.result,
            }
            for r in releases
        ],
    }
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def deploy(args: argparse.Namespace, runner: Runner, url_check=check_url) -> int:
    validate(args)
    releases = build_releases(args)
    print(f"== {description(args)}", flush=True)
    print("   Releases: " + ", ".join(f"{r.namespace}/{r.name}" for r in releases), flush=True)

    print("\n== Comprobación previa", flush=True)
    try:
        preflight(runner, releases)
    except ReleaseError as exc:
        if not runner.dry_run:
            write_report(args, releases, "rechazado", str(exc))
        raise

    upgraded: list[Release] = []
    failure: str | None = None
    try:
        print("\n== Actualización", flush=True)
        for r in releases:
            upgraded.append(r)  # si falla a la mitad, también se revierte
            runner.run(upgrade_command(r, args))
            r.result = "actualizado"
        print("\n== Smoke tests", flush=True)
        smoke(runner, releases)
        for url in args.check_url or []:
            if runner.dry_run:
                print(f"$ (comprobar {url})", flush=True)
            else:
                url_check(url)
        for r in releases:
            r.result = "desplegado y verificado"
    except (CommandError, CheckError) as exc:
        failure = str(exc)

    if failure is None:
        if not runner.dry_run:
            for r in releases:
                r.current = int(helm_status(runner, r)["version"])
        code, outcome = OK, "desplegado"
    else:
        print(f"\nERROR: {failure}\n== Rollback de lo actualizado", file=sys.stderr, flush=True)
        code, outcome = (ROLLED_BACK, "revertido") if rollback(runner, upgraded, args) else (
            ROLLBACK_FAILED, "rollback fallido"
        )
        if not runner.dry_run:
            for r in upgraded:
                try:
                    r.current = int(helm_status(runner, r)["version"])
                except (CommandError, KeyError, ValueError):
                    pass

    history(runner, releases)
    if runner.dry_run:
        print("\n(plan: no se ejecutó nada)")
        return OK
    path = write_report(args, releases, outcome, failure)
    print(f"\n== Resultado: {outcome}. Reporte: {path}", flush=True)
    if code == ROLLBACK_FAILED:
        print("ATENCIÓN: el rollback no terminó bien. Seguir docs/runbooks/rollback.md ahora.", file=sys.stderr)
    return code


# --------------------------------------------------------------------------- imágenes


class Registry:
    """Consulta GHCR con las credenciales GHCR_USER/GHCR_TOKEN (solo lectura)."""

    def __init__(self, user: str, token: str):
        self.basic = base64.b64encode(f"{user}:{token}".encode()).decode()
        self.tokens: dict[str, str] = {}

    def _bearer(self, repo: str) -> str:
        if repo not in self.tokens:
            req = urllib.request.Request(
                f"https://{REGISTRY}/token?service={REGISTRY}&scope=repository:{repo}:pull",
                headers={"Authorization": f"Basic {self.basic}"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                self.tokens[repo] = json.load(resp)["token"]
        return self.tokens[repo]

    def digest(self, image: str, tag: str) -> str | None:
        repo = f"{OWNER}/hc-{image}"
        req = urllib.request.Request(
            f"https://{REGISTRY}/v2/{repo}/manifests/{tag}",
            method="HEAD",
            headers={"Authorization": f"Bearer {self._bearer(repo)}", "Accept": MANIFEST_TYPES},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.headers.get("Docker-Content-Digest") or "sin-digest"
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise


def image_problems(registry, version: str, sha: str) -> list[str]:
    problems = []
    for image in IMAGES:
        by_sha, by_version = registry.digest(image, sha), registry.digest(image, version)
        if by_sha is None:
            problems.append(f"hc-{image}: falta la etiqueta {sha}")
        if by_version is None:
            problems.append(f"hc-{image}: falta la etiqueta {version}")
        if by_sha and by_version and by_sha != by_version:
            problems.append(f"hc-{image}: {version} y {sha[:12]} apuntan a digests distintos")
    return problems


def images(args: argparse.Namespace, registry=None, sleep=time.sleep, clock=time.monotonic) -> int:
    validate(args, approver=False)
    if registry is None:
        user, token = os.environ.get("GHCR_USER", ""), os.environ.get("GHCR_TOKEN", "")
        if not user or not token:
            raise ReleaseError("Define GHCR_USER y GHCR_TOKEN (read:packages) para consultar GHCR.")
        registry = Registry(user, token)
    deadline = clock() + max(args.wait, 0)
    while True:
        problems = image_problems(registry, args.version, args.image_tag)
        if not problems:
            print(f"OK: las {len(IMAGES)} imágenes tienen {args.version} = {args.image_tag[:12]} en GHCR.")
            return OK
        if clock() >= deadline:
            print("Imágenes incompletas en GHCR (¿terminó el workflow 'Publicar imágenes' de la etiqueta?):")
            for p in problems:
                print(f"  - {p}")
            return INVALID
        print(f"Esperando imágenes ({len(problems)} pendientes)…", flush=True)
        sleep(args.interval)


# --------------------------------------------------------------------------- CLI


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    img = sub.add_parser("images", help="comprueba las imágenes en GHCR")
    img.add_argument("--version", required=True)
    img.add_argument("--image-tag", required=True)
    img.add_argument("--wait", type=int, default=0, help="segundos máximos de espera (0 = una sola consulta)")
    img.add_argument("--interval", type=int, default=30)

    for name in ("plan", "deploy"):
        d = sub.add_parser(name, help="imprime el plan" if name == "plan" else "despliega, verifica y revierte")
        d.add_argument("--version", required=True)
        d.add_argument("--image-tag", required=True)
        d.add_argument("--approver", required=name == "deploy", default="plan")
        d.add_argument("--tenants", required=True, help="namespaces <empresa>-production, separados por comas")
        d.add_argument("--build-url", default="")
        d.add_argument("--check-url", action="append", default=[], help="URL pública a comprobar (repetible)")
        d.add_argument("--skip-frontend", action="store_true", help="no actualiza el frontend global")
        d.add_argument("--timeout", default="15m")
        d.add_argument("--report", default="")
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # consola de Windows: tildes legibles
    args = parser().parse_args(argv)
    try:
        if args.command == "images":
            return images(args)
        return deploy(args, Runner(dry_run=args.command == "plan"))
    except ReleaseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
