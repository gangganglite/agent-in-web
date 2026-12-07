# 后端应用目录与文件划分

## 启动入口与业务模块

```text
backend/
├── main.py             # 应用工厂、生命周期、依赖组装
└── app/
    ├── router.py       # 汇总本地路由、健康检查和页面回退
    ├── cli.py          # 账号管理命令入口
    ├── db.py           # 共享 ORM Base、引擎、会话工厂和建表
    ├── auth/           # 账号、登录状态和会话
    ├── agents/         # 智能体及其工作区、技能、参考文件和 MCP
    ├── credentials/    # 模型接口凭证和模型目录
    ├── core/           # AgentScope 集成及公共 HTTP 适配
    └── shared/         # 跨模块通用错误和常量
```

- 自有业务接口注册在各模块的 `router.py`，由 `backend/app/router.py` 统一汇总。`backend/main.py` 先注册本地路由，再挂载上游 `/api/as`，最后注册回退路由。上游接口沿用 `core/allowlist.py` 的放行规则。
- 按业务归属扩展现有模块。技能、参考文件和 MCP 随智能体工作区及导入、删除流程一起管理，放在 `agents/`。多个模块共同使用的通用错误和常量可放入 `shared/`，业务规则保留在所属模块。

## 模块内的分层

| 位置 | 职责 |
| --- | --- |
| `router.py`、`schemas.py` | HTTP 接口层。路由函数承担 Controller 职责，处理请求结构和简单字段校验、提取当前用户、转换业务参数、调用应用用例并返回 HTTP 响应。请求和响应的 Pydantic 模型按需放在 `schemas.py`。 |
| `application/` | 应用层。应用服务和用例函数编排资源归属检查、领域规则调用、仓储读写、事务提交、事件处理和跨资源补偿。用例接收业务参数和所需依赖。 |
| `domain/` | 领域层。放业务模型、业务规则、领域错误、仓储契约和领域事件。登录锁定、模型目录规则、MCP 配置合并与脱敏分别由所属模块维护。 |
| `infrastructure/` | 基础设施层。实现仓储和资源适配，封装 SQLAlchemy、AgentScope SDK、文件系统和上传暂存等细节。ORM 模型随数据所属模块放置。 |

调用方向为 `router.py` → `application/` → `domain/`。应用层通过仓储、事务或资源契约调用基础设施，由 `backend/main.py` 组装具体实现。FastAPI 的请求对象留在接口层，SQLAlchemy 和 AgentScope 的类型留在基础设施、集成和组装代码中。通用业务错误由 `core/http_errors.py` 转成 HTTP 响应。

## 文件拆分与命名

- 紧密相关的用例可共用 `application/service.py`，例如登录、登出、会话解析和密码重置。形成独立职责的用例按业务命名，例如 `agents/application/import_agent.py`、`delete_agent.py`、`mcps.py`。
- 领域协议按调用者需要的操作定义。仓储契约放在 `domain/repositories.py`，用于事务、外部资源等能力的协议可按职责放在 `application/ports.py` 或 `domain/ports.py`。具体仓储用 `repository.py`、`mcp_repository.py` 等名称，模块同时拥有多个相关仓储时可共用 `repositories.py`。
- `app/db.py` 提供共享数据库能力并在建表前加载 ORM 模型。账号和登录会话模型归 `auth/infrastructure/`，MCP 持久化模型归 `agents/infrastructure/`，凭证通过 `credentials/infrastructure/` 适配 AgentScope 存储。仓储执行读写，应用用例决定提交时机。
- 根据现有职责增加文件。新增接口时先确定业务模块和用例，再决定是否需要请求模型、领域规则或资源适配器。

## 领域事件与事务

- 有明确后续处理的业务事实可定义在所属模块的 `domain/events.py`，处理器放在 `application/event_handlers.py`，由组装入口注入。事件只携带处理所需的业务标识和变更类型，密钥与完整配置由仓储管理。
- 当前 `McpConfigChanged` 在配置新增、更新或删除提交成功后同步处理。提交失败时结束事务并跳过事件处理。工作区刷新失败时保留已提交配置并返回脱敏的 `500`，下次加载工作区时重新读取配置。
- 导入和删除智能体涉及的工作区、会话和存储顺序由应用用例直接编排。导入失败时由用例负责补偿清理。
