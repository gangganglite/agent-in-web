# 自托管 Web Agent 控制台

把原本在本机 Codex 或 Claude Code 里跑的运营类智能体，搬到一个可以用浏览器访问的服务上。每个智能体有自己的规则（相当于 `AGENTS.md`）、技能、MCP、参考文件和会话，全部在网页上管理。

## 这个项目解决什么问题

用 Codex 或 Claude Code 跑日常运营任务时，智能体绑在你正在用的那台电脑和那个终端上：占用本机资源，离开电脑就无法操作，规则、技能和 MCP 密钥散落在各个工作目录的配置文件里。

本项目把这套东西变成一个常驻服务：

| | 本机 Codex / Claude Code | 本项目 |
|---|---|---|
| 运行位置 | 你正在用的电脑 | 一台常开的机器或服务器，电脑上只需要浏览器 |
| 使用入口 | 终端或桌面应用，要先进入对应的工作目录 | 浏览器登录后选择智能体 |
| 多个工作目录 | 每个目录各自维护 `AGENTS.md`、技能和 MCP 配置文件 | 每个目录导入成一个智能体，在同一个页面里切换和修改 |
| 规则、技能、MCP 的修改 | 改本机文件 | 在网页上改，规则从下一条消息起生效 |
| 密钥 | 通常明文写在本机的配置文件里 | 集中保存在服务端，页面上默认打码，点小眼睛才显示 |
| 会话记录 | 保存在本机 | 保存在服务端，换一台电脑登录也能看到 |
| 迁移与备份 | 逐个目录处理 | 复制一个数据目录 |
| 模型 | 各工具自己的账号或配置 | 任何兼容 OpenAI Responses 格式的接口，在页面上配置 |

已有的 Codex 工作目录可以直接导入：页面会识别其中的 `AGENTS.md`、`.agents/skills/` 和 `.codex/config.toml` 里的 MCP，预览后生成一个智能体。

### 不适合的场景

- **写代码**。这是面向运营任务的控制台，没有代码编辑、差异查看、Git 集成这些能力，开发工作仍应使用 Codex 或 Claude Code。
- **需要逐步人工确认的操作**。这一版所有工具调用都直接执行，命令直接运行在服务所在的机器上，没有沙箱，也没有确认按钮。
- **手机上使用**。这一版只支持桌面浏览器。

## 文档

- [使用文档](docs/使用文档.md)：登录、配置模型、创建或导入智能体、对话、管理技能与 MCP。
- 需求与技术方案：`mai-specs/999-web-agent-console/`。

## 项目结构

后端在 `backend/`，基于 AgentScope 2.x 的 Agent Service；前端在 `frontend/`，是上游示例界面的改造版，来源见 `frontend/UPSTREAM.md`。

后端从 `backend/main.py` 启动，`backend/app/router.py` 汇总路由，登录、智能体和凭证的接口分别在各自模块的 `router.py` 中。

模块用 `schemas.py` 定义 HTTP 请求和响应，`application/` 编排用例与事务，`domain/` 定义业务规则，`infrastructure/` 封装各模块的数据库、文件系统或 AgentScope 存储操作。

## 环境要求

- Python 3.12 或更高版本
- uv
- Node.js 22 或更高版本
- pnpm
- 本地命令类 MCP 由后端机器执行；如果要使用 `npx` 启动的 MCP，运行服务的环境变量 `PATH` 里必须能找到 `npx`

## 安装、构建与启动

```bash
make install
make build
cd backend && uv run python -m app.cli create-user <用户名>
cd .. && make start
```

创建账号时需要交互输入密码；脚本可使用 `--password-stdin`：

```bash
printf '%s\n' '<密码>' | uv run python -m app.cli create-user <用户名> --password-stdin
```

默认监听 `127.0.0.1:8600`，可用 `HOST`、`PORT` 修改：

```bash
make start HOST=0.0.0.0 PORT=8600
```

## 前端开发（热更新）

`make start` 提供的是 `frontend/dist` 里的构建产物，改 `frontend/src` 后要重新 `make build` 才会生效。开发时改用：

```bash
make dev
```

