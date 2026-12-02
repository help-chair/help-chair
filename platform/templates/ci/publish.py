"""Construcción/publicación #88: revisión validada y credenciales solo durante push."""

import argparse
import os
import signal
import subprocess
import tempfile
from pathlib import Path

from checks import PROFILES, ROOT, engine, safe_env
from revisions import identity


def execute(args, *, env, cwd=ROOT, data=None):
    # No registrar salida del motor: puede incluir información privada del registro.
    subprocess.run(args, cwd=cwd, env=env, input=data, capture_output=True, check=True)


def publish(component, phase):
    if component not in PROFILES or phase not in {"build", "push"}:
        raise ValueError("Componente/fase inválidos")
    sha, versions = identity(component)
    if not versions:
        raise ValueError("Revisión no autorizada para imágenes")
    directory = ROOT / PROFILES[component]
    if (directory / ".env").exists():
        raise ValueError("Retirar .env del workspace de CI")
    image = f"ghcr.io/help-chair/hc-{component}"
    selected = engine()
    env = safe_env()
    if phase == "build":
        target = "image" if component == "frontend" else "build"
        execute(
            ["make", target, f"CONTAINER={selected}", f"IMAGE={image}", f"TAG={sha}"],
            cwd=directory,
            env=env,
        )
        return
    user, token = os.environ.get("GHCR_USER"), os.environ.get("GHCR_TOKEN")
    if not user or not token:
        raise ValueError("Credencial GHCR incompleta")
    with tempfile.TemporaryDirectory(prefix="hc-registry-") as private:
        # Auth nunca comparte el HOME persistente del agente ni el workspace.
        auth = Path(private) / "auth.json"
        if selected == "podman":
            prefix = [selected]
            login = ["login", "--authfile", str(auth)]
            push = ["push", "--authfile", str(auth)]
        else:
            prefix = [selected, "--config", private]
            login = ["login"]
            push = ["push"]
        execute(
            prefix + login + ["ghcr.io", "--username", user, "--password-stdin"],
            env=env,
            data=(token + "\n").encode(),
        )
        execute(prefix + push + [f"{image}:{sha}"], env=env)
        for version in versions:
            if version is not None:
                execute(
                    [selected, "tag", f"{image}:{sha}", f"{image}:{version}"], env=env
                )
                execute(prefix + push + [f"{image}:{version}"], env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("component", choices=PROFILES)
    parser.add_argument("phase", choices=("build", "push"))
    args = parser.parse_args()
    try:
        publish(args.component, args.phase)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError):
        raise SystemExit(
            "No se pudo completar la fase de imagen; detalles suprimidos"
        ) from None
    print("Fase de imagen completada")


if __name__ == "__main__":

    def interrupted(signum, frame):
        raise RuntimeError("Fase de imagen interrumpida")

    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    main()
