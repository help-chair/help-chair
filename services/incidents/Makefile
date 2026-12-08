# Servicio: incidents
SERVICE := incidents
PORT ?= 8004
IMAGE ?= ghcr.io/help-chair/hc-$(SERVICE)
TAG ?= dev
CONTAINER ?= podman
PODMAN ?= podman

# Cargar configuración local
-include .env

# Valores por defecto
DB_CONTAINER ?= incidents-db
DB_VOLUME ?= incidents_postgres_data
DB_NETWORK ?= incidents-net
DB_PORT ?= 5444

POSTGRES_DB ?= incidents_db
POSTGRES_USER ?= incidents_user
POSTGRES_PASSWORD ?= incidents_dev_2026

export DATABASE_URL
export POSTGRES_DB
export POSTGRES_USER
export POSTGRES_PASSWORD

ifneq ($(shell command -v uv 2>/dev/null),)
  MODE := uv
  RUN := uv run
  SETUP := uv sync
else
  MODE := venv+pip
  RUN :=
  SETUP := python3 -m venv .venv && .venv/bin/pip install -q -r requirements-dev.txt
  export PATH := $(CURDIR)/.venv/bin:$(PATH)
endif

.DEFAULT_GOAL := help

.PHONY: help setup run migrate makemigrations test lint format build seed openapi schemas sla consume relay smoke lock publish clean db-up db-down db-status db-logs

help: ## Muestra esta ayuda
	@echo "Servicio $(SERVICE) - modo: $(MODE)"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

setup: ## Instala dependencias y crea .env si no existe
	@test -f .env || cp .env.example .env
	$(SETUP)

# PostgreSQL mediante Podman

db-up: ## Crea o inicia PostgreSQL
	@$(PODMAN) volume exists $(DB_VOLUME) || $(PODMAN) volume create $(DB_VOLUME)
	@$(PODMAN) network exists $(DB_NETWORK) || $(PODMAN) network create $(DB_NETWORK)
	@if $(PODMAN) container exists $(DB_CONTAINER); then \
		if [ "$$($(PODMAN) inspect -f '{{.State.Running}}' $(DB_CONTAINER))" != "true" ]; then \
			$(PODMAN) start $(DB_CONTAINER); \
		else \
			echo "PostgreSQL ya está funcionando."; \
		fi; \
	else \
		$(PODMAN) run -d \
			--name $(DB_CONTAINER) \
			--network $(DB_NETWORK) \
			--network-alias $(DB_CONTAINER) \
			-e POSTGRES_DB="$(POSTGRES_DB)" \
			-e POSTGRES_USER="$(POSTGRES_USER)" \
			-e POSTGRES_PASSWORD="$(POSTGRES_PASSWORD)" \
			-p $(DB_PORT):5432 \
			-v $(DB_VOLUME):/var/lib/postgresql/data \
			docker.io/library/postgres:16-alpine; \
	fi

db-down: ## Detiene PostgreSQL sin borrar los datos
	@$(PODMAN) stop $(DB_CONTAINER) || true

db-status: ## Muestra el estado de PostgreSQL
	@$(PODMAN) ps -a --filter name=$(DB_CONTAINER)

db-logs: ## Muestra los registros de PostgreSQL
	@$(PODMAN) logs $(DB_CONTAINER)

# Django

run: ## Arranca el servidor de desarrollo
	$(RUN) python manage.py migrate --noinput
	$(RUN) python manage.py runserver 0.0.0.0:$(PORT)

migrate: ## Aplica migraciones
	$(RUN) python manage.py migrate --noinput

makemigrations: ## Genera migraciones
	$(RUN) python manage.py makemigrations

test: ## Ejecuta pruebas con cobertura
	$(RUN) pytest

lint: ## Comprueba estilo y formato
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format: ## Corrige estilo y formato
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

build: ## Construye la imagen OCI
	$(CONTAINER) build -t $(IMAGE):$(TAG) .

publish: ## Publica la imagen en GHCR (requiere GHCR_USERNAME y GHCR_TOKEN configurados)
	$(CONTAINER) login ghcr.io -u $(GHCR_USERNAME) -p $(GHCR_TOKEN)
	$(CONTAINER) push $(IMAGE):$(TAG)
	$(CONTAINER) push $(IMAGE):latest

seed: ## Carga 4 incidencias de ejemplo
	$(RUN) python manage.py loaddata incidentes_ejemplo

openapi: ## Exporta el contrato OpenAPI
	@mkdir -p ../../contracts/$(SERVICE)
	$(RUN) python manage.py spectacular --file ../../contracts/$(SERVICE)/openapi.yaml --validate

schemas: ## Copia los esquemas de contracts/messages que viajan dentro de la imagen
	cp ../../contracts/messages/event-envelope.json incidents/messaging/schemas/
	cp ../../contracts/messages/incidents-problems/incident-observed.v1.schema.json incidents/messaging/schemas/

sla: ## Una pasada del monitor de SLA (alertas y escalamiento automático)
	$(RUN) python manage.py check_sla

consume: ## Consume event.routed de Eventos (requiere BROKER_URL)
	$(RUN) python manage.py consume_events

relay: ## Publica incident.observed pendientes hacia Problemas (requiere BROKER_URL)
	$(RUN) python manage.py publish_incident_observed

smoke: ## Smoke del servicio levantado (INCIDENTS_URL y SMOKE_TOKEN opcionales)
	$(RUN) python scripts/smoke.py

lock: ## Actualiza dependencias con uv
	uv lock -q
	uv export -q --no-dev --no-hashes --no-emit-project -o requirements.txt
	uv export -q --no-hashes --no-emit-project -o requirements-dev.txt

clean: ## Borra entorno virtual y cachés
	rm -rf .venv .pytest_cache .ruff_cache .coverage staticfiles