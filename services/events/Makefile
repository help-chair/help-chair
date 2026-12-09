# Servicio: events
# Funciona con uv (recomendado) o, si no está instalado, con venv + pip automáticamente.
SERVICE   	:= events
PORT      	?= 8001
IMAGE     	?= ghcr.io/help-chair/hc-$(SERVICE)
TAG       	?= dev
CONTAINER 	?= podman
EVENTS_URL 	?= http://127.0.0.1:8001

ifeq ($(OS),Windows_NT)
  MODE      := venv+pip
  PYTHON    := .venv/Scripts/python.exe
  PIP_AUDIT := .venv/Scripts/pip-audit.exe
  SETUP     := py -3.12 -m venv .venv && .venv/Scripts/python.exe -m pip install -q -r requirements-dev.txt
else
  ifneq ($(shell command -v uv 2>/dev/null),)
    MODE      := uv
		RUN				:= uv run
    PYTHON    := uv run python
    PIP_AUDIT := uv run pip-audit
    SETUP     := uv sync
  else
    MODE      := venv+pip
    PYTHON    := .venv/bin/python
    PIP_AUDIT := .venv/bin/pip-audit
    SETUP     := python3 -m venv .venv && .venv/bin/python -m pip install -q -r requirements-dev.txt
  endif
endif

.DEFAULT_GOAL := help
.PHONY: help setup run migrate makemigrations test audit lint format build seed openapi contracts-check \
				lock clean worker test-integration smoke test-e2e smoke-k8s

help: ## Muestra esta ayuda
	@echo "Servicio $(SERVICE) · modo: $(MODE)"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

setup: ## Instala dependencias y crea .env si no existe
ifeq ($(OS),Windows_NT)
	@if not exist .env copy .env.example .env
else
	@test -f .env || cp .env.example .env
endif
	$(SETUP)

run: ## Arranca el servidor de desarrollo
	$(PYTHON) manage.py migrate --noinput
	$(PYTHON) manage.py runserver 0.0.0.0:$(PORT)

migrate: ## Aplica migraciones
	$(PYTHON) manage.py migrate --noinput

makemigrations: ## Genera migraciones
	$(PYTHON) manage.py makemigrations

test: ## Ejecuta pruebas con cobertura
	$(PYTHON) -m pytest

audit: ## Audita dependencias fijadas con pip-audit
	$(PIP_AUDIT) --strict -r requirements-dev.txt

lint: ## ruff: estilo y formato (sin modificar)
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

format: ## ruff: corrige estilo y formatea
	$(PYTHON) -m ruff check --fix .
	$(PYTHON) -m ruff format .

build: ## Construye con Podman (usa CONTAINER=docker para Docker)
	$(CONTAINER) build -t $(IMAGE):$(TAG) .

seed: ## Siembra los valores por defecto de la empresa (matriz, modificadores, SLA y umbral)
	$(PYTHON) manage.py migrate --noinput
	$(PYTHON) manage.py seed_defaults

openapi: ## Exporta el contrato a contracts/$(SERVICE)/openapi.yaml
	@mkdir -p ../../contracts/$(SERVICE)
	$(PYTHON) manage.py spectacular --file ../../contracts/$(SERVICE)/openapi.yaml --validate

worker: ## Entrega las salidas pendientes (modo deferred) en bucle
	$(PYTHON) manage.py retry_routing --loop

smoke: ## Verifica /health/ready y registra un evento de ejemplo (EVENTS_URL=...)
	EVENTS_URL=${EVENTS_URL} python3 scripts/smoke.py

test-e2e: ## Una prueba por regla contra el compose (make up antes)
	INTEGRATION=1 EVENTS_URL=$(EVENTS_URL) $(PYTHON) -m pytest tests/test_rules_e2e.py -m integration --no-cov

contracts-check:
	$(RUN) openapi-spec-validator ../../contracts/events/openapi.yaml

smoke-k8s: ## Smoke contra un namespace (SMOKE_NAMESPACE=empresa-demo)
	./scripts/smoke-k8s.sh

test-integration: ## Pruebas contra los servicios de podman compose (make up antes)
	INTEGRATION=1 $(PYTHON) -m pytest -m integration --no-cov

lock: ## (requiere uv) Actualiza uv.lock y regenera requirements*.txt
	uv lock -q
	uv export -q --no-dev --no-hashes --no-emit-project -o requirements.txt
	uv export -q --no-hashes --no-emit-project -o requirements-dev.txt

clean: ## Borra entorno virtual y cachés
	rm -rf .venv .pytest_cache .ruff_cache .coverage staticfiles
