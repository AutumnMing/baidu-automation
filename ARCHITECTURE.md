# Baidu Automation：项目架构与开发计划

> 项目类型：独立 Python CLI 项目\
> 运行环境：Windows 10/11\
> Python 版本：3.13+\
> 核心接入方式：自行实现百度网盘官方开放平台 HTTP API 客户端\
> 工程约定：沿用现有 `pikpak_automation` 项目的目录组织和分层职责\
> 当前实现架构与文档索引：见 [docs/README.md](docs/README.md) 与 [docs/guides/architecture.md](docs/guides/architecture.md)（本文保留项目初始设计、技术选型背景与 7 阶段实施计划）\
> 调研文档：[docs/specs/baidu-api-reference.md](docs/specs/baidu-api-reference.md)（官方 API 参考）、[docs/plans/device-code-auth.md](docs/plans/device-code-auth.md)（设备码授权流程）

------------------------------------------------------------------------

## 1. 项目目标与设计原则

Baidu Automation 是一个独立项目，与 PikPak Automation
并行开发、独立安装、独立配置和独立运行。

两个项目统一工程组织方式，但底层接入方式不同：

| 维度 | PikPak Automation | Baidu Automation |
| --- | --- | --- |
| 底层接入 | Python `subprocess` 调用官方 PikPak CLI | Python HTTP 客户端调用百度网盘官方开放平台 API |
| 核心客户端 | `PikPakClient` | `BaiduClient` |
| 命令执行 | 官方 CLI 命令及输出解析 | 自行实现 HTTP 请求、响应解析和 API 业务封装 |
| 认证 | 通过官方 CLI 管理 | 按开放平台支持的 OAuth 授权流程实现 |
| 文件传输 | 调用官方 CLI | 按当前官方 API 协议实现上传和下载 |
| 任务管理 | `tasks/` | `tasks/` |
| 本地持久化 | `storage/` | `storage/` |

### 1.1 核心原则

1. 不通过 `subprocess` 调用百度网盘第三方或官方 CLI。
2. 不将第三方网盘 SDK 作为核心执行引擎。
3. HTTP 通信可以使用 `httpx`，但 API
    参数、业务逻辑、错误处理和传输流程由本项目实现。
4. 以百度网盘当前正式开放平台文档和实际授权结果为准，不直接照搬历史 PCS
    接口或其他网盘协议。
5. 先验证应用资格、权限范围和核心接口，再进入完整业务开发。
6. 两个项目保持相同的顶层目录和职责划分，不强行共享网盘专属代码。

### 1.2 目标功能

- 账号授权、认证状态查询和退出登录。
- 用户信息和网盘容量查询。
- 文件列表、文件详情和搜索。
- 文件及目录管理。
- 本地文件上传、目录上传。
- 网盘文件下载、目录下载。
- 上传下载进度、失败处理和任务管理。
- 在官方接口能力允许的前提下，支持断点续传和并发传输。

> 重要边界：开放平台的应用权限、资源访问范围、应用目录限制、上传下载能力、文件大小和调用频率，均需在
> Phase 0 中核实。不能假定申请应用后即可访问个人网盘的全部资源。
>
> **Phase 0 实测结论（2026-11-15）**：默认目录是 `/apps/{appname}`，2026-06-03
> 之后创建的应用在下载、递归列表、文件管理、预上传、元信息查询和移动接口上只能访问该目录；用户可通过「快速授权」追加授权目录。
> 本项目当前应用的 `list`/`search` 可访问全盘，但 2026-11-21 复核发现其
> `listall`/`meta` 等受限接口仍只允许应用目录（`20020`）。因此 CLI
> 默认以应用目录为锚点，同时保留一个配置开关以放开任意路径；递归查看改用逐目录
> `list`，不依赖受限的 `listall`。详见 [docs/specs/baidu-api-reference.md](docs/specs/baidu-api-reference.md) 第 1、9 节与 [docs/plans/phase0-results.md](docs/plans/phase0-results.md)。

------------------------------------------------------------------------

## 2. 项目基本信息与技术选型

| 项目属性 | 设计 |
| --- | --- |
| 项目名称 | `Baidu-automation` |
| Python 包名 | `Baidu_automation` |
| Python | 3.13+ |
| 操作系统 | Windows 10/11 优先 |
| CLI 框架 | Typer |
| 终端展示 | Rich |
| HTTP 客户端 | HTTPX |
| 数据模型与校验 | Pydantic |
| 本地任务数据库 | SQLite |
| 测试框架 | pytest |
| Mock 测试 | pytest-mock（可选） |
| 重试机制 | tenacity（按需要引入） |
| 配置目录定位 | platformdirs |
| 凭据存储 | Windows Credential Manager / DPAPI；开发阶段可使用受保护的本地方案 |

第一阶段不引入 FastAPI、Redis、Celery、Docker
等服务端或分布式组件，保持本地 CLI 工具的简单性。

------------------------------------------------------------------------

## 3. 完整项目目录结构

目录结构沿用 PikPak Automation
的七个核心目录：`adapters/`、`api/`、`cli/`、`core/`、`services/`、`storage/`、`tasks/`。

