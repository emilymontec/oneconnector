.PHONY: demo docs docs-serve test lint

# Demo ejecutable de la Fase 9 (Postgres + Mongo + Redis con Docker Compose).
demo:
	./examples/demo/ejecutar_demo.sh

# Construye el sitio de documentación (MkDocs) en ./site.
docs:
	pip install --quiet -e ".[docs]"
	mkdocs build --strict

# Sirve la documentación en local con recarga automática.
docs-serve:
	pip install --quiet -e ".[docs]"
	mkdocs serve

# Pruebas unitarias (rápidas, sin Docker).
test:
	pytest tests --ignore=tests/integracion

# Lint + tipos, igual que el job "lint" de CI.
lint:
	ruff check src tests api scripts migrations benchmarks examples
	ruff format --check src tests api scripts migrations benchmarks examples
	mypy src/oneconnector
