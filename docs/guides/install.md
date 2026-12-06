# 安装与部署

> 适用于 `baidu-automation` 0.2.0。命令以 Windows PowerShell / Git Bash 为例，其他 shell 请按等价语法调整。

## 1. 环境要求

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10/11（主要支持）；Linux / macOS 未验证 |
| Python | 3.13 及以上 |
| 网络 | 可访问 `openapi.baidu.com`、`pan.baidu.com`、`d.pcs.baidu.com` |
| 百度账号 | 已完成开放平台应用创建，取得 AppKey / SecretKey |
| 7-Zip | 可选，仅 `bd compress dir` 需要；需可执行 `7z` / `7zz` |

Windows 依赖系统 DPAPI 加密令牌；其他平台会降级为 0600 权限的明文文件，安全性与验证程度均较低。

## 2. 安装

### 2.1 创建虚拟环境

```bash
python -m venv .venv
```

Windows 激活（PowerShell）：

```powershell
.\.venv\Scripts\Activate.ps1
```

后续命令统一使用 `.venv/Scripts/python.exe` 也可以，不依赖激活。

### 2.2 安装方式

| 场景 | 命令 |
| --- | --- |
| 仅运行 CLI（从源码） | `.venv/Scripts/python.exe -m pip install -e .` |
| 开发与测试 | `.venv/Scripts/python.exe -m pip install -e ".[dev]"` |
| 需要 HTTP 服务 | `.venv/Scripts/python.exe -m pip install -e ".[server]"` |
| 需要 MCP Server | `.venv/Scripts/python.exe -m pip install -e ".[mcp]"` |
| 全部可选能力 | `.venv/Scripts/python.exe -m pip install -e ".[dev,server,mcp]"` |

安装后生成两个等价的控制台入口：`bd` 与 `baidu-automation`。

### 2.3 从 wheel 安装

```bash
python -m pip wheel . --no-deps -w dist
```

```bash
python -m pip install dist/baidu_automation-0.2.0-py3-none-any.whl
```

安装到非源码环境时，`config/default.toml` 不存在，配置回落到代码内默认值；仍可通过环境变量或 `.env` 覆盖。

## 3. 配置

### 3.1 创建 `.env`

```bash
cp .env.example .env
```

编辑 `.env`，至少填写：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `BD_APP_KEY` | 是 | 开放平台应用的 AppKey |
| `BD_APP_SECRET` | 是 | 开放平台应用的 SecretKey |
| `BD_APP_NAME` | 是 | 应用名称，对应网盘目录 `/apps/{名称}` |
| `BD_APP_ID` | 否 | 应用 ID，仅用于 `method=download` 源接口探测 |

### 3.2 可选配置

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `BD_LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |
| `BD_REQUEST_TIMEOUT` | `30.0` | 单次 HTTP 请求超时（秒） |
| `BD_RETRY_ATTEMPTS` | `3` | 网络类失败重试次数 |
| `BD_MAX_CONCURRENCY` | `4` | 批量传输并发上限 |
| `BD_AUTO_REFRESH` | `true` | 令牌临近过期是否自动刷新；CI 建议 `false` |
| `BD_ALLOW_ARBITRARY_PATH` | `true` | 是否允许访问应用目录之外的路径 |
| `BD_ACCOUNT` | 空 | 默认账户别名；空时取 `active_profile`，再回落 `default` |
| `BD_VERIFY_ACCOUNT` | `true` | 是否校验令牌归属与账户档绑定一致 |
| `BD_DOWNLOAD_ROOT` | 空 | 下载根目录；设置后自动追加账户子目录 |
| `BD_USER_CONFIG_DIR` | `%LOCALAPPDATA%\baidu-automation` | 配置根目录 |
| `BD_SEVENZIP_PATH` | 空 | 7z 可执行文件路径；留空时查找 PATH 与常见安装目录 |
| `BD_COMPRESS_FORMAT` | `7z` | 默认压缩格式：`7z` / `zip` |
| `BD_COMPRESS_LEVEL` | `5` | 默认压缩级别 0–9 |
| `BD_COMPRESS_VOLUME_SIZE` | 空 | 默认分卷大小，例如 `500m`；留空不分卷 |
| `BD_7Z_PASSWORD` | 空 | 压缩密码来源；运行时读取，不写入配置、任务库或日志 |
| `BD_SERVER_TOKEN` | 空 | HTTP 服务访问令牌，至少 16 个字符 |
| `BD_SERVER_HOST` | `127.0.0.1` | HTTP 监听地址，只允许回环地址 |
| `BD_SERVER_PORT` | `8765` | HTTP 监听端口 |

### 3.3 配置优先级

```text
命令行参数 > 环境变量 / .env > config/default.toml > 代码内默认值
```

凭据只从环境变量 / `.env` 读取，`config/default.toml` 不应写入任何密钥。

## 4. 首次登录

### 4.1 设备码模式（默认）

```bash
bd auth login
```

按提示在浏览器完成授权。该方式会沿用浏览器当前登录的百度账号。

### 4.2 授权码模式（多账号推荐）

```bash
bd auth login --code
```

授权页会强制输入账号密码，便于明确指定授权账号。

### 4.3 校验

```bash
bd config check
```

```bash
bd auth status --remote
```

```bash
bd user info
```

`auth status --remote` 会联网确认账号名，并分别探测列表接口与受限接口的目录范围。

## 5. 验证安装

### 5.1 基础命令

```bash
bd version
```

```bash
bd config show
```

### 5.2 开发质量门禁

```bash
.venv/Scripts/python.exe -m pytest
```

```bash
.venv/Scripts/python.exe -m pytest --cov=baidu_automation --cov-report=term-missing
```

```bash
.venv/Scripts/python.exe -m ruff check src tests scripts
```

```bash
.venv/Scripts/python.exe -m mypy
```

### 5.3 真实账号验证（可选）

```bash
.venv/Scripts/python.exe -m pytest tests/integration -q -m integration
```

```bash
.venv/Scripts/python.exe scripts/e2e_check.py
```

集成测试在未登录时自动跳过；`e2e_check.py` 会执行认证、上传、下载、续传、文件管理与任务全链路，并在结束时清理测试数据。

## 6. 可选组件

### 6.1 HTTP 服务

生成访问令牌并写入 `.env`：

```bash
.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

