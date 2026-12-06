# 禁止随意修改的核心配置与敏感目录

本文列出项目中具有**安全边界、契约兼容性或防循环导入**约束的配置、文件与运行态目录，修改前必须确认影响范围。

## 1. 禁止提交或泄露的敏感文件与环境变量

以下文件与变量包含应用密钥、用户令牌或压缩密码（已在 [.gitignore](../.gitignore) 中忽略）：

| 对象 | 风险说明 | 约束 |
| --- | --- | --- |
| `.env`、`.env.*`（不含 `.env.example`） | 包含 `BD_APP_KEY`、`BD_APP_SECRET`、`BD_SERVER_TOKEN` 等真实凭据 | **严禁提交到版本库**，严禁在日志/测试输出中打印 |
| `.phase0/`（含 `token.json`） | Phase 0 实测遗留的明文 `access_token` 与 `refresh_token` | **严禁读取、提交或复制到仓库追踪目录** |
| `*.cookie`、`*.key`、`*.pem`、`auth_token*` | 会话与认证材料 | 严禁入库 |
| 环境变量 `BD_7Z_PASSWORD` | 运行时 7-Zip 压缩密码来源 | **严禁写入 `config/default.toml`、`.env.example`、SQLite 任务库或日志** |
| 环境变量 `BD_SERVER_TOKEN` | 本地 HTTP 服务 Bearer 鉴权密钥（至少 16 字符） | 仅保存在本地 `.env` 或进程环境变量中 |

## 2. 本机运行态敏感目录（`%LOCALAPPDATA%\baidu-automation\`）

默认位于 `platformdirs` 用户配置目录下（可通过 `BD_USER_CONFIG_DIR` 覆盖）：

```text
%LOCALAPPDATA%\baidu-automation\
├── active_profile                  # 当前默认账户别名
├── profiles\<alias>\
│   ├── profile.toml                # 账户元数据（uk、百度账号名、绑定时间）— 身份校验权威来源
│   ├── token.dat                   # Windows DPAPI 加密令牌（非 Windows 为 0600 明文）
│   ├── token.lock                  # 令牌刷新跨进程互斥锁
│   ├── tasks.db                    # 账户级 SQLite 任务库（WAL 模式）
│   └── cancel\<task_id>.cancel     # 跨进程取消标记文件
└── logs\<alias>\                   # 独立于 profiles 的日志目录（避免 Windows 文件句柄占用导致无法删改账户）
```

**操作禁令**：
- **禁止**直接手工编辑 `token.dat` 或绕过 `TaskStore` 直接写入 `tasks.db`。
- **禁止**将 `logs/` 迁回 `profiles/<alias>/` 内（否则 Windows 下长期持有的日志句柄会阻塞账户重命名与删除）。
- **禁止**在已登录账户的 `profile.toml` 中随意篡改 `uk`，否则会触发身份一致性校验拦截。

## 3. 禁止随意修改的核心代码与配置项

| 文件 / 配置项 | 关键约束与原因 |
| --- | --- |
| [config/default.toml](../config/default.toml) | **严禁写入任何密钥或个人账户信息**；它是仓库内追踪的非敏感默认配置模板 |
| [pyproject.toml](../pyproject.toml) 中的 `[project.scripts]` 与 `[tool.mypy.overrides]` | `bd` / `baidu-automation` 为公开 CLI 入口；`token_store` 与 `process` 的 `attr-defined` 豁免用于保证 Linux CI 上 `mypy` 通过 |
| [src/baidu_automation/\_\_init\_\_.py](../src/baidu_automation/__init__.py) | `__all__` 定义了唯一承诺稳定的公开 SDK 边界，不可随意删除或破坏现有导出符号签名 |
| [src/baidu_automation/tasks/\_\_init\_\_.py](../src/baidu_automation/tasks/__init__.py) | **禁止在此文件导入 `tasks.manager`**，否则会与 `storage.task_store` 形成包初始化循环导入 |
| [src/baidu_automation/cli/app.py](../src/baidu_automation/cli/app.py) 中的 `serve` 回环限制 | `bd serve` 强制限制仅监听 `127.0.0.1` / `localhost` / `::1`，**禁止放开为 `0.0.0.0`**，避免将本地无 HTTPS 的网盘管理接口暴露到局域网/公网 |
| [\.github/workflows/ci.yml](../.github/workflows/ci.yml) 中的 `BD_AUTO_REFRESH: "false"` | 无人值守 CI 环境禁止自动刷新令牌（`refresh_token` 一次性，刷新后无法回写 GitHub Secret，会导致后续流水线令牌永久失效） |
| `BD_ALLOW_ARBITRARY_PATH` | 控制是否允许访问 `/apps/{BD_APP_NAME}` 之外的网盘路径；对于受目录限制的开放平台应用，必须保持 `false` 以便在本地拦截越界请求 |
