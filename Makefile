# Три команды: docker compose up --build  ->  make sample  ->  make demo
# Без make (Windows): см. README, раздел «Запуск».
COMPOSE = docker compose -f docker/docker-compose.yml

up:
	$(COMPOSE) up --build

sample:
	$(COMPOSE) run --rm --no-deps api python scripts/make_sample.py --extra $(or $(EXTRA),300)

demo:
	$(COMPOSE) run --rm --no-deps api ilfa demo

test:
	python -m pytest -q

lint:
	ruff check .
