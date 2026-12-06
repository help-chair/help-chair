"""Carga privada de configuración, aislada de cualquier .env del operador."""

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SERVICE = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mode", ["file", "injected", "example", "invalid", "gunicorn"])
def test_private_dotenv_configuration(tmp_path, mode):
    shutil.copytree(SERVICE / "config", tmp_path / "config")
    shutil.copyfile(SERVICE / "gunicorn.conf.py", tmp_path / "gunicorn.conf.py")
    secret = secrets.token_urlsafe(40)
    other = secrets.token_urlsafe(40)
    content = f"# Privado\nSECRET_KEY='{secret}'\nWEB_CONCURRENCY=3\n"
    if mode == "invalid":
        content += f"invalid {other}\n"
    path = tmp_path / (".env.example" if mode == "example" else ".env")
    path.write_text(content, encoding="utf-8")
    path.chmod(0o600)
    environment = os.environ.copy()
    environment.pop("SECRET_KEY", None)
    environment.pop("WEB_CONCURRENCY", None)
    environment.pop("PYTHONPATH", None)
    if mode == "injected":
        environment["SECRET_KEY"] = other
    script = (
        "import os; from config.environment import load_dotenv; load_dotenv(); "
        "print('loaded' if 'SECRET_KEY' in os.environ else 'absent')"
    )
    if mode in {"file", "injected"}:
        expected = other if mode == "injected" else secret
        environment["EXPECTED_PRIVATE_TEST_VALUE"] = expected
        script += "; assert os.environ['SECRET_KEY'] == os.environ['EXPECTED_PRIVATE_TEST_VALUE']"
    elif mode == "gunicorn":
        script = "import runpy; assert runpy.run_path('gunicorn.conf.py')['workers'] == 3"
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
    )
    output = result.stdout + result.stderr
    safe = secret not in output and other not in output
    assert safe, "La carga de .env no debe revelar contenido privado"
    if mode == "invalid":
        assert result.returncode != 0
        assert result.stderr.rstrip().endswith("ImproperlyConfigured: .env")
    else:
        assert result.returncode == 0, "La configuración privada debe cargarse sin errores"
        if mode == "example":
            assert result.stdout.strip() == "absent"
