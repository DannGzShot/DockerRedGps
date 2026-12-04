# Autor: DannGzShot
# Fecha de creacion: 16/03/2026
# Descripcion: Centraliza comandos para levantar, construir y administrar el entorno Docker local.

PROJECT_ROOT := $(abspath $(dir $(firstword $(MAKEFILE_LIST))))
-include $(PROJECT_ROOT)/.env

SETUP_ARGS ?=
.DEFAULT_GOAL := help

SSHUTTLE_REMOTE ?= qa
SSH_CONFIG ?= $(shell printf '%s/.ssh/config' "$$HOME")
SSHUTTLE_SSH_CMD ?= ssh -F $(SSH_CONFIG)
SSHUTTLE_EXCLUDE_HOST ?= $(shell ssh -F "$(SSH_CONFIG)" -G "$(SSHUTTLE_REMOTE)" 2>/dev/null | awk '$$1 == "hostname" {print $$2; exit}')
SSHUTTLE_EXCLUDE_PORT ?= $(shell ssh -F "$(SSH_CONFIG)" -G "$(SSHUTTLE_REMOTE)" 2>/dev/null | awk '$$1 == "port" {print $$2; exit}')
SSH_TUNNEL_EXCLUDE_HOST ?= $(if $(SSHUTTLE_EXCLUDE_HOST),$(SSHUTTLE_EXCLUDE_HOST),$(or $(SSH_TUNNEL_HOST),127.0.0.1))
SSH_TUNNEL_EXCLUDE_PORT ?= $(if $(SSHUTTLE_EXCLUDE_PORT),$(SSHUTTLE_EXCLUDE_PORT),$(or $(SSH_TUNNEL_PORT),22))
SSHUTTLE_EXCLUDE_REMOTE ?= $(SSH_TUNNEL_EXCLUDE_HOST):$(SSH_TUNNEL_EXCLUDE_PORT)
SSHUTTLE_JUMP_EXCLUDES ?= $(shell $(PYTHON) "$(PROJECT_ROOT)/docker/bin/sshuttle-routes" jumps --config "$(SSH_CONFIG)" --remote "$(SSHUTTLE_REMOTE)" || printf 'SSHUTTLE_ROUTE_ERROR')
SSHUTTLE_LOOPBACK_EXCLUDE ?= 127.0.0.1/32
# Solo infraestructura de QA: con 0/0 todo Internet pasaba por el túnel SSH (~3 Mbps).
SSHUTTLE_PRIVATE_ROUTES ?= 10.0.0.0/8
SSHUTTLE_EXTRA_ROUTES ?= 64.225.91.196/32 45.55.108.249/32
SSHUTTLE_ROUTE_SOURCES ?= $(abspath $(CACHE_SERVERS_LOCAL_PATH)) $(abspath $(REDIS_LOCAL_PATH)) $(wildcard $(PROJECT_ROOT)/docker-compose.override.yml)
SSHUTTLE_AUTO_ROUTES ?= $(shell $(PYTHON) "$(PROJECT_ROOT)/docker/bin/sshuttle-routes" routes $(foreach subnet,$(SSHUTTLE_PRIVATE_ROUTES),--covered "$(subnet)") $(foreach source,$(SSHUTTLE_ROUTE_SOURCES),"$(source)") || printf 'SSHUTTLE_ROUTE_ERROR')
SSHUTTLE_ROUTES ?= $(SSHUTTLE_PRIVATE_ROUTES) $(SSHUTTLE_EXTRA_ROUTES) $(SSHUTTLE_AUTO_ROUTES)
SSHUTTLE_FLAGS ?= --dns
SSHUTTLE_PIDFILE ?= $(PROJECT_ROOT)/docker/runtime/sshuttle-qa.pid
SSHUTTLE_COMMAND = sshuttle $(SSHUTTLE_FLAGS) -r $(SSHUTTLE_REMOTE) -e "$(SSHUTTLE_SSH_CMD)" -x $(SSHUTTLE_EXCLUDE_REMOTE) $(foreach endpoint,$(SSHUTTLE_JUMP_EXCLUDES),-x $(endpoint)) -x $(SSHUTTLE_LOOPBACK_EXCLUDE) $(SSHUTTLE_ROUTES)
REDIS_REMOTE_PATH ?= /home/redgps/redisCache.ini
REDIS_LOCAL_PATH ?= docker/php/redisCache.ini
CACHE_SERVERS_REMOTE_PATH ?= /var/cache/files/cache_servidores
CACHE_SERVERS_LOCAL_PATH ?= docker/var-cache/files/cache_servidores
CACHE_SERVER_FILES ?= cache_servers_.json cache_servers_ALERTA.json cache_servers_API.json cache_servers_GATEWAY.json cache_servers_HISTORY.json cache_servers_HISTORY2.json cache_servers_HISTORY3.json cache_servers_HISTORYWEB.json cache_servers_MASTER.json cache_servers_MONGODB.json cache_servers_MQTT.json cache_servers_OTHER.json cache_servers_PAQUETES.json cache_servers_PROCESSHIST.json cache_servers_PROCESSMQ.json cache_servers_REDISMQ.json cache_servers_REGION_DATACENTER.json cache_servers_SLAVE.json cache_servers_SLAVEDATOGPS.json cache_servers_STREAMING.json cache_servers_WEBGEO.json cache_servers_WEBSOCK.json cache_servers_WEBSRV.json last_update.txt
PYTHON ?= python3
QA_AUTOLOAD_MEMORY_LIMIT ?= 256M
UID ?= $(shell id -u)
GID ?= $(shell id -g)
export QA_SSH_USER QA_SSH_IDENTITY QA_SSH_HOST QA_SSH_PORT QA_SSH_PROXYJUMP QA_SSH_JUMP_HOST QA_SSH_JUMP_PORT SSH_CONFIG SSHUTTLE_REMOTE UID GID