``` text
baidu-automation/
│
├── pyproject.toml
├── README.md
├── .env.example
├── .gitignore
├── .gitattributes
│
├── config/
│   └── default.toml
│
├── scripts/
│   ├── phase0_probe.py           # Phase 0 实测脚本, 不属于产品代码
│   └── e2e_check.py              # CLI 全链路端到端验证脚本
│
├── src/
│   └── baidu_automation/
│       │
│       ├── __init__.py
│       ├── __main__.py
│       ├── sdk.py                 # 公开门面 Baidu
│       ├── runtime.py             # 客户端与任务管理器装配
│       ├── mcp_server.py          # 可选: MCP stdio 服务
│       │
│       ├── adapters/
│       │   ├── baidu/
│       │   │   ├── __init__.py
│       │   │   ├── client.py
│       │   │   ├── transport.py
│       │   │   ├── auth.py
│       │   │   ├── models.py
│       │   │   ├── upload.py
│       │   │   ├── download.py
│       │   │   └── progress.py
│       │   └── sevenzip/         # 本地 7-Zip 压缩执行与校验
│       │       ├── __init__.py
│       │       └── runner.py
│       │
│       ├── api/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── auth.py
│       │   ├── user.py
│       │   ├── files.py
│       │   └── transfer.py
│       │
│       ├── cli/
│       │   ├── __init__.py
│       │   ├── app.py
│       │   ├── deps.py
│       │   ├── output.py
│       │   ├── auth.py
│       │   ├── account.py
│       │   ├── user.py
│       │   ├── files.py
│       │   ├── upload.py
│       │   ├── download.py
│       │   ├── compress.py
│       │   └── task.py
│       │
│       ├── core/
│       │   ├── __init__.py
│       │   ├── config.py
│       │   ├── exceptions.py
│       │   ├── logging.py
│       │   ├── constants.py
│       │   ├── lock.py
│       │   ├── process.py
│       │   └── enums.py
│       │
│       ├── services/
│       │   ├── __init__.py
│       │   ├── auth_service.py
│       │   ├── user_service.py
│       │   ├── file_service.py
│       │   ├── upload_service.py
│       │   ├── download_service.py
│       │   ├── compress_service.py
│       │   ├── compress_pipeline.py
│       │   └── batch_service.py    # 带任务记录的批量传输编排
│       │
│       ├── storage/
│       │   ├── __init__.py
│       │   ├── token_store.py
│       │   ├── task_store.py
│       │   ├── profile_store.py
│       │   └── migrator.py
│       │
│       ├── tasks/
│       │   ├── __init__.py
│       │   ├── models.py
│       │   ├── manager.py
│       │   └── states.py
│       │
│       └── server/                # 可选: 本地 HTTP 服务
│           ├── __init__.py
│           ├── app.py
│           ├── auth.py
│           ├── deps.py
│           ├── executor.py
│           ├── models.py
│           └── routes.py
│
└── tests/
    ├── __init__.py
    ├── unit/
    │   ├── adapters/             # 传输、客户端、上传、下载
    │   ├── api/                  # OAuth、用户、文件、下载接口
    │   ├── services/             # 认证、上传、下载、文件
    │   ├── storage/              # 令牌与任务库
    │   ├── tasks/                # 状态机与管理器
    │   └── cli/                  # 各命令组
    └── integration/
        └── test_end_to_end.py
```

------------------------------------------------------------------------

## 4. 文件夹与文件职责

### 4.1 `adapters/baidu/`：百度网盘底层适配层

负责对接百度网盘官方 HTTP API，并封装认证、传输协议和底层客户端能力。

| 文件 | 职责 |
| --- | --- |
| `__init__.py` | 暴露适配层公共类 |
| `client.py` | 百度网盘客户端入口；组装传输层、认证状态与各 API 封装 |
| `transport.py` | HTTP 会话、重试退避、统一响应解析与错误分类 |
| `auth.py` | OAuth 授权辅助流程、Token 注入、刷新协作等底层认证适配 |
| `models.py` | 百度 API 原始请求与响应模型，或适配层内部数据模型 |
| `upload.py` | 上传协议执行：预创建、上传域名获取、分片上传、完成提交、单步上传 |
| `download.py` | 下载信息获取、dlink 时效管理与重新取链、流式传输、302 跳转与 Range 处理 |
| `progress.py` | 上传下载进度事件、进度数据及回调协议 |

建议 `client.py` 提供统一入口，例如：

``` python
client = BaiduClient(settings, access_token=token)
client.user.uinfo()          # api/user.py
client.files.list_dir("/apps/autobp")   # api/files.py
client.close()
```

`BaiduClient` 暴露 `auth`、`transport`、`user`、`files` 四个属性；
上传与下载适配器在 Phase 4 / Phase 5 接入后追加 `upload`、`download`。

`client.py` 负责组装和协调，不应堆积所有接口请求或业务流程。

### 4.2 `api/`：官方 API 接口封装层

负责将官方接口封装为明确的 Python
方法。每个方法应依据已核实的官方文档实现请求方法、endpoint、参数、响应和错误码处理。