```bash
bd serve --port 8765
```

OpenAPI 文档：`http://127.0.0.1:8765/docs`。服务只监听回环地址，端点与异步传输说明见 [http-server.md](../specs/http-server.md)。

### 6.2 MCP Server

```bash
bd mcp
```

使用 stdio 传输，不监听端口。以 Claude Code 为例：

```bash
claude mcp add baidu-automation -- bd mcp
```

工具清单与客户端配置见 [mcp-server.md](../specs/mcp-server.md)。

### 6.3 本地批量压缩

安装 7-Zip 并确认 `7z` 在 PATH 中，或设置 `BD_SEVENZIP_PATH`：

```powershell
& "C:\Program Files\7-Zip\7z.exe" i
```

```bash
bd compress dir D:\data\photos
```

需要压缩后上传时加 `--upload --remote /apps/{应用名}/backup`；需要删除源时加
`--delete-source --yes`，仅在 `7z t` 校验通过且全部分卷上传成功后才会删除。
完整选项见 [README.md](../../README.md) 与 [p4-task-plan.md](../plans/p4-task-plan.md)。

## 7. 数据目录

默认根目录：`%LOCALAPPDATA%\baidu-automation`（可用 `BD_USER_CONFIG_DIR` 覆盖）。

```text
baidu-automation\
├── active_profile
├── profiles\<账户>\
│   ├── profile.toml
│   ├── token.dat          # DPAPI 加密
│   ├── token.lock
│   └── tasks.db           # SQLite WAL
└── logs\<账户>\
```

卸载前如需保留登录态与任务记录，请先备份该目录。令牌与 DPAPI 绑定到「同一用户 + 同一机器」，换机后需重新登录。

## 8. 升级与卸载

升级：

```bash
.venv/Scripts/python.exe -m pip install -e . --upgrade
```

旧版根目录下的 `token.dat` / `tasks.db*` 会在首次运行 CLI 时自动迁移到 `profiles/default/`，迁移幂等且不覆盖已有文件。

卸载：

```bash
.venv/Scripts/python.exe -m pip uninstall baidu-automation
```

卸载不会删除 `%LOCALAPPDATA%\baidu-automation`；需要彻底清理时手动删除该目录。

## 9. 常见安装问题

| 现象 | 处理 |
| --- | --- |
| `python` 版本低于 3.13 | 安装 Python 3.13+ 并重建虚拟环境 |
| `bd: command not found` | 使用 `.venv/Scripts/bd.exe`，或重新安装并确认 `Scripts` 在 `PATH` 中 |
| `bd serve` 导入 FastAPI 失败 | 安装 `.[server]` extra |
| `bd mcp` 导入 MCP SDK 失败 | 安装 `.[mcp]` extra |
| 未配置应用凭据 | 在 `.env` 中填写 `BD_APP_KEY` / `BD_APP_SECRET` |
| `BD_SERVER_TOKEN` 过短 | 至少 16 个字符，重新生成 |
| Git Bash 下 `/` 被转换 | 使用 `//` 或设置 `MSYS_NO_PATHCONV=1` |
| 未找到 7-Zip | 安装 7-Zip，或设置 `BD_SEVENZIP_PATH` |
| 令牌无法解密 | 换机 / 换用户后重新 `bd auth login` |

更多运行期问题见 [dev_troubleshoot.md](dev-troubleshoot.md) 与 [README.md](../../README.md) 的「故障排查」。
