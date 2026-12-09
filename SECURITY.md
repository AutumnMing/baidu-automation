# 安全政策（Security Policy）

## 支持的版本

目前仅针对最新主分支与最新发布版本提供安全修复：

| 版本 | 支持状态 |
| --- | --- |
| `0.2.x` | ✅ 支持 |
| `< 0.2.0` | ❌ 不再维护 |

## 报告安全漏洞

**请勿在公开的 GitHub Issue 或 Pull Request 中披露安全漏洞或敏感凭据细节。**

如果您发现了安全漏洞（例如凭据/令牌泄露路径、路径穿越、命令注入、HTTP/MCP 服务越权等），请通过以下方式私密报告：

- **GitHub Security Advisories（推荐）**：前往本仓库的 **Security -> Advisories -> Report a vulnerability** 页面提交私密报告：  
  <https://github.com/AutumnMing/baidu-automation/security/advisories/new>

报告中建议包含：

1. 漏洞类型与受影响模块/文件路径
2. 复现步骤或最小 PoC（请先移除您个人的 `BD_APP_KEY`、`BD_APP_SECRET`、`access_token`、`refresh_token` 等真实凭据）
3. 潜在影响范围及修复建议（如有）

维护者将在收到报告后尽快确认并评估修复节奏，修复发布前会尽量与报告者保持沟通。

## 使用者安全注意事项

- **严禁提交敏感文件**：`.env`、本地 `token.dat` / `credentials.dat`、`.phase0/` 以及任何包含 `access_token` / `refresh_token` / `BD_APP_SECRET` 的日志或截图均不应提交到代码库或粘贴到 Issue 中。
- **非 Windows 平台令牌保护**：Windows 下令牌默认使用 DPAPI 加密存储；Linux / macOS 下会降级为 `0600` 权限明文存储，请确保运行账户与本机文件权限隔离。
- **HTTP / MCP 服务**：本地 HTTP 服务默认仅建议绑定 `127.0.0.1` 并配置 Bearer Token；切勿在无鉴权或无 TLS 保护的情况下暴露到公网。