| 文件 | 职责 |
| --- | --- |
| `base.py` | `BaseAPI`：统一注入认证参数，供各接口封装复用 |
| `auth.py` | 授权码交换、Token 刷新等官方认证接口（以实际授权方案为准） |
| `user.py` | 用户信息、账号信息、容量查询 |
| `files.py` | 文件列表、搜索、详情、删除、移动、复制、重命名、目录创建等 |
| `transfer.py` | 上传预创建、上传域名获取、分片提交、文件创建、下载信息获取等传输接口 |

示意：

``` python
class FileAPI:
    def list_files(self, path: str):
        ...

    def get_file_info(self, fsids: list[int]):
        ...

    def search(self, keyword: str):
        ...

    def create_directory(self, path: str):
        ...

    def delete(self, paths: list[str]):
        ...
```

> 当前进度：`FilesAPI` 已实现 `list_dir` 与 `meta`，其余方法在 Phase 3 补齐。

职责边界：

- `api/` 负责具体官方接口的请求和响应封装。
- `adapters/baidu/` 负责底层 HTTP、认证协作和上传下载协议适配。
- `services/` 负责完整业务流程。
- CLI 不直接调用 API。

### 4.3 `cli/`：命令行交互层

负责接收用户命令、解析参数、调用 Service 并展示结果。

| 文件 | 职责 |
| --- | --- |
| `app.py` | Typer 主程序、命令组注册、全局选项、异常转退出码 |
| `deps.py` | 命令依赖转发：装配逻辑来自 `runtime`，输出来自 `output` |
| `output.py` | JSON 输出状态、schema 外壳与结构化错误体 |
| `auth.py` | 登录、状态查询、退出登录 |
| `user.py` | 用户信息和容量查询命令 |
| `files.py` | 文件列表、搜索和文件管理命令 |
| `upload.py` | 文件上传、目录上传命令及参数 |
| `download.py` | 文件下载、目录下载命令及参数 |
| `task.py` | 任务查询、取消、恢复等命令 |

命令形式示例：

``` powershell
Baidu auth login
Baidu auth status
Baidu user info
Baidu files list                      # 默认列出应用根目录 /apps/{appname}
Baidu upload file "D:\test.zip" --remote "/Backup"
Baidu download file "/Backup/test.zip" --local "D:\Downloads"
Baidu task list
```

**路径语义：** CLI 的 `--remote` 接受网盘绝对路径，是否强制限制在应用目录内由
`allow_arbitrary_path` 决定，并统一由 `Settings.assert_path_allowed()` 在 services 层校验：

- `true`（默认）：允许任意绝对路径。本项目应用实测可读根目录，因此默认放开；
- `false`：只允许 `/apps/{appname}` 及其子目录，越界在本地就被拦住，不必等接口报 `20020`。
  换用受目录限制的应用（2026-06-03 之后创建）时应设为 `false`。

若后续启用「快速授权」，再以 `authorized_paths` 为白名单做本地越界校验。

具体命令参数应在对应功能和 API 能力确定后再冻结。CLI 不负责 HTTP
请求和传输协议细节。

### 4.4 `core/`：核心基础模块

| 文件 | 职责 |
| --- | --- |
| `config.py` | 配置对象、配置加载、默认值和配置校验 |
| `exceptions.py` | 统一异常基类及认证、API、上传、下载等异常 |
| `logging.py` | 日志初始化、格式、级别和敏感信息过滤 |
| `constants.py` | 常量、默认值和固定配置键 |
| `enums.py` | 文件类型、任务类型和通用枚举 |

建议建立统一异常体系，例如：

``` python
class BaiduError(Exception):
    pass


class AuthenticationError(BaiduError):
    pass


class APIError(BaiduError):
    pass


class UploadError(BaiduError):
    pass


class DownloadError(BaiduError):
    pass
```

异常应携带可诊断信息，但不得在异常消息或日志中泄露 Access Token、Refresh
Token、Client Secret 等敏感值。

### 4.5 `services/`：业务服务层

负责组织完整业务流程，是 CLI 与底层适配之间的业务桥梁。

| 文件 | 职责 |
| --- | --- |
| `auth_service.py` | 登录流程、认证状态、退出登录和授权状态检查 |
| `user_service.py` | 用户信息和容量查询 |
| `file_service.py` | 文件查询、目录操作和文件管理 |
| `upload_service.py` | 上传任务创建、执行编排、结果处理 |
| `download_service.py` | 下载任务创建、执行编排、结果处理 |
| `batch_service.py` | 带任务记录的批量传输: 任务创建、并发调度与失败汇总 |

示意：

``` python
class UploadService:
    def upload_file(self, local_path: str, remote_path: str):
        # 1. 检查本地文件
        # 2. 检查远程目标及权限
        # 3. 创建任务记录
        # 4. 调用上传适配器
        # 5. 更新任务状态
        # 6. 返回上传结果
        ...
```

Service 不应直接拼接 HTTP 请求，也不应承担终端 UI 展示逻辑。

### 4.6 `storage/`：本地持久化层