页面仍是 `http://127.0.0.1:8600`，改前端源码即时生效；`/api` 由 Vite 代理到内部端口 `3000` 上的后端（`API_PORT` 可改）。两个端口都能覆盖，例如 `make dev PORT=5173 API_PORT=8600` 改为 5173 打开页面、后端留在 8600。后端代码改动不会自动重载，需要重启 `make dev`。

## 保存服务日志

把标准输出和标准错误追加保存到项目根目录的 `.run/server.log`：

```bash
mkdir -p .run
make start >> .run/server.log 2>&1
```

`aiosqlite`、`sqlalchemy.engine`、`sqlalchemy.pool`、`mcp`、`httpx`、`httpx2`、`httpcore`、`httpcore2` 这些日志器被固定在 WARNING，是为了避免数据库参数、MCP 地址和请求头里的密钥进入日志。不要把它们调低。应用还对网址查询参数和 `Bearer` 令牌做日志打码，但日志文件仍应按敏感文件对待。

## OpenTelemetry（可选）

默认关闭。要同时追踪 HTTP 请求和智能体执行，启动服务前设置：

```bash
AIW_OTEL_ENABLED=true \
AIW_OTEL_SERVICE_NAME=aiw-console \
AIW_OTEL_ENDPOINT=http://127.0.0.1:4318/v1/traces \
make start
```

应用导出 AgentScope 的执行 span（包括 `invoke_agent`、`chat` 和 `execute_tool`），并为每个被采样的 FastAPI HTTP 请求导出一个入口 span，覆盖控制台及挂载的 `/api/as` 路由。入口 span 可查看请求方法、匹配的路由、状态码和耗时。

`AIW_OTEL_SAMPLE_RATIO` 控制根 trace 的采样率（0–1，默认 1），子 span 跟随父级采样决定。省略 `AIW_OTEL_ENDPOINT` 时，OTel SDK 从标准环境变量（如 `OTEL_EXPORTER_OTLP_ENDPOINT`）读取导出地址。

使用阿里云 ARMS 时，还需要额外设置三个 header 参数：

```bash
AIW_OTEL_ENDPOINT=https://<your-arms-endpoint>/apm/trace/opentelemetry/v1/traces \
AIW_OTEL_ARMS_LICENSE_KEY=<license-key> \
AIW_OTEL_ARMS_PROJECT=<project> \
AIW_OTEL_CMS_WORKSPACE=<workspace> \
make start
```

它们分别对应 `x-arms-license-key`、`x-arms-project`、`x-cms-workspace`；不设置时不会发送这三个 header。

trace 会包含模型输入/输出消息、工具参数和结果，OTLP 后端必须按敏感数据管理；接入外部平台前先脱敏或降低采样。

## 数据目录、备份与迁移

默认数据目录是项目根目录下的 `data/`，可用 `AIW_DATA_DIR` 修改。目录中包含：

- `console.db`：账号、登录会话、MCP 配置和本项目数据
- `agentscope.db`：上游 AgentScope 的智能体、会话、消息和模型凭证
- `workspaces/`：各智能体的工作目录
- `tmp/`：上传暂存区

模型密钥和 MCP 密钥会保存在数据库中，工作目录里也可能有智能体写入的敏感内容。备份、复制和迁移时必须把整个数据目录当作密钥对待，限制文件权限和访问范围。迁移时停止服务后复制整个数据目录，再在新机器上用同一个 `AIW_DATA_DIR` 启动。

## HTTPS 与 Cookie

开发时可用 `http://127.0.0.1:8600`。部署到本机以外时必须通过 HTTPS 访问，并设置：

```bash
AIW_COOKIE_SECURE=true
```

这样在非 HTTPS 连接上浏览器不会发送登录 Cookie。不要因为反向代理终止 TLS 而关闭这个设置，除非应用本身也只接受 HTTPS 来源。

## 验证

```bash
make check   # 后端检查与测试、前端格式/lint/类型/单元测试/构建
make e2e     # Playwright 端到端测试，会自行拉起和关闭测试服务
make test    # 仅后端 pytest
```

端到端测试只使用 Chromium，固定使用 8610（应用）和 8611（控制与假模型），截图保存在 `.run/e2e-screens/`。
