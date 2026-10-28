SHELL := /bin/bash
ENGINE := cd engine &&

.PHONY: setup check test

setup:
	$(ENGINE) uv sync

check:
	$(ENGINE) uv run ruff check .
	$(ENGINE) uv run ruff format --check .
	$(ENGINE) uv run pyright
	$(ENGINE) uv run pytest -m "not live" -q

test:
	$(ENGINE) uv run pytest -m "not live" -q
