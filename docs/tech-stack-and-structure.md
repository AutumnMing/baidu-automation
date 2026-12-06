# 项目技术栈与目录结构说明

> 适用版本：`baidu-automation` 0.2.0（Python `>=3.13`，主要运行于 Windows 10/11）。

## 1. 技术栈

| 领域 | 选型与版本（[pyproject.toml](../pyproject.toml)） | 说明 |
| --- | --- | --- |
| 语言与构建 | Python `>=3.13`，`setuptools>=75` + `wheel` | 采用 `src/` 包布局 |
| CLI 框架 | `typer==0.29.1` | 控制台脚本入口：`bd`、`baidu-automation` |
| 配置与校验 | `pydantic==2.14.3`、`pydantic-settings==2.16.3` | 结合 `config/default.toml` 与 `.env` |
| HTTP 传输 | `httpx>=0.28.1` | 同步客户端，自行实现百度开放平台 HTTP 协议 |
| 日志 | `loguru==0.8.0` | 在 filter 阶段自动遮蔽敏感键值 |
| 路径与存储 | `platformdirs==4.14.5`、SQLite (WAL)、TOML、DPAPI | 账户配置目录、任务库、账户档与加密令牌 |
| 本地压缩 | 7-Zip CLI（`7z` / `7zz`） | 可选，仅 `bd compress dir` 通过子进程调用 |
| HTTP 服务（`[server]`） | `fastapi==0.162.6`、`uvicorn==0.54.0` | 可选 extra，主包不强依赖 |
| MCP 服务（`[mcp]`） | `mcp==2.3.0` | 可选 extra，stdio 传输，主包不强依赖 |
| 质量门禁（`[dev]`） | `pytest==8.4.2`、`pytest-cov==7.1.0`、`ruff==0.17.5`、`mypy==1.20.2` | 单测、分支覆盖率、Lint/格式化与静态类型检查 |

## 2. 仓库目录结构

```text
baidu-automation/
├── pyproject.toml                  # 依赖、脚本入口、pytest/coverage/ruff/mypy 配置
├── README.md                       # 项目总览与快速上手
├── ARCHITECTURE.md                 # 历史设计与 7 阶段实施计划
├── config/
│   └── default.toml                # 非敏感默认配置
├── .env.example                    # 环境变量模板
├── .github/workflows/ci.yml        # CI：quality（Linux）与 e2e（Windows）
├── scripts/
│   ├── phase0_probe.py             # Phase 0 官方接口探测脚本
│   └── e2e_check.py                # 真实账号 CLI 全链路端到端验证
├── docs/                           # 分类文档（见 docs/README.md）
├── tests/
│   ├── conftest.py
│   ├── unit/                       # 按 src/baidu_automation/ 包结构镜像组织（50 个测试文件）
│   └── integration/                # 真实账号集成测试（默认跳过）
└── src/baidu_automation/           # 源码包（67 个 .py 文件）
    ├── __init__.py                 # 唯一承诺稳定的公开 API 导出边界
    ├── __main__.py                 # python -m baidu_automation 入口
    ├── sdk.py                      # 公开 SDK 门面（Baidu 类）
    ├── runtime.py                  # 客户端/任务管理器装配与线程池并发 run_batch
    ├── mcp_server.py               # 可选 MCP stdio 服务入口（14 个工具）
    ├── cli/                        # Typer 命令行层（app.py 及 8 个子命令组、output.py、deps.py）
    ├── server/                     # 可选 FastAPI 本地服务（create_app、routes、executor、auth）
    ├── services/                   # 业务编排层（auth、file、upload、download、batch、compress*、user）
    ├── adapters/
    │   ├── baidu/                  # 百度 HTTP 传输、重试、鉴权注入、分片上传、Range 下载、模型
    │   └── sevenzip/               # 本地 7-Zip 定位、压缩、进度、取消与校验
    ├── api/                        # 官方 HTTP 接口封装（base、auth、files、transfer、user）
    ├── core/                       # 配置、常量、错误码枚举、异常体系、文件锁、脱敏日志、进程检测
    ├── storage/                    # TokenStore(DPAPI)、ProfileStore(TOML)、TaskStore(SQLite)、Migrator
    └── tasks/                      # 任务模型、状态机（TaskStatus/TaskType）、TaskManager
```

## 3. 四层架构与职责边界

系统自上而下分为四层，依赖只允许向下（详见 [guides/architecture.md](guides/architecture.md)）：

| 层级 | 包含模块 | 职责 | 约束 |
| --- | --- | --- | --- |
| **入口层** | `cli/`、`sdk.py`、`server/`、`mcp_server.py` | 参数解析、输出格式化、HTTP/MCP 暴露 | 除 `cli` 外不直接调用 `api/`；`server/` 与 `mcp_server.py` 只封装 `Baidu` / `services` / `tasks` |
| **编排与装配层** | `services/`、`runtime.py` | 客户端装配、路径范围校验、分片策略、并发调度与任务记录 | 不解析命令行参数、不直接打印终端输出 |
| **协议与接口层** | `adapters/baidu/`、`adapters/sevenzip/`、`api/` | HTTP 会话/重试/错误解析、上传下载协议、7z 子进程执行 | 不承载业务编排、不读写任务库 |
| **基础设施层** | `core/`、`storage/`、`tasks/` | 配置加载、异常/日志/文件锁、本地持久化、任务状态流转 | `core/` 不导入任何业务模块；不主动发起百度 HTTP 请求 |

## 4. 核心入口一览

- **CLI 入口**：`bd` / `baidu-automation` → [cli/app.py](../src/baidu_automation/cli/app.py) `run()`（或 `python -m baidu_automation`）。
- **SDK 入口**：`from baidu_automation import Baidu` → [sdk.py](../src/baidu_automation/sdk.py)（支持 `from_account`、`from_settings`、`from_token`）。
- **HTTP 服务入口**：`bd serve --port 8765` → [server/app.py](../src/baidu_automation/server/app.py) `create_app()`。
- **MCP 服务入口**：`bd mcp` → [mcp_server.py](../src/baidu_automation/mcp_server.py) `run()`。
