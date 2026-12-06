# Baidu Automation 文档中心

本目录按**核心开发参考**、**指南与架构**、**接口规范**与**设计方案**四类组织，便于开发者与 AI Agent 快速定位所需信息。

## 核心文档（必读）

| 文档 | 说明 |
| --- | --- |
| [tech-stack-and-structure.md](tech-stack-and-structure.md) | 技术栈、目录结构、四层架构与模块职责 |
| [dev-commands.md](dev-commands.md) | 本地环境搭建、构建、CLI/HTTP/MCP 运行与测试门禁命令 |
| [coding-conventions.md](coding-conventions.md) | 代码规范（Ruff/Mypy）、分层约束、任务状态机与 API 调用约定 |
| [protected-configs.md](protected-configs.md) | 禁止随意修改的核心配置、边界守卫与敏感目录/凭据清单 |

## 指南与架构（`guides/`）

| 文档 | 说明 |
| --- | --- |
| [guides/architecture.md](guides/architecture.md) | 0.2.0 实现架构快照、模块依赖图与关键数据流（配套 [guides/architecture.mmd](guides/architecture.mmd)） |
| [guides/code-index.md](guides/code-index.md) | 逐文件功能索引、符号清单与接口签名 |
| [guides/install.md](guides/install.md) | 环境依赖、安装方式、配置项与部署验证 |
| [guides/dev-troubleshoot.md](guides/dev-troubleshoot.md) | 认证、传输、任务与平台常见问题的根因与排查 |

## 接口与协议规范（`specs/`）

| 文档 | 说明 |
| --- | --- |
| [specs/baidu-api-reference.md](specs/baidu-api-reference.md) | 百度网盘开放平台官方 API 参考（含实测修正） |
| [specs/cli-json-contract.md](specs/cli-json-contract.md) | `--json-version 2` 逐命令输出字段、错误码与退出码契约 |
| [specs/http-server.md](specs/http-server.md) | 本地 HTTP 服务（FastAPI）端点、鉴权、异步传输与安全边界 |
| [specs/mcp-server.md](specs/mcp-server.md) | MCP Server 工具清单、客户端配置与安全边界 |

## 设计方案与阶段计划（`plans/`）

| 文档 | 说明 |
| --- | --- |
| [plans/phase0-results.md](plans/phase0-results.md) | Phase 0 官方接口调研与 22 项实测结果 |
| [plans/device-code-auth.md](plans/device-code-auth.md) | 设备码授权流程说明 |
| [plans/multi-account-isolation.md](plans/multi-account-isolation.md) | 多账户隔离方案与迁移设计 |
| [plans/external-capabilities.md](plans/external-capabilities.md) | SDK 公开 API、JSON 契约、HTTP 与 MCP 对外能力规划 |
| [plans/p4-task-plan.md](plans/p4-task-plan.md) | 本地批量压缩（7-Zip）设计与取舍 |
| [plans/roadmap.md](plans/roadmap.md) | 后续优化与扩展任务清单 |

> 历史总体架构与 7 阶段计划见仓库根目录 [../ARCHITECTURE.md](../ARCHITECTURE.md)。