| 文件 | 职责 |
| --- | --- |
| `token_store.py` | 令牌加密落盘：Windows 用 DPAPI，其他平台降级为 0600 文件 |
| `task_store.py` | 上传下载任务记录的持久化查询和更新 |
| `profile_store.py` | 账户档元数据(`profile.toml`)的读写、身份绑定、枚举与生命周期 |
| `migrator.py` | 旧版本根目录数据到 `profiles/default/` 的幂等迁移 |

建议：

- 多账户：每个账户一个配置档目录 `profiles/<别名>/`，内含
    `token.dat`、`tasks.db`、`profile.toml` 与 `token.lock`；日志单独放在
    `logs/<别名>/bd.log`，避免日志句柄阻塞账户目录的重命名与删除。
    账户由全局选项 `--account` 或环境变量 `BD_ACCOUNT` 选择，缺省为 `default`。
- Token：已实现 Windows DPAPI(`CryptProtectData`) 加密落盘，文件位于
    `%LOCALAPPDATA%\baidu-automation\profiles\<账户>\token.dat`；非 Windows 平台降级为 0600 明文并提示风险。
- 配置：使用 TOML + 环境变量，无需额外的本地配置库。
- 任务：使用 SQLite，每个账户一份独立任务库。
- 不将 Token 或 Client Secret 明文写入普通配置文件或 Git 仓库。

### 4.7 `tasks/`：任务管理层

负责上传下载任务生命周期，不直接发送 HTTP 请求。

| 文件 | 职责 |
| --- | --- |
| `models.py` | 任务数据模型、任务标识、源和目标信息、进度及错误信息 |
| `manager.py` | 任务创建、执行协调、查询、取消和恢复调度 |
| `states.py` | 任务状态定义、合法状态转换规则 |

建议初始状态：

``` text
PENDING
   |
   v
RUNNING
   |
   +----> PAUSED
   |
   +----> COMPLETED
   |
   +----> FAILED
   |
   +----> CANCELLED
```

暂停和恢复属于本地任务控制能力。能否恢复远端上传会话或下载字节位置，必须根据百度官方接口是否支持及实际验证结果决定。

### 4.8 `server/`：可选 HTTP 服务

仅安装 `[server]` extra 后可用，主包不导入 FastAPI。默认只监听回环地址，用
`BD_SERVER_TOKEN` 做 Bearer 鉴权，多账户通过 `X-BD-Account` 请求头选择。

| 文件 | 职责 |
| --- | --- |
| `app.py` | FastAPI 应用工厂与异常到 HTTP 状态码的映射 |
| `auth.py` | Bearer 访问令牌校验 |
| `deps.py` | 请求级 `Baidu` 与 `TaskManager` 依赖 |
| `executor.py` | 创建任务记录并在线程池执行传输 |
| `models.py` | 请求与响应模型 |
| `routes.py` | 端点定义 |

### 4.9 `mcp_server.py`：可选 MCP 入口

仅安装 `[mcp]` extra 后可用，以 stdio 传输把 `Baidu` 的常用能力注册为 MCP 工具。
工具层不做业务编排；删除等破坏性工具要求显式 `confirm=true`。

### 4.10 `tests/`：测试体系

| 目录 | 职责 |
| --- | --- |
| `unit/` | 单元测试；通过 Mock 隔离 HTTP、凭据和文件系统 |
| `integration/` | 使用真实授权账号验证官方 API 集成 |
| `fixtures/` | API 响应样例、测试文件和 pytest fixtures |

测试分为三类：

1. 不需要真实百度账号的单元测试。
2. 使用真实授权账号的 API 集成测试。
3. 使用真实文件进行的上传、下载端到端测试。

真实账号测试应使用专门测试目录和可控测试文件，避免误删或覆盖用户数据。

------------------------------------------------------------------------

## 5. 模块调用关系与依赖边界

总体调用链：

``` text
CLI
 |
 v
Services
 |
 +-------------------+
 |                   |
 v                   v
Tasks              Adapters / API
 |                   |
 v                   v
Storage            Baidu Open Platform
```

`core/` 为其他模块提供配置、异常、日志、常量和枚举等基础能力。

### 5.1 依赖规则

1. `cli/` 与 `sdk.py` 调用 `services/`，不直接调用 `api/`；客户端装配统一走 `runtime.py`。
2. `services/` 编排业务，调用适配层并使用任务管理能力。
3. `adapters/baidu/` 负责底层通信、认证协作和传输协议。
4. `api/` 封装具体官方 HTTP API，不负责 CLI 或业务流程。
5. `tasks/` 管理任务生命周期，不直接请求百度接口。
6. `storage/` 负责持久化，不负责业务决策。
7. `core/` 不依赖具体业务模块，避免循环依赖。
8. `sdk.py` 是对外公开门面，只导出稳定符号；`runtime.py` 只负责对象装配，不承载业务流程。
9. `server/` 是可选层，只调用 `sdk` / `services`，不直接访问 `adapters` 或 `api`；主包不导入它。
10. `mcp_server.py` 同样是可选入口，只封装 `sdk`；主包不导入 MCP SDK。

### 5.2 一次上传的调用示意

