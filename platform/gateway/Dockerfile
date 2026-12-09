# syntax=docker/dockerfile:1
# Servicio: platform-gateway  ·  imagen: ghcr.io/help-chair/hc-platform-gateway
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
    PORT=8080 \
    WEB_CONCURRENCY=2
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY . .
RUN SECRET_KEY=build-only python manage.py collectstatic --noinput \
 && chown -R app:app /app
USER app
EXPOSE 8080
# Ejecuta migraciones antes de arrancar gunicorn (evita HTTP 500 tras reinicios con SQLite o nueva revisión)
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT} --workers ${WEB_CONCURRENCY} --graceful-timeout 30"]
