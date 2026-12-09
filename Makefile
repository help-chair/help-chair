# Atajos del monorepo. Cada servicio tiene su propio Makefile (cd services/<x> && make help).
PROJECT      := help-chair
COMPOSE_FILE := platform/deploy/local/compose.yaml
COMPOSE      ?= $(shell command -v podman >/dev/null 2>&1 && echo "podman compose" || echo "docker compose")
DC           = $(COMPOSE) -p $(PROJECT) -f $(COMPOSE_FILE)
SERVICES     := events access requests incidents problems knowledge
KUBE_DIR     := platform/deploy/local/kube
CLUSTER_DIR  := platform/deploy/cluster/scripts

# Oculta el aviso "Executing external compose provider" de podman compose
export PODMAN_COMPOSE_WARNING_LOGS ?= false

.PHONY: help up down start logs ps build reset health setup-all test-all lint-all hooks test-isolation \
        kube-build kube-up kube-down kube-reset helm-check compose-check deploy-check \
				testing-up testing-down testing-deploy testing-images testing-reset testing-tls testing-dns testing-verify \
				tenant-provision tenant-provision-check tenant-admin-initialize tenant-admin-check tenant-create \
				tenant-create-check tenant-suspend tenant-resume tenant-status tenant-suspend-check resource-check security-deps \
				security-images security-zap testing-schedule demo-seed production-check production-plan \
				migrations-check

help: ## Muestra esta ayuda
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

##@ Entorno local (platform/deploy/local/README.md)
up: ## Levanta todo el entorno local (construye las imágenes)
	$(DC) up --build -d

down: ## Detiene el entorno local (conserva los datos de las BD)
	$(DC) down

start: ## Inicia los contenedores detenidos del entorno local (sin reconstruir)
	$(DC) start

logs: ## Sigue los logs (make logs S=events)
	$(DC) logs -f $(S)

ps: ## Estado de los contenedores
	$(DC) ps

build: ## Reconstruye las imágenes sin levantar nada
	$(DC) build

reset: ## BORRA contenedores y datos de las BD y levanta de nuevo (pide confirmación; YES=1 la omite)
	@if [ "$(YES)" != "1" ]; then \
	  printf 'Esto borra TODOS los datos locales (volúmenes de las BD). Escribe "si" para continuar: '; \
	  read ans; [ "$$ans" = "si" ] || { echo "Cancelado."; exit 1; }; \
	fi
	$(DC) down -v --remove-orphans
	$(DC) up --build -d

demo-seed: ## Datos de ejemplo de la demo en el stack local y administrador de demo (DEMO_ADMIN_PASSWORD obligatorio)
	@test -n "$(DEMO_ADMIN_PASSWORD)" || { echo "Define DEMO_ADMIN_PASSWORD (no la guardes en el repo)."; exit 2; }
	$(DC) exec -T access python manage.py seed
	@$(DC) exec -T -e DEMO_ADMIN_EMAIL="$(or $(DEMO_ADMIN_EMAIL),admin@demo.help-chair.test)" -e DEMO_ADMIN_PASSWORD="$(DEMO_ADMIN_PASSWORD)" access \r
	  python manage.py shell -c "import os; from core.models import Rol, Usuario; c=os.environ['DEMO_ADMIN_EMAIL']; u=Usuario.objects.filter(correo=c).first() or Usuario.objects.create_user(c, os.environ['DEMO_ADMIN_PASSWORD'], nombre='Administrador demo', rol_id=Rol.ADMINISTRADOR); u.set_password(os.environ['DEMO_ADMIN_PASSWORD']); u.rol_id=Rol.ADMINISTRADOR; u.save(); print('administrador de demo:', c)"
	$(DC) exec -T events python manage.py seed_defaults
	$(DC) exec -T events python manage.py seed_demo
	$(DC) exec -T incidents python manage.py loaddata incidentes_ejemplo
	$(DC) exec -T problems python manage.py seed_demo --confirm-demo
	$(DC) exec -T knowledge python manage.py loaddata kb_ejemplos