.PHONY: help git-help up build down ps config \
	setup-wizard setup-wizard-dry-run doctor-qa doctor-qa-check ssh-config-qa \
	install-tools install-tools-linux install-tools-mac install-docker doctor hosts-print hosts-install \
	app-repos-status app-repos-pull app-repos-pull-dev app-repos-pull-qa \
	logs-dev logs-dev-apache logs-dev-php logs-dev-cli logs-dev-full \
	logs-qa logs-qa-apache logs-qa-php logs-qa-cli logs-qa-full logs-qa-fatal \
	logs-gateway logs-master logs-master-apache logs-master-php logs-master-cli logs-master-full \
	logs-clear logs-clear-dev logs-clear-qa logs-clear-gateway logs-clear-master \
	certs certs-install certs-install-linux certs-install-mac redis-config-qa maps-config-qa hosts-config-qa cache-servers-qa cache-autoload-qa setup-qa vpn-qa vpn-qa-start vpn-qa-stop

help:
	@printf '%s\n' \
		'make setup-wizard       Instalación guiada de SSH, repositorios, certificados y Docker.' \
		'make doctor-qa          Aplica las reparaciones locales y verifica QA.' \
		'make doctor-qa-check    Solo diagnostica, sin modificar la configuración.' \
		'make ssh-config-qa      Migra QA y conserva la conexión anterior.' \
		'make setup-qa           Instala herramientas y prepara el entorno automáticamente.' \
		'make vpn-qa             Abre el túnel para los servidores de QA.' \
		'make vpn-qa-stop        Detiene el túnel iniciado por el asistente.' \
		'make hosts-config-qa    Sincroniza los alias internos de QA para Docker.' \
		'make maps-config-qa     Aplica la API key de Google Maps de .env en QA.' \
		'make certs-install      Genera y confía los certificados HTTPS locales.'

