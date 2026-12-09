# 更新日志（Changelog）

本文件记录 **Baidu Automation** 的主要版本变更，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added
- 补充开源基础设施：`LICENSE`（MIT）、`CONTRIBUTING.md`、`SECURITY.md`、`CODE_OF_CONDUCT.md`、GitHub Issue/PR 模板及 `v*` tag 自动发布工作流。
- 完善 `pyproject.toml` 项目元数据与 `README.md` 安装说明及状态徽章。

## [0.2.0] - 2026-12-09

### Added
- **公开 SDK 与服务化能力**：提供 `Baidu` 顶层 SDK 门面（`from_account` / `from_settings` / `from_token`）、本地 HTTP 服务（`bd serve`）及 MCP stdio 服务（`bd mcp`）。
- **统一 JSON 输出契约**：支持 `--json-version 2` 结构化输出、统一错误码与退出码。
- **多账户与多应用隔离**：支持多账户别名管理、交互式账户切换、跨账户任务列表与容量汇总、按账户隔离凭据与令牌存储。
- **网盘分享与权限探测**：支持分享链接创建、解析、提取码验证、转存及 `BD_SHARE_SAVE_DIR` 配置，集成应用目录路径权限探测与回退。
- **上传与下载增强**：
  - 接入小文件单步上传分流、秒传校验、节点容灾、分片断点续传、上传取消与远端同文件跳过。
  - 增强流式下载与 Range 分片断点续传、服务端/MCP 进度回传。
- **本地批量压缩**：支持调用 7-Zip 对目录进行批量压缩（`bd compress dir`、`COMPRESS` 任务），支持可选自动上传与删除源文件保护。
- **CI 与跨平台支持**：接入 GitHub Actions（`ruff` / `mypy` / `pytest` / wheel 构建及可选真实账号 E2E 工作流），完善非 Windows 平台降级说明与集成测试开关。

### Fixed
- 修复并发上传异常类型注解、任务恢复测试与 `dlink` 下载参数覆盖等边界问题。
- 修复静态类型检查告警并统一全库代码格式。

## [0.1.0] - 2026-11-15

### Added
- 完成官方开放平台 API 调研与 22 项真实接口实测。
- 实现基础设施与核心适配器：分层配置、日志脱敏、异常体系、HTTP 传输与重试、令牌注入与响应模型。
- 实现认证与基础文件管理：设备码/授权码登录、DPAPI 令牌存储、`auth` / `user` / `files` CLI 命令。
- 实现三阶段分片上传、流式断点续传下载与 SQLite 持久化任务管理。
