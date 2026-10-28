SHELL := /bin/bash
ENGINE := cd engine &&
WEB := cd web &&

.PHONY: setup check test

setup:
	$(ENGINE) uv sync
	$(WEB) npm ci

check:
	$(ENGINE) uv run ruff check .
	$(ENGINE) uv run ruff format --check .
	$(ENGINE) uv run pyright
	$(ENGINE) uv run pytest -m "not live" -q
	$(WEB) npx tsc --noEmit
	$(WEB) npx eslint .
	$(WEB) npx vitest run

test:
	$(ENGINE) uv run pytest -m "not live" -q
	$(WEB) npx vitest run