git-help:
	bash "$(PROJECT_ROOT)/bin/git-tools.sh" shell-help

up: certs
	docker compose up -d

build: certs
	docker compose up -d --build

down:
	docker compose down

ps:
	docker compose ps

config:
	docker compose config

setup-wizard:
	@command -v $(PYTHON) >/dev/null 2>&1 || $(MAKE) install-tools
	$(PYTHON) docker/bin/setup-wizard $(SETUP_ARGS)

setup-wizard-dry-run:
	@command -v $(PYTHON) >/dev/null 2>&1 || { echo "Falta python3. Instala python3 o ejecuta make install-tools."; exit 1; }
	$(PYTHON) docker/bin/setup-wizard --dry-run $(SETUP_ARGS)

doctor-qa:
	@command -v $(PYTHON) >/dev/null 2>&1 || $(MAKE) install-tools
	$(PYTHON) docker/bin/setup-wizard --yes $(SETUP_ARGS)

doctor-qa-check:
	$(PYTHON) docker/bin/setup-wizard --doctor-only $(SETUP_ARGS)

ssh-config-qa:
	$(PYTHON) docker/bin/setup-wizard --ssh-only --yes $(SETUP_ARGS)

install-tools:
	@if [ "$$(uname -s)" = "Darwin" ]; then \
		$(MAKE) install-tools-mac; \
	elif [ "$$(uname -s)" = "Linux" ]; then \
		$(MAKE) install-tools-linux; \
	else \
		echo "Sistema no soportado para instalacion automatica de herramientas: $$(uname -s)"; \
		exit 1; \
	fi

install-tools-linux:
	docker/bin/install-tools Linux

install-tools-mac:
	docker/bin/install-tools Darwin

install-docker:
	docker/bin/install-docker

doctor:
	@command -v docker >/dev/null 2>&1 || { echo "Falta docker."; exit 1; }
	@docker compose version >/dev/null 2>&1 || { echo "Falta Docker Compose v2."; exit 1; }
	@command -v $(PYTHON) >/dev/null 2>&1 || { echo "Falta python3. Ejecuta make install-tools."; exit 1; }
	@command -v sshuttle >/dev/null 2>&1 || { echo "Falta sshuttle. Ejecuta make install-tools."; exit 1; }
	@command -v openssl >/dev/null 2>&1 || { echo "Falta openssl. Ejecuta make install-tools."; exit 1; }
	@(command -v curl >/dev/null 2>&1 || command -v wget >/dev/null 2>&1) || { echo "Falta curl o wget. Ejecuta make install-tools."; exit 1; }
	@echo "Herramientas basicas disponibles."

hosts-print:
	@printf '%s\n' \
		'127.0.0.1 dev.redgps.local' \
		'127.0.0.1 dev.reportes.local' \
		'127.0.0.1 dev.partners.local' \
		'127.0.0.1 qa.redgps.local' \
		'127.0.0.1 qa.reportes.local' \
		'127.0.0.1 qa.partners.local'

hosts-install:
	$(PYTHON) docker/bin/setup-wizard --hosts-only --yes $(SETUP_ARGS)

app-repos-status:
	docker/bin/update-app-repos all --status

app-repos-pull:
	docker/bin/update-app-repos all

app-repos-pull-dev:
	docker/bin/update-app-repos dev

app-repos-pull-qa:
	docker/bin/update-app-repos qa

logs-dev logs-dev-full:
	docker/bin/logs dev full

logs-dev-apache:
	docker/bin/logs dev apache

logs-dev-php:
	docker/bin/logs dev php

logs-dev-cli:
	docker/bin/logs dev cli

logs-qa logs-qa-full:
	docker/bin/logs qa full

logs-qa-apache:
	docker/bin/logs qa apache

logs-qa-php:
	docker/bin/logs qa php

logs-qa-cli:
	docker/bin/logs qa cli

