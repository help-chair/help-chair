"""Lint y pruebas por componente; Linux, sin construir ni publicar imágenes."""

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BACKENDS = ("events", "access", "requests", "incidents", "problems", "knowledge")
PROFILES = {name: f"services/{name}" for name in BACKENDS} | {"frontend": "frontend"}
EVENTS_DATABASE_IMAGE = (
    "docker.io/timescale/timescaledb@sha256:"
    "177aa65c01ff0ce2c4c5aacae7708f26112f69c40da646c5b34e0a0f214609af"
)


def safe_env():
    # No heredar credenciales Jenkins ni configuración runtime a los ensayos.
    allowed = (
        "PATH",
        "HOME",
        "USER",
        "LANG",
        "LC_ALL",
        "TMPDIR",
        "XDG_RUNTIME_DIR",
        "XDG_CONFIG_HOME",
        "UV_CACHE_DIR",
        "UV_PYTHON_DOWNLOADS",
        "SSL_CERT_FILE",
    )
    return {key: os.environ[key] for key in allowed if key in os.environ}


def run(args, cwd, env, private=(), quiet=False):
    with subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=1200)
        except BaseException:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise
    if not quiet:
        output = stdout + stderr
        for value in private:
            if value:
                output = output.replace(value, "[REDACTED]")
        print(output, end="", flush=True)
    if process.returncode:
        raise RuntimeError(f"Falló {args[0]} (código {process.returncode})")
    return stdout.strip()


def engine():
    selected = os.environ.get("CI_CONTAINER")
    if selected and selected not in ("podman", "docker"):
        raise RuntimeError("CI_CONTAINER debe ser podman o docker")
    return selected or ("podman" if shutil.which("podman") else "docker")


def checks(component, phase):
    if component not in PROFILES or phase not in ("lint", "test"):
        raise RuntimeError("Componente/fase de checks inválidos")
    directory = ROOT / PROFILES[component]
    if (directory / ".env").exists():
        raise RuntimeError("Retirar .env del workspace de CI antes de ejecutar")
    env = safe_env() | {"CI": "true", "UV_FROZEN": "true", "UV_NO_ENV_FILE": "true"}
    if phase == "test":
        (ROOT / ".ci-reports" / component / "coverage.txt").unlink(missing_ok=True)
    if component == "frontend":
        run(["npm", "ci", "--no-audit", "--no-fund"], directory, env)
        if phase == "lint":
            run(["make", "lint"], directory, env)
        else:
            report = directory / "coverage" / "coverage-summary.json"
            report.unlink(missing_ok=True)
            try:
                run(
                    [
                        "npm",
                        "run",
                        "test:coverage",
                        "--",
                        "--coverage.reporter=json-summary",
                    ],
                    directory,
                    env,
                )
            finally:
                if not report.exists():
                    raise RuntimeError("Suite sin reporte de cobertura")
                total = json.loads(report.read_text())["total"]["lines"]
                summary(component, total["covered"], total["total"])
                report.unlink()
        return
    if not shutil.which("uv"):
        raise RuntimeError("uv es obligatorio: no usar fallback ni regenerar locks")
    if phase == "lint":
        run(["make", "lint"], directory, env)
        return
    # Credenciales efímeras creadas en memoria; no argumentos, archivos ni logs.
    password, key = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    identity = secrets.token_hex(16)
    container = f"hc-ci-{component}-{secrets.token_hex(8)}"
    tool = engine()
    report = directory / "coverage-ci.json"
    report.unlink(missing_ok=True)
    db_env = env | {"POSTGRES_PASSWORD": password}
    try:
        run(
            [
                tool,
                "run",
                "-d",
                "--name",
                container,
                "--label",
                "hc.ci=true",
                "-e",
                "POSTGRES_PASSWORD",
                "-p",
                "127.0.0.1::5432",
                EVENTS_DATABASE_IMAGE
                if component == "events"
                else "docker.io/library/postgres:16",
            ],
            ROOT,
            db_env,
            quiet=True,
        )
        port = run([tool, "port", container, "5432/tcp"], ROOT, env, quiet=True)
        if not re.fullmatch(r"127\.0\.0\.1:\d+", port):
            raise RuntimeError("Puerto PostgreSQL de ensayo inválido")
        for _ in range(60):
            ready = subprocess.run(
                [
                    tool,
                    "exec",
                    container,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                ],
                env=env,
                capture_output=True,
                check=False,
            )
            if ready.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("PostgreSQL de ensayo no está listo")
        url = f"postgresql://postgres:{password}@{port}/postgres"
        test_env = env | {
            "SECRET_KEY": key,
            "DATABASE_URL": url,
            "DEBUG": "false",
            "ALLOWED_HOSTS": "localhost,127.0.0.1,testserver",
            "JWKS_URL": f"http://{identity}.invalid/.well-known/jwks.json",
            "JWT_ISSUER": identity,
            "EMPRESA_ID": identity,
            "PYTEST_ADDOPTS": "--cov-report=json:coverage-ci.json",
        }
        try:
            private = (
                password,
                *(
                    test_env[name]
                    for name in (
                        "SECRET_KEY",
                        "DATABASE_URL",
                        "ALLOWED_HOSTS",
                        "JWKS_URL",
                        "JWT_ISSUER",
                        "EMPRESA_ID",
                    )
                ),
            )
            run(["make", "test"], directory, test_env, private)
        finally:
            if not report.exists():
                raise RuntimeError("Suite sin reporte de cobertura")
            total = json.loads(report.read_text())["totals"]
            summary(component, total["covered_lines"], total["num_statements"])
    finally:
        report.unlink(missing_ok=True)
        # Solo el recurso generado por esta invocación; no borrar recursos ajenos.
        run([tool, "rm", "-f", "-v", container], ROOT, env, quiet=True)


def summary(component, covered, total):
    if total <= 0:
        raise RuntimeError("No hay líneas medidas: cobertura no acreditada")
    target = ROOT / ".ci-reports" / component
    target.mkdir(parents=True, exist_ok=True)
    # Artefacto reducido: sin rutas, código, entorno ni salida de procesos.
    value = f"Líneas cubiertas: {covered}/{total} ({100 * covered / total:.2f}%)\n"
    (target / "coverage.txt").write_text(value, encoding="utf-8")
    print(value, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=PROFILES)
    parser.add_argument("phase", choices=("lint", "test"))
    args = parser.parse_args()
    checks(args.component, args.phase)


if __name__ == "__main__":

    def interrupted(signum, frame):
        raise RuntimeError("Ejecución interrumpida")

    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.CalledProcessError):
        raise SystemExit(
            "CI falló; revisar mensajes sanitizados de la etapa."
        ) from None