``` text
用户执行 upload 命令
        |
        v
cli/upload.py
        |
        v
services/upload_service.py
        |
        +---- 检查本地文件和远端目标
        |
        +---- tasks/manager.py 创建任务
        |
        v
adapters/baidu/upload.py
        |
        +---- api/transfer.py 预创建（拿到 uploadid 与待传分片号）
        |
        +---- api/transfer.py 获取上传域名（upload host 不写死）
        |
        +---- 执行分片上传（仅上传 block_list 指定的分片）
        |
        +---- api/transfer.py 完成提交
        |
        v
storage/task_store.py 更新任务
        |
        v
CLI 展示结果
```

------------------------------------------------------------------------

## 6. CLI 命令规划

建议命令风格为：

``` text
Baidu <模块> <操作> [参数]
```

| 命令 | 功能 | 初始优先级 |
| --- | --- | --- |
| `auth login` | 用户授权登录 | P0 |
| `auth status` | 查看认证状态 | P0 |
| `auth logout` | 退出登录 | P0 |
| `account list` | 列出账户与令牌状态 | P0 |
| `account current` | 查看当前生效账户 | P0 |
| `account use` | 设置默认账户 | P1 |
| `account rename` | 重命名账户 | P1 |
| `account remove` | 注销/删除账户 | P1 |
| `user info` | 用户信息 | P1 |
| `quota` | 网盘容量 | P1 |
| `files list` | 文件列表 | P0 |
| `files search` | 文件搜索 | P1 |
| `files mkdir` | 创建目录 | P1 |
| `files delete` | 删除文件 | P2 |
| `files rename` | 重命名 | P2 |
| `files move` | 移动文件 | P2 |
| `files copy` | 复制文件 | P2 |
| `upload file` | 上传文件 | P0 |
| `upload dir` | 上传目录 | P1 |
| `download file` | 下载文件 | P0 |
| `download dir` | 下载目录 | P1 |
| `task list` | 查看任务 | P1 |
| `task cancel` | 取消任务 | P1 |
| `task resume` | 恢复任务 | P2 |

`P0` 表示首个可用版本的关键能力；`P1` 表示主要扩展能力；`P2`

表示后续完善能力。命令是否能实现，最终取决于当前应用获准的官方 API
权限。

------------------------------------------------------------------------

## 7. 开发阶段计划

建议分为 7
个阶段。每个阶段都设置明确交付物和验收条件。实际工期取决于开放平台审核、接口权限和
API 验证结果，因此本计划不预设固定日历工期。

### Phase 0：官方 API 调研与可行性验证

**目标：** 确认百度官方开放平台能够满足项目的核心需求，形成可靠的 API
技术依据。

| 编号 | 任务 | 交付物 | 状态 |
| --- | --- | --- | --- |
| T00-01 | 注册或确认开放平台开发者资格 | 开发者资格与申请记录 | 已完成（应用已通过上线审核） |
| T00-02 | 研究应用创建、审核和权限申请 | 应用与权限清单 | 已完成（规则已梳理，应用已上线） |
| T00-03 | 确认 OAuth 授权流程和 Token 生命周期 | OAuth 流程说明 | 已完成（已实测登录/刷新） |
| T00-04 | 确认用户信息、容量查询接口 | 用户 API 记录 | 已完成（已实测） |
| T00-05 | 确认文件列表、详情、搜索和管理接口 | 文件 API 记录 | 已完成（已实测） |
| T00-06 | 确认上传、下载接口及传输限制 | 传输 API 记录 | 已完成（已实测） |
| T00-07 | 编写 `Baidu-api-reference.md` | 官方 API 参考文档 | 已完成（文档 + 实测结果） |

> 说明：「文档核实」指已按官方文档逐接口核对，但未用真实应用与账号调用；
> 待实测事项集中记录在 [docs/specs/baidu-api-reference.md](docs/specs/baidu-api-reference.md) 第 10 节。

**阶段验收：**

- 明确开发者资格、应用类型和审核要求。
- 明确授权方式、可申请权限及 Token 生命周期。
- 明确应用可访问的网盘资源范围和目录限制。
- 确认文件列表、文件管理、上传和下载能力。
- 记录每个已核实接口的官方文档出处、HTTP
    方法、endpoint、参数、响应和错误码。
- 对无法确认或尚未获批的能力明确标记，不以猜测补齐。

**阶段门槛：**
如果核心上传或下载能力无法获得，应先调整产品范围或接入方案，不进入完整传输引擎开发。

#### Phase 0 调研结论（2026-11-15）

完整接口明细见 [docs/specs/baidu-api-reference.md](docs/specs/baidu-api-reference.md)，此处只记录影响架构的结论。
这些结论已由 `scripts/phase0_probe.py` 用真实应用与账号实测，22 项探测全部通过，
明细见 [docs/plans/phase0-results.md](docs/plans/phase0-results.md)。

1. **核心能力齐备且已验证**：上传（预上传 + 分片 + 创建文件）、下载（字节流 + Range）、
    文件查询与管理、用户信息与容量，全部实测通过，阶段门槛满足。
2. **目录边界需按应用区分**：第三方应用默认只有 `/apps/{appname}`；**2026-06-03
    之后创建的应用**在 `download`、`listall`、`filemanager`、`precreate`、`meta`、`move`
    上只能访问该目录。但本项目现有应用实测可读根目录，因此 CLI
    默认锚定应用目录，并用配置开关控制是否放开任意路径，不把「全盘可访问」写死为前提。