health: ## Consulta /health/ready de cada servicio (requiere make up)
	@for p in 8001:events 8002:access 8003:requests 8004:incidents 8005:problems 8006:knowledge; do \
	  port=$${p%%:*}; name=$${p##*:}; \
	  code=$$(curl -s -o /dev/null -w '%{http_code}' -m 3 http://127.0.0.1:$$port/health/ready || true); \
	  printf '%-10s %s\n' $$name $$code; \
	done

setup-all: ## Instala dependencias de todos los servicios
	@for s in $(SERVICES); do $(MAKE) -C services/$$s setup || exit 1; done

test-all: ## Pruebas de todos los servicios
	@for s in $(SERVICES); do echo "== $$s"; $(MAKE) -C services/$$s test || exit 1; done

lint-all: ## Lint de todos los servicios
	@for s in $(SERVICES); do echo "== $$s"; $(MAKE) -C services/$$s lint || exit 1; done

hooks: ## Instala pre-commit (ruff, secretos, formato)
	pre-commit install

##@ Plan B sin compose: podman kube play (platform/deploy/local/README.md)
kube-build: ## Construye las imágenes locales que usan los manifiestos
	@for s in $(SERVICES); do $(MAKE) -C services/$$s build || exit 1; done
	$(MAKE) -C frontend image

kube-up: ## Levanta los pods con podman kube play (requiere make kube-build)
	@for f in $(KUBE_DIR)/*.yaml; do echo "== $$f"; podman kube play --replace $$f || exit 1; done

kube-down: ## Detiene los pods del plan B (conserva los datos)
	@for f in $(KUBE_DIR)/*.yaml; do podman kube down $$f || true; done

kube-reset: ## Plan B: detiene los pods Y borra sus datos (--force)
	@printf 'Esto borra los datos de los pods. Escribe "si" para continuar: '; read ans; [ "$$ans" = "si" ] || { echo "Cancelado."; exit 1; }
	@for f in $(KUBE_DIR)/*.yaml; do podman kube down --force $$f || true; done

##@ Helm y clúster de testing (platform/deploy/helm, platform/deploy/cluster)
compose-check: ## Valida el compose y los manifiestos de kube play (y que estén al día)
	./platform/deploy/local/check.sh

deploy-check: compose-check helm-check ## Todo lo que valida el CI de platform/deploy

helm-check: ## helm lint + helm template de cada ambiente (y kubeconform si está instalado)
	./platform/deploy/helm/check.sh

test-isolation: ## Comprueba aislamiento y cuotas con recursos temporales (KUBE_CONTEXT obligatorio)
	@test -n "$(KUBE_CONTEXT)" || { echo "Define KUBE_CONTEXT explícitamente"; exit 1; }
	python3 platform/deploy/cluster/test_isolation.py --context "$(KUBE_CONTEXT)"

security-deps: ## pip-audit de los servicios y npm audit del frontend (reportes en .security-reports/)
	bash platform/deploy/security/scan.sh deps

security-images: ## Trivy sobre las 7 imágenes publicadas (IMAGE_TAG=<sha>; falla con críticas sin justificar)
	bash platform/deploy/security/scan.sh images

security-zap: ## OWASP ZAP baseline contra testing (TARGET_URL=http://<ns>.<ip>.sslip.io)
	bash platform/deploy/security/scan.sh zap

testing-down: ## Apaga la VM de testing para no gastar crédito (GCP)
	$(CLUSTER_DIR)/50-cluster-down.sh

testing-up: ## Enciende la VM de testing y espera a que el nodo esté Ready
	$(CLUSTER_DIR)/51-cluster-up.sh

testing-deploy: ## Despliega y siembra la empresa de ejemplo (TESTING_IP=<ip> IMAGE_TAG=<sha> GHCR_USER GHCR_TOKEN)
	NS=$${NS:-empresa-demo} $(CLUSTER_DIR)/60-deploy-testing.sh

testing-images: ## Construye y publica las imágenes en GHCR (GHCR_USER, GHCR_TOKEN con write:packages)
	@test -n "$$GHCR_USER" -a -n "$$GHCR_TOKEN" || { echo "Define GHCR_USER y GHCR_TOKEN"; exit 1; }
	@printf '%s' "$$GHCR_TOKEN" | podman login ghcr.io -u "$$GHCR_USER" --password-stdin
	@tag="$${IMAGE_TAG:-$$(git rev-parse HEAD)}"; for s in $(SERVICES); do \
	  $(MAKE) -C services/$$s build TAG=$$tag && podman push ghcr.io/help-chair/hc-$$s:$$tag || exit 1; done
	@tag="$${IMAGE_TAG:-$$(git rev-parse HEAD)}"; $(MAKE) -C frontend image TAG=$$tag && podman push ghcr.io/help-chair/hc-frontend:$$tag

testing-rollback: ## Revierte el release de Helm en testing (NS=empresa-demo [REVISION=<rev>])
	@ns="$${NS:-empresa-demo}"; \
	if [ -n "$(REVISION)" ]; then \
	  helm rollback "$$ns" "$(REVISION)" -n "$$ns" --wait --timeout 10m; \
	else \
	  helm rollback "$$ns" -n "$$ns" --wait --timeout 10m; \
	fi

testing-tls: ## Instala cert-manager y configura Traefik e issuers (admin)
	$(CLUSTER_DIR)/21-install-cert-manager.sh
	$(CLUSTER_DIR)/22-configure-ingress-tls.sh

testing-dns: ## Apunta DuckDNS a la VM (DUCKDNS_TOKEN, DUCKDNS_DOMAIN, TESTING_IP)
	$(CLUSTER_DIR)/23-update-duckdns.sh

testing-verify: ## Comprueba DNS, redirección y HTTPS del frontend y la API
	$(CLUSTER_DIR)/24-verify-https.sh

testing-schedule: ## Configura encendido/apagado automático de la VM (L-V 08:00-22:00 CST)
	$(CLUSTER_DIR)/52-cluster-schedule.sh

tenant-admin-initialize: ## Invita al administrador mediante fuentes privadas
	uv run --no-project --quiet --with pyyaml==6.0.2 python platform/deploy/cluster/admin_initialize.py

tenant-admin-check: ## Pruebas críticas del administrador y correo
	uv run --no-project --quiet --with pyyaml==6.0.2 python -m unittest discover -s platform/deploy/cluster/tests -p test_admin_initialize.py -v

tenant-provision: ## Aprovisiona una solicitud verificada (ver runbook; dependencias #351/#359)
	uv run --no-project --quiet --with pyyaml==6.0.2 python platform/deploy/cluster/tenant_provision.py

tenant-provision-check: ## Regresiones críticas del controlador, sin clúster
	uv run --no-project --quiet --with pyyaml==6.0.2 python -m unittest discover -s platform/deploy/cluster/tests -p test_tenant_provision.py -v

testing-reset: ## BORRA el namespace empresa-demo (datos incluidos; pide confirmación)
	@printf 'Esto borra empresa-demo y sus datos. Escribe "si": '; read ans; [ "$$ans" = "si" ] || exit 1
	kubectl delete namespace empresa-demo

tenant-create: ## Instala una empresa nueva (EMPRESA, SUBDOMINIO y entorno explícitos; ver runbook)
	python3 platform/deploy/cluster/tenant_create.py

tenant-create-check: ## Pruebas críticas del instalador manual, sin acceso a Kubernetes
	uv run --no-project --quiet --with pyyaml==6.0.2 python -m unittest discover -s platform/deploy/cluster/tests -p test_tenant_create.py -v

production-check: ## Pruebas del despliegue a producción (#360), sin clúster ni GHCR
	python3 -m unittest discover -s platform/deploy/release/tests -p 'test_*.py' -v

migrations-check: ## Migraciones nuevas compatibles con el rollback a N-1 (#372; BASE=origin/develop o la etiqueta anterior)
	python3 platform/deploy/release/migrations.py --base "$(or $(BASE),origin/develop)" services

production-plan: ## Muestra los comandos de un despliegue a producción (VERSION, IMAGE_TAG, TENANTS) sin ejecutarlos
	python3 platform/deploy/release/production.py plan --version "$(VERSION)" --image-tag "$(IMAGE_TAG)" --tenants "$(TENANTS)"

tenant-suspend: ## Suspende un stack (escala a 0): EMPRESA+AMBIENTE o NAMESPACE, KUBE_CONTEXT; DRY_RUN=1 solo muestra, CONFIRMAR=1 aplica
	python3 platform/deploy/cluster/tenant_suspend.py suspend

tenant-resume: ## Reactiva un stack suspendido (BD primero, luego apps); mismas variables que tenant-suspend
	python3 platform/deploy/cluster/tenant_suspend.py resume

tenant-status: ## Estado registrado de una empresa (activa | suspendida); mismas variables que tenant-suspend
	python3 platform/deploy/cluster/tenant_suspend.py status

tenant-suspend-check: ## Pruebas de suspensión y reactivación, sin clúster
	python3 -m unittest discover -s platform/deploy/cluster/tests -p test_tenant_suspend.py -v

resource-check: ## Verifica inventario, colector y cuotas de testing/producción (requiere Helm)
	uv run --no-project --quiet --with pyyaml==6.0.2 python -m unittest discover -s platform/deploy/resources -p 'test_*.py' -v
