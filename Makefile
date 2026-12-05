.PHONY: run
run:
	@docker compose version >/dev/null 2>&1 || { printf '%s\n' 'Docker Compose is required. Install Docker Desktop or the Docker Compose plugin.' >&2; exit 1; }
	@docker info --format '{{.ServerVersion}}' >/dev/null || { printf '%s\n' 'Start Docker and run make run again.' >&2; exit 1; }
	docker compose run --build --rm --no-deps -T --user "$$(id -u):$$(id -g)" model-prep
	docker compose up --build --wait --wait-timeout 480 figures map-ui
	@printf '%s\n' 'Open http://127.0.0.1:8002'