3. **存在两套授权体系**：旧体系 `openapi.baidu.com/oauth/2.0/*`（`scope=basic,netdisk`，三种授权模式）与「快速授权」`pan.baidu.com/union/oauth/*`（`scope=nd_open_read,nd_open_write`，返回
    `authorized_paths` 目录级授权）。本项目实测走旧体系，已满足需求；两套不要混用。
4. **上传域名不能用 pan.baidu.com**：分片上传需 `locateupload` 下发 host；单步上传实测
    `https://d.pcs.baidu.com/...` 可用，用 `pan.baidu.com` 返回 403。
5. **下载有两条可行路线**：`method=download` 直接返回文件流（需 `app_id` + `user_id`，无链接过期）；
    `filemetas(target)` 取 dlink 再 GET（8 小时有效）。两者均支持 Range，本项目首选前者。
6. **响应外壳不统一**：多数接口用 `errno/errmsg`，设备类接口用
    `error_code/error_msg`，而 `meta` 与单步上传的**成功响应没有 `errno`**；成功判定需按接口区分。
7. **`md5` 字段不是标准 MD5**（含 `g-z` 字符），校验请用 `block_list` 或下载后比对字节。

### Phase 1：项目初始化与基础设施

**目标：** 建立与 PikPak 一致的工程骨架和开发环境。

| 编号 | 任务 | 状态 |
| --- | --- | --- |
| T01-01 | 创建 Python 项目 | 已完成（3.13 虚拟环境，editable 安装） |
| T01-02 | 配置 `pyproject.toml` 和依赖 | 已完成（补 platformdirs，修正 entry point） |
| T01-03 | 创建完整目录结构 | 已完成（清理包内多余的 .gitignore） |
| T01-04 | 实现配置管理 | 已完成（TOML + 环境变量 + SecretStr） |
| T01-05 | 实现日志系统和敏感信息过滤 | 已完成（loguru + 脱敏过滤器） |
| T01-06 | 实现统一异常体系 | 已完成（7 类异常 + 独立退出码） |
| T01-07 | 配置 pytest 测试环境 | 已完成（23 个用例通过） |

**阶段验收：**

- 项目可在 Windows 虚拟环境中安装。
- CLI 入口可运行。
- 配置读取和日志初始化正常。
- 异常类型和单元测试骨架可用。

### Phase 2：百度 API 适配层

**目标：** 建立可独立测试的 HTTP/API 客户端。

| 编号 | 任务 | 状态 |
| --- | --- | --- |
| T02-01 | 实现 HTTP Client | 已完成（`transport.py`，httpx 会话） |
| T02-02 | 实现请求认证机制 | 已完成（`TokenAuth` 持有令牌，`BaseAPI` 统一注入） |
| T02-03 | 实现统一响应解析 | 已完成（`parse_payload` 兼容三种外壳） |
| T02-04 | 实现官方错误码处理 | 已完成（`ErrorCode` + `describe_error`） |
| T02-05 | 实现超时和有条件的重试 | 已完成（指数退避，仅重试网络异常与 5xx/429） |
| T02-06 | 实现 API Models | 已完成（`UserInfo` / `Quota` / `FileEntry`） |
| T02-07 | 实现 `BaiduClient` | 已完成（组装 user / files） |

**阶段验收：**

- 可以通过 Python 原生 HTTP 请求调用已获授权的官方接口。
- HTTP 层不包含 CLI 逻辑。
- Token 和敏感参数不会泄露到日志。
- 网络错误、HTTP 错误和业务错误可区分处理。
- 核心请求有 Mock 单元测试。

### Phase 3：认证和基础文件管理

**目标：** 完成用户授权和基础网盘操作。

| 编号 | 任务 | 状态 |
| --- | --- | --- |
| T03-01 | 实现 OAuth 授权 | 已完成（设备码 + 授权码 + 刷新） |
| T03-02 | 实现 Token 管理 | 已完成（临近过期自动刷新，失败清空并提示重登） |
| T03-03 | 实现 Token 安全持久化 | 已完成（Windows DPAPI 加密落盘） |
| T03-04 | 实现用户信息 API | 已完成（Phase 2） |
| T03-05 | 实现容量查询 API | 已完成（Phase 2） |
| T03-06 | 实现文件列表 API | 已完成（含搜索） |
| T03-07 | 实现文件详情和搜索 API | 已完成（meta + search） |
| T03-08 | 实现已获授权的文件管理 API | 已完成（mkdir/rename/move/copy/delete） |
| T03-09 | 实现 `auth`、`user`、`files` CLI | 已完成 |

**阶段验收：**

- 用户可以完成授权并查看认证状态。
- Token 能按官方机制刷新或在失效时提示重新授权。
- 可以查询用户信息、容量和授权范围内的文件。
- 已开放的文件管理操作可通过 CLI 调用。

### Phase 4：上传模块

**目标：** 实现可靠的文件上传。