# Muestra en tiempo real solo fallos PHP que detienen o impiden ejecutar la aplicacion.
logs-qa-fatal:
	@docker compose logs -f --tail="$${TAIL:-100}" qa_web | grep --line-buffered -Ei 'PHP (Fatal|Parse|Compile|Startup) error|Fatal error|Parse error|Uncaught (Error|Exception)|Allowed memory size.*exhausted'

logs-gateway:
	docker/bin/logs gateway full

logs-master logs-master-full logs-master-apache logs-master-php logs-master-cli:
	@echo "MASTER queda preparado, pero no esta integrado en este docker-compose."

logs-clear:
	docker/bin/clear-logs all

logs-clear-dev:
	docker/bin/clear-logs dev

logs-clear-qa:
	docker/bin/clear-logs qa

logs-clear-gateway:
	docker/bin/clear-logs gateway

logs-clear-master:
	docker/bin/clear-logs master

certs:
	docker/bin/generate-certs

certs-install:
	@if [ "$$(uname -s)" = "Darwin" ]; then \
		$(MAKE) certs-install-mac; \
	elif [ "$$(uname -s)" = "Linux" ]; then \
		$(MAKE) certs-install-linux; \
	else \
		echo "Sistema no soportado para instalar certificados automaticamente: $$(uname -s)"; \
		exit 1; \
	fi

certs-install-linux: certs
	docker/bin/install-certs Linux

certs-install-mac: certs
	docker/bin/install-certs Darwin

redis-config-qa: ssh-config-qa
	$(PYTHON) docker/bin/sync-qa-config redis --config "$(SSH_CONFIG)" --remote "$(SSHUTTLE_REMOTE)" --source "$(REDIS_REMOTE_PATH)" --destination "$(REDIS_LOCAL_PATH)"

maps-config-qa:
	docker compose up -d --no-deps --force-recreate qa_web

hosts-config-qa: ssh-config-qa
	$(PYTHON) docker/bin/sync-qa-config hosts --config "$(SSH_CONFIG)" --remote "$(SSHUTTLE_REMOTE)" --source /etc/hosts --destination docker-compose.override.yml

cache-servers-qa: ssh-config-qa
	$(PYTHON) docker/bin/sync-qa-config cache --config "$(SSH_CONFIG)" --remote "$(SSHUTTLE_REMOTE)" --source "$(CACHE_SERVERS_REMOTE_PATH)" --destination "$(CACHE_SERVERS_LOCAL_PATH)" $(CACHE_SERVER_FILES)

cache-autoload-qa:
	@docker compose exec -T -w /var/www/html/web/redgps/public qa_web php -d memory_limit="$(QA_AUTOLOAD_MEMORY_LIMIT)" -d auto_prepend_file= /home/git/repositorios/docker/bin/generate-qa-autoload

setup-qa:
	$(MAKE) install-tools
	$(PYTHON) docker/bin/setup-wizard --yes $(SETUP_ARGS)

vpn-qa:
	$(if $(findstring SSHUTTLE_ROUTE_ERROR,$(SSHUTTLE_ROUTES) $(SSHUTTLE_JUMP_EXCLUDES)),$(error No se pudieron calcular las rutas o exclusiones SSH de vpn-qa))
	$(SSHUTTLE_COMMAND)

vpn-qa-start:
	$(if $(findstring SSHUTTLE_ROUTE_ERROR,$(SSHUTTLE_ROUTES) $(SSHUTTLE_JUMP_EXCLUDES)),$(error No se pudieron calcular las rutas o exclusiones SSH de vpn-qa))
	$(PYTHON) docker/bin/vpn-qa-session --pidfile "$(SSHUTTLE_PIDFILE)" start -- $(SSHUTTLE_COMMAND)

vpn-qa-stop:
	$(PYTHON) docker/bin/vpn-qa-session --pidfile "$(SSHUTTLE_PIDFILE)" stop
