SHELL := /bin/bash
ENGINE := cd engine &&
WEB := cd web &&

.PHONY: setup check test perf e2e contracts docs dev-api dev-web fixtures synthetic

setup:  ## uv sync + npm ci
	$(ENGINE) uv sync
	$(WEB) npm ci

check:  ## lint, typecheck and tests for engine + web
	$(ENGINE) uv run ruff check .
	$(ENGINE) uv run ruff format --check .
	$(ENGINE) uv run pyright
	$(ENGINE) uv run pytest -m "not live and not perf" -q
	$(WEB) npx tsc --noEmit
	$(WEB) npx eslint .
	$(WEB) npx vitest run

test:  ## tests only
	$(ENGINE) uv run pytest -m "not live and not perf" -q
	$(WEB) npx vitest run

perf:  ## timing budgets (CI runs these; locally, run on a quiet machine)
	$(ENGINE) uv run pytest -m perf -q

e2e:  ## Playwright against mock mode (needs `npx playwright install chromium` once)
	$(WEB) npx playwright test

contracts:  ## export OpenAPI + Screen JSON Schema, then regenerate TS types
	$(ENGINE) uv run python scripts/export_openapi.py
	$(WEB) npm run gen:types

docs:  ## generate docs/metrics.md from config/metrics.yaml
	$(ENGINE) uv run python scripts/gen_metrics_doc.py

dev-api:  ## API on $${GLINT_API_PORT:-8000}
	$(ENGINE) uv run uvicorn glint.api.app:create_app --factory --reload --port $${GLINT_API_PORT:-8000}

dev-web:  ## UI on $${PORT:-3000}
	$(WEB) PORT=$${PORT:-3000} npm run dev

fixtures:  ## rebuild real SEC fixtures (network; needs GLINT_SEC_USER_AGENT in .env)
	$(ENGINE) uv run glint fixtures sec

synthetic:  ## rebuild the synthetic build + web mocks
	$(ENGINE) uv run glint fixtures synthetic