| 编号 | 任务 | 状态 |
| --- | --- | --- |
| T04-01 | 实现本地文件检查 | 已完成（存在性、普通文件、非空、分片数上限） |
| T04-02 | 实现官方协议要求的 Hash 计算 | 已完成（按分片流式计算 MD5） |
| T04-03 | 实现上传预创建 | 已完成 |
| T04-04 | 实现分片上传 | 已完成（上传域名由 locateupload 下发） |
| T04-05 | 实现上传完成提交 | 已完成 |
| T04-06 | 实现上传进度 | 已完成（进度事件 + CLI 百分比） |
| T04-07 | 实现失败处理和有条件的重试 | 已完成（错误码映射 + 传输层重试） |
| T04-08 | 实现 `UploadService` | 已完成（按会员身份选 4/16/32 MB 分片） |
| T04-09 | 实现 `upload` CLI | 已完成（`upload file` / `upload dir`） |

**阶段验收：**

- 能上传真实文件。
- 覆盖小文件和大文件测试。
- 上传完成后能查询远端文件并核对文件大小及可用的完整性信息。
- 分片参数、Hash 规则和提交方式均来自当前官方接口文档及实际验证。
- 失败时能给出可诊断错误。

### Phase 5：下载模块

**目标：** 实现稳定下载和本地文件校验。

| 编号 | 任务 | 状态 |
| --- | --- | --- |
| T05-01 | 实现文件下载信息获取 | 已完成（method=download 直取；缺 app_id 时回落 dlink） |
| T05-02 | 实现下载地址和重定向处理 | 已完成（跟随跳转；重试时自动重取 dlink） |
| T05-03 | 实现流式下载 | 已完成（1 MB 分块写入，不整文件入内存） |
| T05-04 | 实现下载进度 | 已完成（总长未知时退化为已下载字节数） |
| T05-05 | 实现异常处理和有条件的重试 | 已完成（只重试网络异常与 5xx/429） |
| T05-06 | 验证并实现断点续传 | 已完成（实测 206，续传后 MD5 与源一致） |
| T05-07 | 实现 `DownloadService` | 已完成（含目录递归与相对结构保留） |
| T05-08 | 实现 `download` CLI | 已完成（`download file` / `download dir`） |

**阶段验收：**

- 能下载真实文件。
- 使用流式写入，避免将整个大文件加载到内存。
- 下载完成后进行文件大小或可用的完整性校验。
- 断点续传必须经过
    Range、响应状态码、下载地址有效期等实际验证；不支持时应明确报告限制。

### Phase 6：任务管理与项目完善

**目标：** 让项目具备持续使用和批量自动化能力。

| 编号 | 任务 | 状态 |
| --- | --- | --- |
| T06-01 | 实现任务数据模型 | 已完成（Task + 状态机） |
| T06-02 | 实现 SQLite 任务存储 | 已完成（WAL、连接按操作隔离） |
| T06-03 | 实现任务管理器 | 已完成（状态流转、非法转换拒绝） |
| T06-04 | 实现任务取消和可恢复任务处理 | 已完成（cancel / resume / 中断标为 PAUSED） |
| T06-05 | 实现目录批量上传下载 | 已完成（上传下载目录均落任务记录） |
| T06-06 | 实现并发控制 | 已完成（`max_concurrency`，默认 4） |
| T06-07 | 完善 CLI 输出和 JSON 输出 | 已完成（`--json` 覆盖主要命令） |
| T06-08 | 完成 Windows 集成测试 | 已完成（`tests/integration`，真实账号跑通） |
| T06-09 | 完善 README 和使用文档 | 已完成（安装、命令、故障排查） |

**阶段验收：**

- 任务状态可以持久化。
- 程序重启后可以识别未完成任务，并按协议能力决定是否恢复。
- 批量传输和并发有明确限制。
- 完成上传、下载、文件管理和任务管理的端到端测试。
- 文档覆盖安装、授权、配置、常用命令和故障排查。

------------------------------------------------------------------------

## 8. 开发顺序与里程碑

建议严格按以下顺序推进，不要提前开发尚未验证的接口：

| 里程碑 | 完成阶段 | 结果 |
| --- | --- | --- |
| M0：API 可行性确认 | Phase 0 | 官方 API 参考文档和权限结论 |
| M1：工程骨架完成 | Phase 1 | 可安装、可运行、可测试 |
| M2：API 客户端完成 | Phase 2 | 原生 HTTP API 调用能力 |
| M3：认证和文件查询完成 | Phase 3 | 可授权、可查询文件 |
| M4：上传完成 | Phase 4 | 可上传真实文件 |
| M5：下载完成 | Phase 5 | 可下载真实文件 |
| M6：首个完整版本 | Phase 6 | 任务持久化、批量传输和端到端验收 |

### 推荐实施顺序

1. 先完成 Phase 0，产出 `Baidu-api-reference.md`。
2. 建立项目骨架和基础设施。
3. 开发 HTTP Client、API Models 和认证适配。
4. 开发用户信息、容量和文件列表功能。
5. 分别实现上传和下载。
6. 最后实现任务持久化、恢复、批量传输和并发控制。

------------------------------------------------------------------------

## 9. 关键技术风险与约束

