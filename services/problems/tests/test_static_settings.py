"""``config/static_settings.py``: la configuración con la que el Dockerfile corre ``collectstatic``.

Se usa al construir la imagen, sin el entorno de ejecución (sin ``SECRET_KEY`` ni BD), así que
tiene que poder cargarse sola y reunir los mismos archivos estáticos que sirve el runtime.
"""

import os
import subprocess
import sys
from pathlib import Path

from django.apps import apps

from config import settings as runtime
from config import static_settings

SERVICIO = Path(__file__).resolve().parents[1]
VARIABLES_DEL_RUNTIME = {
    "SECRET_KEY",
    "DATABASE_URL",
    "ALLOWED_HOSTS",
    "DEBUG",
    "JWKS_URL",
    "JWT_ISSUER",
    "EMPRESA_ID",
    "DJANGO_SETTINGS_MODULE",
}


def test_incluye_todas_las_apps_con_archivos_estaticos():
    con_estaticos = {
        app.name for app in apps.get_app_configs() if (Path(app.path) / "static").is_dir()
    }
    assert con_estaticos, "El admin y DRF traen estáticos: la búsqueda no encontró ninguno."
    assert con_estaticos <= set(static_settings.INSTALLED_APPS)


def test_estaticos_en_el_mismo_lugar_y_con_el_mismo_almacenamiento_que_el_runtime():
    # Se compara con config/settings.py tal como está escrito: django.conf.settings antepone "/".
    assert static_settings.STATIC_URL == runtime.STATIC_URL
    assert Path(static_settings.STATIC_ROOT) == Path(runtime.STATIC_ROOT)
    assert static_settings.STORAGES == runtime.STORAGES


def test_collectstatic_del_dockerfile_funciona_sin_el_entorno_de_ejecucion():
    entorno = {k: v for k, v in os.environ.items() if k not in VARIABLES_DEL_RUNTIME}
    resultado = subprocess.run(
        [
            sys.executable,
            "-m",
            "django",
            "collectstatic",
            "--settings=config.static_settings",
            "--noinput",
            "--dry-run",
        ],
        cwd=SERVICIO,
        env=entorno,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert resultado.returncode == 0, resultado.stderr
    assert "static file" in resultado.stdout
