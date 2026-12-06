# syntax=docker/dockerfile:1
# Servicio: access  ·  imagen: ghcr.io/help-chair/hc-access
# Usa requirements.txt (generado con `make lock`) para no depender de uv al construir.

FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /build
COPY requirements.txt .
RUN pip install -r requirements.txt

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PORT=8002 \
    WEB_CONCURRENCY=2
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY . .
# collectstatic no firma nada, pero importa los settings y estos exigen una
# llave. Se genera una aqui y se tira con la capa: no queda en la imagen, y la
# regla de que el servicio no arranca sin JWT_PRIVATE_KEY se mantiene intacta.
RUN SECRET_KEY=build-only \
    JWT_PRIVATE_KEY="$(python -c 'from config.llaves import generar_llave_privada; print(generar_llave_privada())')" \
    python manage.py collectstatic --noinput \
 && chown -R app:app /app
USER app
EXPOSE 8002
# exec => gunicorn es PID 1 y recibe SIGTERM (cierre con gracia)
CMD ["sh", "-c", "exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT} --workers ${WEB_CONCURRENCY} --graceful-timeout 30 --no-control-socket"]
