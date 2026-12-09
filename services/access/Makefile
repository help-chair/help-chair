# Servicio: access
# Funciona con uv (recomendado) o, si no está instalado, con venv + pip automáticamente.
SERVICE   := access
PORT      ?= 8002
IMAGE     ?= ghcr.io/help-chair/hc-$(SERVICE)
TAG       ?= dev
CONTAINER ?= $(shell command -v podman >/dev/null 2>&1 && echo podman || echo docker)

ifneq ($(shell command -v uv 2>/dev/null),)
  MODE  := uv
  RUN   := uv run
  SETUP := uv sync
else
  MODE  := venv+pip
  RUN   :=
  SETUP := python3 -m venv .venv && .venv/bin/pip install -q -r requirements-dev.txt
  export PATH := $(CURDIR)/.venv/bin:$(PATH)
endif

.DEFAULT_GOAL := help
.PHONY: help setup run migrate makemigrations test lint format build seed openapi contrato llaves lock clean

help: ## Muestra esta ayuda
	@echo "Servicio $(SERVICE) · modo: $(MODE)"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

setup: ## Instala dependencias y crea .env si no existe
	@test -f .env || cp .env.example .env
	$(SETUP)

run: ## Arranca el servidor de desarrollo
	$(RUN) python manage.py migrate --noinput
	$(RUN) python manage.py runserver 0.0.0.0:$(PORT)

migrate: ## Aplica migraciones
	$(RUN) python manage.py migrate --noinput

makemigrations: ## Genera migraciones
	$(RUN) python manage.py makemigrations

test: ## Ejecuta pruebas con cobertura
	$(RUN) pytest

lint: ## ruff: estilo y formato (sin modificar)
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format: ## ruff: corrige estilo y formatea
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

build: ## Construye la imagen OCI (Podman o Docker)
	$(CONTAINER) build -t $(IMAGE):$(TAG) .

seed: ## Carga el catálogo de roles (idempotente)
	$(RUN) python manage.py seed

# --- Integración y smoke (#192) ---------------------------------------------
# `integracion` levanta el servicio de verdad con su PostgreSQL y le corre el
# smoke encima. Es lo que distingue estas pruebas de `make test`, que usa SQLite
# y el cliente de Django sin pasar por HTTP ni por gunicorn.

integracion: ## Levanta el compose, corre el smoke contra el servicio real y lo baja
	@test -f .env || { echo "Falta .env: cp .env.example .env"; exit 1; }
	$(CONTAINER)-compose --env-file .env up -d --build access
	@trap '$(CONTAINER)-compose --env-file .env down -v' EXIT; \
	 ACCESS_URL=http://127.0.0.1:$${ACCESS_API_PORT:-8012} SMOKE_TIMEOUT=90 \
	   python3 scripts/smoke.py

smoke: ## Corre el smoke contra una URL ya levantada (ACCESS_URL=...)
	ACCESS_URL=$${ACCESS_URL:-http://127.0.0.1:8002} python3 scripts/smoke.py

llaves: ## Genera una llave RSA para JWT_PRIVATE_KEY y la imprime en una linea
	@$(RUN) python -c "from config.llaves import generar_llave_privada as g; print(g().replace(chr(10), chr(92)+'n'))"

contrato: ## Arma la pagina navegable del contrato en build/contrato.html
	$(RUN) python tools/publica_contrato.py

openapi: ## Genera el esquema a build/ y lo compara con el contrato (nunca lo sobreescribe)
	@mkdir -p build
	$(RUN) python manage.py spectacular --file build/openapi.generado.yaml --validate
	@echo
	$(RUN) python tools/reconcilia_contrato.py \
		build/openapi.generado.yaml ../../contracts/$(SERVICE)/openapi.yaml

lock: ## (requiere uv) Actualiza uv.lock y regenera requirements*.txt
	uv lock -q
	uv export -q --no-dev --no-hashes --no-emit-project -o requirements.txt
	uv export -q --no-hashes --no-emit-project -o requirements-dev.txt

clean: ## Borra entorno virtual y cachés
	rm -rf .venv .pytest_cache .ruff_cache .coverage staticfiles
