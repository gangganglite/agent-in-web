HOST ?= 127.0.0.1
PORT ?= 8600
# 仅 dev 使用：后端在内部端口提供 /api，由 Vite 代理转发。
API_PORT ?= 3000

.PHONY: install build start dev test e2e check backend-check frontend-check

install:
	cd backend && uv sync
	cd frontend && pnpm install

build:
	cd frontend && pnpm build

start:
	cd backend && uv run uvicorn main:build_app --factory --host $(HOST) --port $(PORT) --timeout-graceful-shutdown 10

# 前端开发服务器（HMR）。页面地址与 make start 相同（$(PORT)），改前端源码即时生效；
# /api 经 Vite 代理转发到 $(API_PORT) 上的后端。两个端口都可用变量覆盖，例如
# `make dev PORT=5173 API_PORT=8600` 改成 5173 打开页面、后端仍留在 8600。
# 用 set -m 让后端独占一个进程组，退出时整组回收；直接调本地 vite，避免 pnpm
# 在 make 里触发依赖状态检查。
dev:
	@printf '页面: http://%s:%s\n' $(HOST) $(PORT)
	@printf '接口: http://%s:%s（只有 /api 走代理）\n' $(HOST) $(API_PORT)
	@set -e; set -m; \
	cd backend && uv run uvicorn main:build_app --factory --host $(HOST) --port $(API_PORT) --timeout-graceful-shutdown 10 & \
	backend_pid=$$!; \
	trap 'kill -- -$$backend_pid 2>/dev/null || true' EXIT INT TERM; \
	cd frontend && AIW_API_TARGET=http://$(HOST):$(API_PORT) ./node_modules/.bin/vite --host $(HOST) --port $(PORT) --strictPort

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