| 风险 | 处理方式 |
| --- | --- |
| API 权限不足 | Phase 0 提前验证应用资格和权限；未审核应用仅 10 用户 / 10 次每小时 |
| 应用目录限制 | 固定以 /apps/{appname} 为根；需要访问用户其他目录时走「快速授权」 |
| 双授权体系并存 | 明确只采用一套体系实现，不混用 scope 与取 token 端点 |
| Token 失效 | 统一认证管理，按官方机制刷新或重新授权 |
| refresh_token 单次 | 每次刷新后用新值覆盖持久化，失败即重新授权，不循环重试旧值 |
| 分片上传限制 | 严格按当前官方协议实现；分片 ≤ 1024，大小随用户身份变化 |
| 上传域名动态 | upload host 由 locateupload 每任务获取，禁止写死 |
| 下载地址过期 | dlink 8 小时有效，长任务需支持中途重新取链 |
| 响应外壳不统一 | errno/errmsg、error_code/error_msg、{errno,data} 三种并行 |
| 错误码语义重叠 | 同一数字码在不同业务含义不同，按接口维度映射，不做全局字典 |
| API 限流 | 统一处理 20012 / 31034 等限流响应和退避策略 |
| 断点续传限制 | 先验证 dlink + Range 组合，以及链接过期后的续传路径 |
| API 版本变化 | endpoint 和协议集中封装，保留接口测试 |
| 文件误删或覆盖 | 对破坏性操作提供确认和安全测试 |
| 云端 md5 非标准 | `md5` 字段含 g-z 字符，校验改用 `block_list` 或下载后比对字节 |
| 成功响应无 errno | `meta` 与单步上传成功时不返回 `errno`，判定要按接口区分 |
| 响应压缩异常 | 必须发送 `Accept-Encoding: identity`，否则部分节点解码失败 |

不应直接把历史 PCS 接口教程、非官方 SDK
或其他网盘协议当作当前百度网盘开放平台的实现依据。

------------------------------------------------------------------------

## 10. 最终架构决策

| 项目 | PikPak Automation | Baidu Automation |
| --- | --- | --- |
| 工程目录 | 七个核心目录 | 相同七个核心目录 |
| CLI | Typer | Typer |
| 底层客户端 | `PikPakClient` | `BaiduClient` |
| 底层执行 | `subprocess` | HTTPX |
| 认证 | 官方 CLI 认证 | 官方开放平台授权流程 |
| API 接入 | 封装官方 CLI 命令 | 自行实现官方 HTTP API 客户端 |
| 上传 | 调用官方 CLI | 自行实现官方上传协议 |
| 下载 | 调用官方 CLI | 自行实现官方下载协议 |
| 任务管理 | `tasks/` | `tasks/` |
| 本地持久化 | `storage/` | `storage/` |
| 测试 | pytest | pytest |

**最终原则：统一工程架构，保留底层技术差异；先验证官方 API
能力，再实现业务功能。**

------------------------------------------------------------------------

## 11. 官方资料与待核实事项

正式开发时，应以百度网盘开放平台当前正式文档、应用控制台实际权限和真实接口测试结果为准。

已产出 [docs/specs/baidu-api-reference.md](docs/specs/baidu-api-reference.md)，其中为每个接口记录：

- 官方文档链接和查阅日期。
- 应用类型及所需权限。
- HTTP Method 和 endpoint。
- 请求参数及字段类型。
- 响应结构和错误码。
- Token 要求及有效期。
- 是否经过真实账号验证。
- 已知限制和未解决问题。

以下事项截至 2026-11-15 的核实状态（`[已实测]` 为真实应用与账号验证，
`[已核实]` 为官方文档确认，`[待实测]` 仍待验证）：

- `[已核实]` 开发者资格与应用审核：应用已创建并通过上线审核。
- `[已实测]` 应用目录：本项目应用的 `list`/`search` 可读根目录；但 2026-11-21
    复核发现 `listall`/`meta` 等受限接口在应用目录外仍返回 `20020`，限制按接口生效。
    限制条款本身对之后创建的应用仍然适用。
- `[已实测]` 授权：设备码模式登录、token 保存与刷新链路可用，scope 为 `basic netdisk`。
- `[已实测]` 文件列表 / `listall` / `meta` / `filemetas` / `search` 全部可用；
    取 dlink 必须走 `filemetas(target)`，`meta` 不返回 dlink。
- `[已实测]` 上传：预上传、分片、创建文件、单步上传全部成功；单步上传必须用 pcs 域名。
- `[已实测]` 下载：`method=download` 直取字节流与 dlink 两条路线均可用，且都支持 Range（206）。
- `[已实测]` 完整体验：22 项探测通过，明细见 [docs/plans/phase0-results.md](docs/plans/phase0-results.md)。
- `[待实测]` 大文件分片（> 4 MB）、分片上限 1024 的边界、dlink 过期后的续传。
- `[待实测]` API 实际限流阈值与触发形态。
- `[待实测]` 「快速授权」是否对本应用开放、`authorized_paths` 实际返回形态。

尚未进入开发的功能（上传链路优化、账户级配置覆盖、真实账号边界验证、非 Windows
支持等）见 [docs/plans/roadmap.md](docs/plans/roadmap.md)。
