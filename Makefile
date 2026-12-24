.PHONY: help install test build clean publish publish-test lint format

POETRY ?= poetry

help:
	@echo "Common targets:"
	@echo "  make install       - Install project and dev dependencies"
	@echo "  make test          - Run test suite"
	@echo "  make build         - Build wheel and sdist"
	@echo "  make clean         - Remove build and cache artifacts"
	@echo "  make lint          - Check lint and formatting (ruff)"
	@echo "  make format        - Apply formatting and safe lint fixes"
	@echo "  make publish-test  - Publish to TestPyPI"
	@echo "  make publish       - Show production release instructions"

install:
	$(POETRY) install

test:
	$(POETRY) run pytest -q

build:
	$(POETRY) build

clean:
	rm -rf build dist .pytest_cache __pycache__ .ruff_cache
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true

lint:
	$(POETRY) run ruff check logcraft tests benchmarks examples
	$(POETRY) run ruff format --check logcraft tests benchmarks examples

format:
	$(POETRY) run ruff check --fix logcraft tests benchmarks examples
	$(POETRY) run ruff format logcraft tests benchmarks examples

publish-test: test lint
	$(POETRY) build
	$(POETRY) publish --repository testpypi

publish:
	@echo "Production publishing uses an explicit matching version tag; see RELEASE.md."
	@exit 1
