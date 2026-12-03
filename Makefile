HOST ?= 127.0.0.1
PORT ?= 8600

.PHONY: install build start test e2e check backend-check frontend-check

install:
	cd backend && uv sync
	cd frontend && pnpm install

build:
	cd frontend && pnpm build

start:
	cd backend && uv run uvicorn app.main:build_app --factory --host $(HOST) --port $(PORT)

test:
	cd backend && uv run pytest -q

backend-check:
	cd backend && uv run ruff format --check .
	cd backend && uv run ruff check .
	cd backend && uv run pytest -q

frontend-check:
	cd frontend && pnpm format:check
	cd frontend && pnpm lint
	cd frontend && pnpm exec tsc -b
	cd frontend && pnpm exec vitest run
	cd frontend && pnpm build

check: backend-check frontend-check

e2e:
	cd frontend && pnpm exec playwright test
