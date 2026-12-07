# 项目规则

自托管 Web Agent 控制台：基于 AgentScope 2.x 的 Agent Service，并改造其自带 Web 界面。需求与设计见 `mai-specs/999-web-agent-console/`。

## 约定

- 安装依赖或克隆代码时默认不使用代理。只有网络确实不通时，才为该条命令临时设置：`https_proxy=http://127.0.0.1:7890 http_proxy=http://127.0.0.1:7890 all_proxy=socks5://127.0.0.1:7890`。
- 新增或调整后端用例、路由、仓储、领域事件和目录结构时，先阅读仓库根目录下的 `.agents/rules/backend-structure.md`。[后端应用目录与文件划分](./backend-structure.md)

## 验证命令

改动后运行受影响一侧的全部命令，全部通过才算完成。

```bash
# 后端（在 backend/ 下）
uv run ruff format --check .
uv run ruff check .
uv run pytest -q

# 前端（在 frontend/ 下）
pnpm format:check
pnpm lint
pnpm exec tsc -b
pnpm exec vitest run
pnpm build
pnpm exec playwright test
```

也可以在项目根目录运行 `make check` 和 `make e2e`。

## 其他约定

- 不修改上游 Python 包，只通过它公开的扩展点接入。
- 前端是上游示例界面（来源见 `frontend/UPSTREAM.md`）的改造版：在上游组件上修改，沿用它的组件库、语言包和目录习惯，不整体重写。
- 上游接口默认拒绝，只放行 `backend/app/core/allowlist.py` 里列出的；前端不得调用清单外的上游接口（端到端测试会因 `/api/` 下的 404 或 5xx 失败）。
- 端到端测试固定使用 8610、8611，不用 8000、8600、6379；结束时不要留下监听进程。
- 测试中的密钥必须是明显假值；不写进日志、截图或汇报。
- 数据目录按密钥对待。`aiosqlite`、`sqlalchemy.engine`、`sqlalchemy.pool`、`mcp`、`httpx`、`httpx2`、`httpcore`、`httpcore2` 固定在 WARNING，不要调低。
- TypeScript 不使用 `any`；代码按格式化工具输出提交。
