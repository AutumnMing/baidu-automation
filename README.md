# Baidu Automation

[![CI](https://github.com/AutumnMing/baidu-automation/actions/workflows/ci.yml/badge.svg)](https://github.com/AutumnMing/baidu-automation/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AutumnMing/baidu-automation?display_name=tag)](https://github.com/AutumnMing/baidu-automation/releases)
[![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

百度网盘自动化 CLI、Python SDK、本地 HTTP 服务与 MCP 工具集。底层自行实现官方开放平台 HTTP API 客户端，不依赖第三方 SDK，也不通过 `subprocess` 调用任何网盘 CLI。

- **核心特性**：设备码/授权码登录、多账户隔离与切换、三阶段分片上传与秒传、流式 Range 断点续传下载、文件与分享管理、SQLite 任务队列与并发控制、7-Zip 本地批量压缩、统一 `--json-version 2` 输出、HTTP 服务（`bd serve`）与 MCP stdio 服务（`bd mcp`）。
- **相关文档**：[更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md) · [安全政策](SECURITY.md) · [开源协议](LICENSE)

## 开发进度

按 [ARCHITECTURE.md](ARCHITECTURE.md) 的 7 阶段计划推进，当前全部完成：

| 阶段 | 内容 | 状态 | 主要交付 |
| --- | --- | --- | --- |
| Phase 0 | 官方 API 调研与可行性验证 | ✅ 完成 | API 参考文档、22 项真实接口实测 |
| Phase 1 | 项目初始化与基础设施 | ✅ 完成 | 分层配置、日志脱敏、异常体系、pytest |
| Phase 2 | 百度 API 适配层 | ✅ 完成 | HTTP 传输（重试/解析/错误分类）、令牌注入、响应模型 |
| Phase 3 | 认证与基础文件管理 | ✅ 完成 | 设备码/授权码登录、DPAPI 令牌存储、auth/user/files 命令 |
| Phase 4 | 上传模块 | ✅ 完成 | 三阶段分片上传、进度回调、`upload file` / `upload dir` |
| Phase 5 | 下载模块 | ✅ 完成 | 流式下载、Range 断点续传、`download file` / `download dir` |
| Phase 6 | 任务管理与并发控制 | ✅ 完成 | SQLite 任务库、`task` 命令、并发控制、`--json` 输出 |
| 扩展 | 本地批量压缩 | ✅ 完成 | 7-Zip 压缩、可选上传、`compress dir`、`COMPRESS` 任务 |

当前版本 `0.2.0`：419 个单元测试通过、1 个平台相关用例跳过（需真实账号的集成测试默认跳过），覆盖率 88%，`ruff` 与 `mypy` 无告警。
本地压缩的完整设计与取舍见 [docs/plans/p4-task-plan.md](docs/plans/p4-task-plan.md)。
各阶段的任务清单与验收标准见 [ARCHITECTURE.md](ARCHITECTURE.md) 第 7 节。

## 环境要求

- Python 3.13+
- Windows 10/11（已实测）；Linux / macOS（已通过 Linux CI 单元测试，真实账号端到端待实机验证；非 Windows 下令牌与凭据降级为 `0600` 权限明文文件保存，请注意本机文件权限保护）
- 7-Zip（可选，仅 `bd compress dir` 需要；支持 `7z` 在 PATH 或 `BD_SEVENZIP_PATH`）

## 安装

### 方式一：从 GitHub Releases 或源码安装（推荐用户）

1. 前往 [GitHub Releases](https://github.com/AutumnMing/baidu-automation/releases) 下载最新 `.whl` 包安装，或直接通过 Git 安装：

```bash
pip install "git+https://github.com/AutumnMing/baidu-automation.git"
```

如需启用本地 HTTP 服务或 MCP 服务，可追加可选依赖：

```bash
pip install "baidu-automation[server,mcp] @ git+https://github.com/AutumnMing/baidu-automation.git"
```

### 方式二：本地开发安装

```bash
git clone https://github.com/AutumnMing/baidu-automation.git
cd baidu-automation
python -m venv .venv
```

```bash
# Windows
.venv/Scripts/python.exe -m pip install -e ".[dev,server,mcp]"

# Linux / macOS
.venv/bin/python -m pip install -e ".[dev,server,mcp]"
```

## 配置

```bash
cp .env.example .env
```

在 `.env` 中填写：

| 变量 | 说明 |
| --- | --- |
| `BD_APP_KEY` | 控制台应用的 AppKey |
| `BD_APP_SECRET` | 控制台应用的 SecretKey |
| `BD_APP_NAME` | 应用名称，对应网盘目录 `/apps/{名称}` |
| `BD_APP_ID` | 可选，用于下载源接口 |
| `BD_ALLOW_ARBITRARY_PATH` | 可选，是否允许访问应用目录以外的路径，默认 `true` |
| `BD_MAX_CONCURRENCY` | 可选，批量传输并发数，默认 `4` |
| `BD_ACCOUNT` | 可选，默认账户别名；不填时取 `active_profile`，再缺省为 `default` |
| `BD_VERIFY_ACCOUNT` | 可选，是否校验令牌与账户档绑定的账号一致，默认 `true` |
| `BD_DOWNLOAD_ROOT` | 可选，下载根目录；设置后自动追加账户子目录 |
| `BD_SHARE_SAVE_DIR` | 可选，分享转存默认目录；留空落到 `/apps/{名称}`，相对路径锚定应用目录 |
| `BD_USER_CONFIG_DIR` | 可选，配置根目录，默认 `%LOCALAPPDATA%\baidu-automation` |
| `BD_SEVENZIP_PATH` | 可选，7z 可执行文件路径；留空时自动查找 |
| `BD_COMPRESS_FORMAT` | 可选，默认压缩格式 `7z` / `zip`，默认 `7z` |
| `BD_COMPRESS_LEVEL` | 可选，默认压缩级别 0–9，默认 `5` |
| `BD_COMPRESS_VOLUME_SIZE` | 可选，默认分卷大小，例如 `500m`；留空不分卷 |
| `BD_7Z_PASSWORD` | 可选，压缩密码来源；只在运行时读取，不写入配置、任务库或日志 |

配置优先级：命令行参数 > 环境变量 / `.env` > `config/default.toml` > 代码默认值。

```bash
bd config show
```

```bash
bd config check
```

## 作为库使用

其他 Python 项目可以直接依赖本包，不必通过 CLI：

```python
from baidu_automation import Baidu

# 复用本机已登录账户
with Baidu.from_account("work") as bd:
    for entry in bd.files.list_dir("/apps/autobp").entries:
        print(entry.path, entry.size)
```

三种构造方式：

| 构造方式 | 用途 |
| --- | --- |
| `Baidu.from_account(别名)` | 复用本机已登录账户，自动刷新令牌并校验账号一致 |
| `Baidu.from_settings(settings)` | 按指定 `Settings.account` 加载账户 |
| `Baidu.from_token(token, app_name=...)` | 外部注入令牌，不读写本地令牌存储，适用于 CI 与容器 |

公开入口只有 `baidu_automation` 顶层导出的 `Baidu`、数据模型与异常；`adapters/`、`api/`
属于内部实现，随时可能调整。完整符号清单与后续阶段（JSON 契约、HTTP 服务、MCP）
见 [docs/plans/external-capabilities.md](docs/plans/external-capabilities.md)。

## HTTP 服务

需要把能力暴露给非 Python 调用方时，安装可选依赖并启动本地服务：

```bash
.venv/Scripts/python.exe -m pip install -e ".[server]"
```

```bash
bd serve --port 8765
```

服务只监听 `127.0.0.1`，所有业务端点要求 `Authorization: Bearer <BD_SERVER_TOKEN>`。
启动前在 `.env` 中设置 `BD_SERVER_TOKEN`（至少 16 个字符）：

```bash
.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

OpenAPI 文档位于 `http://127.0.0.1:8765/docs`。端点、异步传输模型与安全边界见
[docs/specs/http-server.md](docs/specs/http-server.md)。

## MCP Server

AI Agent 可以通过 MCP 直接调用网盘能力：

```bash
.venv/Scripts/python.exe -m pip install -e ".[mcp]"
```

```bash
bd mcp
```

`bd mcp` 使用 stdio 传输，不监听端口。Claude Code 中添加：

```bash
claude mcp add baidu-automation -- bd mcp
```

工具清单、客户端配置与安全说明见 [docs/specs/mcp-server.md](docs/specs/mcp-server.md)。

## 命令

认证（令牌用 Windows DPAPI 加密后存放于账户目录）：

```bash
bd auth login
```

```bash
bd auth status
```

```bash
bd auth logout
```

### 多账户

每个百度账号保存在独立目录 `profiles/<别名>/` 中，令牌、任务库与日志互不共享。
用 `--account`（或环境变量 `BD_ACCOUNT`）选择账户，不指定时为 `default`：

```bash
bd --account work auth login --code
```

```bash
BD_ACCOUNT=work bd files list
```

`--code` 会加 `force_login=1`，强制在授权页输入账号密码，便于明确指定账号。
登录成功后会把账号 `uk` 写入账户档；后续命令若发现令牌与账户档不符会直接报错，
避免误用其他账号的令牌。

账户管理：

```bash
bd account list
```

```bash
bd account use work
```

```bash
bd account current
```

```bash
bd account rename work job
```

```bash
bd account remove work --purge --yes
```

`bd auth status --remote` 会联网查询当前令牌对应的账号名，并分别探测列表接口与受限接口
的目录范围（例如「列表 全盘；受限接口 仅应用目录」），用来确认授权的是不是目标账号、
当前应用能浏览到哪一层目录。
旧版本的 `token.dat` 与 `tasks.db` 会在首次运行 CLI 时自动迁移到 `profiles/default/`。

账号与容量：

```bash
bd user info
```

```bash
bd user quota
```

文件操作（路径默认锚定应用目录 `/apps/{BD_APP_NAME}`）：

```bash
bd files list
```

递归查看目录（`--dirs-only` 只看文件夹，`--depth` 限制层级，直接子项为 1）：

```bash
bd files list / --recursive --dirs-only --depth 2 --order name --asc
```

```bash
bd files list /我的资源 --recursive --order name --asc --limit 2000
```

递归用 `method=list` 逐目录展开（`listall` 受限，不能用于全盘），目录很多时会发较多请求，
建议配合 `--depth` 使用。

```bash
bd files search 关键词
```

```bash
bd files mkdir /apps/autobp/新目录
```

```bash
bd files rename /apps/autobp/a.txt b.txt
```

```bash
bd files move /apps/autobp/a.txt /apps/autobp/sub
```

```bash
bd files copy /apps/autobp/a.txt /apps/autobp/sub
```

```bash
bd files delete /apps/autobp/a.txt --yes
```

分享管理与转存（支持创建/查看/取消分享，以及解析链接/提取码验证/转存到个人网盘）：

```bash
bd share create /apps/autobp/a.zip --period 7 --pwd ab12
```

```bash
bd share list --page 1 --limit 20
```

```bash
bd share cancel 123456789 --yes
```

```bash
bd share inspect "https://pan.baidu.com/s/1xxx 提取码: ab12"
```

```bash
bd share save "https://pan.baidu.com/s/1xxx 提取码: ab12" --dest share_saved
```

上传（默认落在 `/apps/{BD_APP_NAME}`，可用 `--remote` 指定其他目录）：

```bash
bd upload file D:\data\a.zip
```

```bash
bd upload file D:\data\a.zip --remote /apps/autobp/backup --name b.zip --overwrite
```

```bash
bd upload dir D:\data\photos
```

分片大小按账号身份自动选择（普通 4 MB / 会员 16 MB / 超会 32 MB），单文件分片数上限 1024。

查看远端文件详情（大小、云端 MD5、分片 MD5）：

```bash
bd files info /apps/autobp/a.zip
```

下载（默认流式写入，支持断点续传；已存在同名文件会从断点继续）：

```bash
bd download file /apps/autobp/a.zip --local D:\Downloads
```

```bash
bd download dir /apps/autobp/photos --local D:\photos
```

```bash
bd download file /apps/autobp/a.zip --local D:\Downloads --no-resume
```

本地批量压缩（需要本机 7-Zip；源目录第一层的每个子项各压成一个包）：

```bash
bd compress dir D:\data\photos
```

```bash
bd compress dir D:\data\photos --output D:\data\archives --format 7z --level 9
```

```bash
bd compress dir D:\data\photos --upload --remote /apps/autobp/backup
```

```bash
bd compress dir D:\data\photos --upload --delete-source --yes
```

默认不删除源。`--delete-source` 必须等 `7z t` 校验通过，且（如启用上传）全部分卷上传成功后才删除；
非交互环境必须同时传 `--yes`。密码从 `BD_7Z_PASSWORD` 读取，或加 `--password-prompt` 交互输入，
不会写入任务库或日志。压缩任务以 `COMPRESS` 类型出现在 `bd task list`；压缩任务不支持
`bd task resume`，重新执行命令即可，已存在的压缩包默认跳过。

任务管理（每次上传/下载/压缩都会落一条记录到 SQLite）：

```bash
bd task list
```

```bash
bd task show 3
```

```bash
bd task cancel 3
```

```bash
bd task resume 3
```

进程异常退出后，下次执行传输或 `bd task resume` 会把中断的任务标为 `PAUSED`；
如果任务仍由另一个存活进程持有（例如另一个终端正在跑），则保持原状。
下载任务支持从已下载部分继续；上传任务会重新上传（官方协议不保留上传会话）。

批量传输默认并发 4，可用 `--concurrency` 或配置项 `max_concurrency` 调整：

```bash
bd upload dir D:\data\photos --concurrency 8
```

所有主要命令支持 `--json`，便于脚本处理：

```bash
bd files list /apps/autobp --json
```

```bash
bd task list --json
```

需要稳定的机器可读契约时，加上全局选项 `--json-version 2`。成功输出统一外壳
`{"ok": true, "schema": 2, "data": ...}`，失败时把结构体写到 stderr：

```bash
bd --json-version 2 files list /apps/autobp --json
```

逐命令字段、错误码与退出码见 [docs/specs/cli-json-contract.md](docs/specs/cli-json-contract.md)。

配置与版本：

```bash
bd config show
```

```bash
bd version
```

## 开发

```bash
.venv/Scripts/python.exe -m pytest
```

```bash
.venv/Scripts/python.exe -m pytest --cov=baidu_automation --cov-report=term-missing
```

```bash
.venv/Scripts/python.exe -m ruff check src tests
```

```bash
.venv/Scripts/python.exe -m mypy
```

集成测试会使用真实账号（未登录自动跳过）：

```bash
.venv/Scripts/python.exe -m pytest tests/integration -q -m integration
```

端到端验证会用真实账号把 CLI 全链路跑一遍（认证、上传、下载、续传、文件管理、任务），
结束时自动清理远端与本地测试数据：

```bash
.venv/Scripts/python.exe scripts/e2e_check.py
```

## 持续集成

[.github/workflows/ci.yml](.github/workflows/ci.yml) 定义两个 job：

| job | 触发条件 | 内容 |
| --- | --- | --- |
| `quality` | push / PR | ruff 检查与格式、mypy、单元测试（不含集成标记）、构建 wheel |
| `e2e` | 手动 dispatch 且勾选 `run_e2e` | Windows runner 上设 `BD_RUN_INTEGRATION=1` 跑集成测试（`-rs` 输出跳过原因）与 `scripts/e2e_check.py` |

`e2e` 需要以下 Repository secrets：

| 名称 | 说明 |
| --- | --- |
| `BD_APP_KEY` / `BD_APP_SECRET` / `BD_APP_NAME` / `BD_APP_ID` | 应用凭据 |
| `BD_TOKEN_B64` | 本地令牌明文 JSON 的 base64 |

本地登录后生成 `BD_TOKEN_B64`：

```bash
.venv/Scripts/python.exe -c "import base64,json; from baidu_automation.core.config import Settings; from baidu_automation.storage.token_store import TokenStore; data=TokenStore.default(Settings()).load(); print(base64.b64encode(json.dumps(data.model_dump()).encode()).decode())"
```

该命令会把令牌打印到终端，复制后不要提交或粘贴到公开位置。

令牌有效期 30 天；CI 里通过 `BD_AUTO_REFRESH=false` 禁止自动刷新——`refresh_token` 是一次性的，
在 runner 里刷新后无法回写到 secret，下次运行就会失效。令牌过期后重新执行上面的命令更新 secret。

## 故障排查

| 现象 | 原因与处理 |
| --- | --- |
| 错误: 尚未登录 | 先执行 `bd auth login -a <别名>`；`bd account list` 可查看已有账户 |
| errno 20016 / 20017 | 令牌过期或失效，重新登录 |
| errno 20012 | 触发限流，降低 `--concurrency` 或稍后重试 |
| errno 20013 | 应用没有该接口权限，需在开放平台重新申请 |
| errno -10 | 网盘容量不足 |
| errno 31024 | 应用未开通上传权限 |
| errno 31064 | 上传路径错误，需位于 `/apps/{appname}` 下 |
| errno 31360 | 下载链接过期（dlink 8 小时），重新执行即可 |
| 应用目录不存在 | 首次上传时自动创建；`files list` 会回落到根目录 |
| 令牌文件损坏 | 删除 `%LOCALAPPDATA%\baidu-automation\profiles\<账户>\token.dat`，或执行 `bd account remove <账户>` 后重新登录 |
| 令牌与账户档绑定的账号不一致 | 该账户档上次绑定的是别的百度账号；重新登录目标账户，或确认后加 `--force` 改绑 |
| 任务一直 PAUSED | 上次进程中断，执行 `bd task resume <id>` |
| 旧数据未迁移 | 目标目录已存在同名文件；手工确认后删除其一，再运行 `bd account list` 触发迁移 |
| 远端路径超出应用目录范围 | `allow_arbitrary_path` 为 `false` 时的本地校验；确认要访问其他目录就设为 `true` |
| `bd files list /` 报路径非法 | Git Bash 会把单独的 `/` 转成 Git 安装目录；改用 `bd files list //` 或加 `MSYS_NO_PATHCONV=1` |
| 未找到 7-Zip 可执行文件 | 安装 7-Zip，或设置 `BD_SEVENZIP_PATH` 指向 `7z.exe` |
| 非交互环境使用 `--delete-source` 被拒绝 | 同时传 `--yes`；该操作不可恢复，脚本中请确认源目录 |
| 压缩任务无法 `bd task resume` | 压缩任务不支持恢复；重新执行 `bd compress dir`，已有压缩包会跳过 |
| 分卷上传只成功一部分 | 该子项的源不会删除；在 `bd task list` 查看失败的 `UPLOAD` 任务后重试 |

## 文档

完整文档目录见 [docs/README.md](docs/README.md)：

- **核心参考**：
  - [docs/tech-stack-and-structure.md](docs/tech-stack-and-structure.md)：技术栈、目录结构与四层架构
  - [docs/dev-commands.md](docs/dev-commands.md)：本地构建、运行与测试命令
  - [docs/coding-conventions.md](docs/coding-conventions.md)：核心代码规范、状态管理与 API 调用约定
  - [docs/protected-configs.md](docs/protected-configs.md)：禁止随意修改的核心配置与敏感目录
- **指南与架构（`docs/guides/`）**：
  - [docs/guides/architecture.md](docs/guides/architecture.md)：当前实现架构、依赖图与关键数据流
  - [docs/guides/code-index.md](docs/guides/code-index.md)：逐文件功能索引与符号清单
  - [docs/guides/install.md](docs/guides/install.md)：环境依赖、安装、配置与部署验证
  - [docs/guides/dev-troubleshoot.md](docs/guides/dev-troubleshoot.md)：认证、传输、任务与平台问题的现象、根因与处理
- **接口与协议规范（`docs/specs/`）**：
  - [docs/specs/baidu-api-reference.md](docs/specs/baidu-api-reference.md)：官方 API 参考（含实测修正）
  - [docs/specs/cli-json-contract.md](docs/specs/cli-json-contract.md)：`--json-version 2` 的字段、错误码与退出码
  - [docs/specs/http-server.md](docs/specs/http-server.md)：本地 HTTP 服务的认证、端点与异步传输
  - [docs/specs/mcp-server.md](docs/specs/mcp-server.md)：MCP 工具清单、客户端配置与安全边界
- **设计方案与历史计划（`docs/plans/`）**：
  - [ARCHITECTURE.md](ARCHITECTURE.md)：历史总体架构与 7 阶段计划
  - [docs/plans/phase0-results.md](docs/plans/phase0-results.md)：Phase 0 实测结果
  - [docs/plans/device-code-auth.md](docs/plans/device-code-auth.md)：设备码授权流程
  - [docs/plans/multi-account-isolation.md](docs/plans/multi-account-isolation.md)：多账户隔离方案与实施计划
  - [docs/plans/roadmap.md](docs/plans/roadmap.md)：上传优化、账户增强、边界验证与平台支持的任务清单
  - [docs/plans/external-capabilities.md](docs/plans/external-capabilities.md)：SDK 公开 API、JSON 契约与 HTTP/MCP 阶段规划
  - [docs/plans/p4-task-plan.md](docs/plans/p4-task-plan.md)：本地批量压缩（7-Zip）的设计、风险与验收标准

## 参与贡献与开源协议

- 欢迎提交 Issue 与 Pull Request，贡献前请先阅读 [贡献指南（CONTRIBUTING.md）](CONTRIBUTING.md) 与 [行为准则（CODE_OF_CONDUCT.md）](CODE_OF_CONDUCT.md)。
- 若发现安全漏洞或凭据泄露风险，请勿公开提交 Issue，请按 [安全政策（SECURITY.md）](SECURITY.md) 私密报告。
- 版本变更历史见 [更新日志（CHANGELOG.md）](CHANGELOG.md)。
- 本项目基于 [MIT License](LICENSE) 开源。
