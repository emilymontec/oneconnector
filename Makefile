.PHONY: demo test lint

# Demo ejecutable de la Fase 9 (Postgres + Mongo + Redis con Docker Compose).
demo:
	./examples/demo/ejecutar_demo.sh

# Pruebas unitarias (rápidas, sin Docker).
test:
	pytest tests --ignore=tests/integracion

# Lint + tipos, igual que el job "lint" de CI.
lint:
	ruff check src tests api scripts migrations benchmarks
	ruff format --check src tests api scripts migrations benchmarks
	mypy src/oneconnector
