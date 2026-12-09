"""Decisión de publicación de #88; solo lecturas Git, sin construir ni publicar."""

import argparse
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BACKENDS = ("events", "access", "requests", "incidents", "problems", "knowledge")
PROFILES = {name: f"services/{name}" for name in BACKENDS} | {"frontend": "frontend"}


def release(component, branch, tag, change):
    """PR siempre prevalece. Un tag ajeno/incorrecto nunca habilita publicación."""
    if component not in PROFILES:
        raise ValueError("Componente no soportado")
    if change:
        return []
    if tag:
        match = re.fullmatch(
            rf"{component}/v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", tag
        )
        return [tag.split("/v")[1]] if match else []
    return [None] if branch == "develop" else []


def git(*args):
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True, stderr=subprocess.PIPE
    ).strip()


def identity(component):
    if component not in PROFILES:
        raise ValueError("Componente no soportado")
    sha = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise RuntimeError("SHA de checkout inválido")
    expected = os.environ.get("GIT_COMMIT")
    if expected and expected != sha:
        raise RuntimeError("Checkout distinto de la revisión de Jenkins")
    tag = os.environ.get("TAG_NAME", "")
    versions = release(
        component,
        os.environ.get("BRANCH_NAME", ""),
        tag,
        os.environ.get("CHANGE_ID", ""),
    )
    if versions and tag:
        # release ya restringió el tag al componente y SemVer admitidos.
        if git("rev-parse", f"refs/tags/{tag}^{{commit}}") != sha:
            raise RuntimeError("La etiqueta no apunta al checkout")
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", sha, "refs/remotes/origin/main"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    return sha, versions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=PROFILES)
    args = parser.parse_args()
    try:
        _, versions = identity(args.component)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError):
        raise SystemExit("No se pudo validar la revisión de publicación") from None
    print("true" if versions else "false")


if __name__ == "__main__":
    main()
