# 当前实现架构

> 本文是 `code_index` 技能生成的**实现快照**，描述 0.2.0 版本代码的实际分层、目录与调用关系。
> 项目历史、阶段计划与设计取舍仍以根目录 [ARCHITECTURE.md](../../ARCHITECTURE.md) 为准；两者冲突时，以代码与本文为准，并回头修正历史文档。
>
> 配套文件：
> - [architecture.mmd](architecture.mmd)：模块依赖图源文件
> - [code-index.md](code-index.md)：逐文件功能索引

## 1. 技术栈

| 项目 | 选型 |
| --- | --- |
| 语言 | Python 3.13+ |
| 包管理 | setuptools + `pyproject.toml`，`src/` 布局 |
| CLI | Typer 0.29 |
| 配置 | pydantic-settings 2.16 + TOML |
| HTTP | httpx 0.28（同步客户端） |
| 日志 | loguru 0.8（filter 阶段脱敏） |
| 本地存储 | SQLite（任务库）、TOML（账户档）、DPAPI（令牌） |
| 本地压缩 | 7-Zip 命令行（`7z` / `7zz`），子进程调用 |
| 可选服务 | FastAPI 0.162 + uvicorn 0.54 |
| 可选 MCP | mcp 2.3（stdio） |
| 质量门禁 | pytest 8.4、ruff 0.17、mypy 1.20 |

主包**不依赖** FastAPI 与 MCP SDK；两者分别位于 `server`、`mcp` extras。

## 2. 目录结构

```text
baidu-automation/
├── pyproject.toml
├── README.md
├── ARCHITECTURE.md              # 历史设计与阶段计划
├── config/
│   └── default.toml             # 默认配置（不含密钥）
├── src/baidu_automation/
│   ├── __init__.py              # 公开符号导出
│   ├── __main__.py              # python -m 入口
│   ├── sdk.py                   # 公开门面 Baidu
│   ├── runtime.py               # 客户端/任务管理器装配
│   ├── mcp_server.py            # 可选 MCP 入口
│   ├── adapters/baidu/          # HTTP 传输与上传/下载协议
│   │   ├── transport.py
│   │   ├── client.py
│   │   ├── auth.py
│   │   ├── models.py
│   │   ├── upload.py
│   │   ├── download.py
│   │   └── progress.py
│   ├── adapters/sevenzip/       # 本地 7-Zip 执行
│   │   ├── __init__.py
│   │   └── runner.py
│   ├── api/                     # 官方接口封装
│   │   ├── base.py
│   │   ├── auth.py
│   │   ├── files.py
│   │   ├── transfer.py
│   │   └── user.py
│   ├── services/                # 业务编排
│   │   ├── auth_service.py
│   │   ├── batch_service.py
│   │   ├── compress_pipeline.py
│   │   ├── compress_service.py
│   │   ├── download_service.py
│   │   ├── file_service.py
│   │   ├── upload_service.py
│   │   └── user_service.py
│   ├── cli/                     # 命令行
│   │   ├── app.py
│   │   ├── account.py
│   │   ├── auth.py
│   │   ├── files.py
│   │   ├── upload.py
│   │   ├── download.py
│   │   ├── compress.py
│   │   ├── task.py
│   │   ├── user.py
│   │   ├── deps.py
│   │   └── output.py
│   ├── core/                    # 配置、异常、日志、锁、常量
│   ├── storage/                 # 令牌、账户档、任务库、迁移
│   ├── tasks/                   # 任务模型、状态机、管理器
│   └── server/                  # 可选 FastAPI 服务
├── tests/
│   ├── unit/                    # 按包镜像组织
│   ├── integration/             # 真实账号端到端（默认跳过）
│   └── conftest.py
├── scripts/
│   ├── phase0_probe.py          # Phase 0 接口探测
│   └── e2e_check.py             # CLI 全链路验证
└── docs/
```

## 3. 分层与依赖规则

自上而下四层，依赖只允许向下（个别装配/模型回边见第 7 节）：

| 层 | 目录 | 允许依赖 | 禁止 |
| --- | --- | --- | --- |
| 入口层 | `cli/`、`sdk.py`、`server/`、`mcp_server.py` | 编排层、基础设施层 | 除 `cli` 外不直接调用 `api/` |
| 编排层 | `services/`、`runtime.py` | 协议层、基础设施层 | 不解析命令行参数、不直接打印输出 |
| 协议层 | `adapters/baidu/`、`adapters/sevenzip/`、`api/` | 基础设施层 | 不承载业务流程、不读写任务库 |
| 基础设施层 | `core/`、`storage/`、`tasks/` | 仅 `core` 与模型 | 不发起百度 HTTP 请求 |

补充约定：

1. CLI 与 SDK 共用 `runtime.py` 装配客户端与任务管理器，避免两套逻辑漂移。
2. `services/` 负责业务决策（路径校验、分片选择、任务记录），`adapters/` 只执行协议。
3. `core/` 不导入任何业务模块；`storage/` 只做持久化，不做业务判断。
4. `server/` 只依赖 `sdk` / `services` / `tasks`，不直接访问 `adapters/` 或 `api/`。
5. `mcp_server.py` 只封装 `sdk.Baidu`，不重复业务逻辑。
6. `__init__.py` 是唯一承诺稳定的公开边界。

## 4. 模块依赖图

```mermaid
graph TD
    subgraph Entry["入口层"]
        CLI["cli/"]
        MCP["mcp_server.py"]
        SRV["server/"]
        SDK["sdk.py"]
    end

    subgraph Biz["编排与装配层"]
        SVC["services/"]
        RT["runtime.py"]
    end

    subgraph Proto["协议与接口层"]
        ADP["adapters/baidu/"]
        API["api/"]
        SZ["adapters/sevenzip/"]
    end

    subgraph Infra["基础设施层"]
        CORE["core/"]
        STO["storage/"]
        TASKS["tasks/"]
    end

    CLI --> SVC
    CLI --> RT
    CLI --> ADP
    CLI --> STO
    CLI --> TASKS
    CLI --> CORE
    CLI --> MCP
    CLI --> SRV

    MCP --> SDK
    SDK --> SVC
    SDK --> RT

    SRV --> SDK
    SRV --> SVC
    SRV --> RT
    SRV --> TASKS
    SRV --> CORE

    SVC --> ADP
    SVC --> API
    SVC --> SZ
    SVC --> TASKS
    SVC --> STO
    SVC --> CORE
    SVC -. "batch 并发调度" .-> RT

    RT --> ADP
    RT -. "装配 auth/user 服务" .-> SVC
    RT --> STO
    RT --> TASKS

    ADP --> API
    ADP --> CORE
    API --> ADP
    API --> CORE
    SZ --> CORE

    TASKS --> STO
    TASKS --> CORE
    STO -. "任务模型" .-> TASKS
    STO --> CORE

    classDef entry fill:#e8f0fe,stroke:#4a6fa5,color:#1a1a1a;
    classDef biz fill:#e6f4ea,stroke:#3f7d52,color:#1a1a1a;
    classDef proto fill:#fef7e0,stroke:#a67c00,color:#1a1a1a;
    classDef infra fill:#f3e8fd,stroke:#6b4c9a,color:#1a1a1a;

    class CLI,MCP,SRV,SDK entry;
    class SVC,RT biz;
    class ADP,API,SZ proto;
    class CORE,STO,TASKS infra;
```

## 5. 模块职责

| 模块 | 职责 | 关键约束 |
| --- | --- | --- |
| `core/config.py` | 配置加载、账户别名解析、路径范围校验 | 凭据只来自环境变量 / `.env`；优先级为显式参数 > 环境变量 > `.env` > TOML > 默认值 |
| `core/exceptions.py` | 统一异常与退出码映射 | 异常消息不得包含令牌 |
| `core/logging.py` | 日志初始化与脱敏 | 在 loguru filter 阶段遮蔽敏感键 |
| `core/lock.py` | 跨进程文件锁 | 令牌刷新与账户操作互斥 |
| `adapters/baidu/transport.py` | HTTP 会话、重试、响应解析 | 强制 `Accept-Encoding: identity`；三类错误外壳统一解析 |
| `adapters/baidu/upload.py` | 分片计算、三阶段上传 | 上传域名必须由 `locateupload` 下发，分片 ≤1024 |
| `adapters/baidu/download.py` | 流式下载与 Range 续传 | 链接过期需重新取链 |
| `api/files.py` | 文件查询与管理接口 | `listall` 受目录限制，递归用 `list` 逐层展开 |
| `api/transfer.py` | 预上传、分片、合并、直链 | `meta` 的 `dlink=1` 不返回直链，必须走 `filemetas` |
| `services/batch_service.py` | 批量传输、任务记录、失败汇总 | 单文件抛异常；目录方法逐项收集失败 |
| `adapters/sevenzip/runner.py` | 7z 定位、压缩、进度、取消、校验 | 写临时文件后原子改名；密码不出现在日志 |
| `services/compress_service.py` | 第一层扫描、命名、跳过、压缩、删源判断 | 输出目录等于源目录时排除已生成的压缩包 |
| `services/compress_pipeline.py` | 压缩后逐包上传、上传成功后才删源 | 任一分卷失败则不删源 |
| `services/file_service.py` | 路径校验、目录树、范围探测 | `ScopeProbe` 区分「列表可见范围」与「受限接口范围」 |
| `storage/token_store.py` | 令牌加密落盘 | Windows DPAPI，同机同用户；其他平台 0600 明文 |
| `storage/profile_store.py` | 账户档元数据与身份绑定 | `profile.toml` 为权威来源 |
| `storage/task_store.py` | 任务库 | 每次操作独立连接，WAL |
| `tasks/manager.py` | 状态流转、取消、中断恢复 | 只恢复真正中断的 `RUNNING` 任务；跨进程取消用标记文件 |
| `server/executor.py` | 后台传输 | HTTP 立即返回 `task_id`，线程池执行 |
| `mcp_server.py` | MCP 工具注册 | 破坏性操作需显式 `confirm` |

## 6. 关键数据流

### 6.1 登录与令牌刷新

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户
    participant CLI as cli/auth.py
    participant SVC as AuthService
    participant OAuth as OAuthAPI
    participant Store as TokenStore/ProfileStore

    U->>CLI: bd auth login [--code]
    CLI->>SVC: login_device() / login_code()
    SVC->>OAuth: 设备码轮询 / 授权码换取
    OAuth-->>SVC: TokenResponse
    SVC->>Store: 加密写入 token.dat
    CLI->>SVC: 查询 uinfo 确认账号
    CLI->>Store: 绑定 uk 到 profile.toml
    Note over SVC: 后续调用 ensure_valid() 在到期前 24h 自动刷新
    SVC->>Store: FileLock(token.lock) 内刷新并覆盖保存
```

关键点：

- `refresh_token` 一次性有效；刷新在账户级文件锁内完成，后拿到锁的进程复用新令牌。
- `auto_refresh=false`（CI）时，临近过期只告警；已过期则要求重新授权。

### 6.2 上传

```mermaid
sequenceDiagram
    autonumber
    participant CLI as cli/upload.py
    participant Batch as BatchService
    participant UP as UploadService
    participant Ad as UploadAdapter
    participant API as TransferAPI
    participant DB as TaskStore

    CLI->>Batch: upload_file(local, remote_dir)
    Batch->>Batch: 计算目标路径与大小
    Batch->>DB: create(UPLOAD) -> task
    Batch->>DB: start(task)
    Batch->>UP: upload_file(...)
    UP->>UP: 校验本地文件、选择分片大小
    UP->>Ad: upload_file(chunk_size)
    Ad->>API: precreate(block_list) -> uploadid
    Ad->>API: locate_upload() -> upload host
    loop block_list 中待传分片
        Ad->>API: upload_part(host, partseq, data)
    end
    Ad->>API: create_file(block_list, uploadid)
    Ad-->>UP: UploadResult
    UP-->>Batch: UploadResult
    Batch->>DB: complete(task)
    Batch-->>CLI: BatchItemResult
```

分片大小按账号身份选择：普通 4 MB、会员 16 MB、超会 32 MB，且分片数不得超过 1024。

### 6.3 下载

```mermaid
sequenceDiagram
    autonumber
    participant CLI as cli/download.py
    participant Batch as BatchService
    participant DS as DownloadService
    participant Ad as DownloadAdapter
    participant API as TransferAPI

    CLI->>Batch: download_file(remote)
    Batch->>Batch: 创建并启动下载任务
    Batch->>DS: download_file(remote, local_dir)
    DS->>DS: 校验路径范围、计算本地落盘路径
    DS->>Ad: download(remote, local, resume)
    Ad->>API: get_dlink() / open_download(start)
    API-->>Ad: DownloadStream
    Ad->>Ad: 流式写入；失败时按 Range 续传
    Ad-->>DS: DownloadResult
    DS-->>Batch: DownloadResult
    Batch->>Batch: 更新任务为 COMPLETED
```

本地路径优先级：`--local` > `download_root/<账户>` > 当前目录。账户子目录避免不同账号同名文件互相覆盖。

### 6.4 批量任务与恢复

```mermaid
flowchart LR
    A[upload dir / download dir] --> B[枚举文件并保留相对结构]
    B --> C[run_batch 并发执行]
    C --> D{单项结果}
    D -- 成功 --> E[complete 任务]
    D -- 失败 --> F[fail 任务并汇总]
    G[进程中断] --> H[recover: RUNNING -> PAUSED]
    H --> I[task resume 重新执行]
    I --> C
```

- 并发数来自 `--concurrency` 或 `max_concurrency`（默认 4）。
- `recover=True` 只应在写操作入口使用；只读命令不要开启，否则会把其他进程正在运行的任务误判为中断。
- 下载任务从本地已下载部分续传；上传任务重新上传（官方协议不保留上传会话）。

### 6.5 HTTP 服务

```mermaid
sequenceDiagram
    participant Client as 调用方
    participant API as server/routes.py
    participant Runner as TransferRunner
    participant Worker as 线程池
    participant DB as TaskStore

    Client->>API: POST /transfers（Bearer + X-BD-Account）
    API->>Runner: submit(settings, account, job)
    Runner->>DB: 创建任务
    Runner-->>API: task_id
    API-->>Client: 202 {task_id, status: PENDING}
    Runner->>Worker: 后台执行上传/下载
    Worker->>DB: 更新状态与进度
    Client->>API: GET /tasks/{id}
    API-->>Client: 任务状态
```

服务只监听回环地址；所有业务端点要求 `Authorization: Bearer <BD_SERVER_TOKEN>`。

### 6.6 公开 SDK 与 MCP

```mermaid
flowchart TD
    EXT[外部 Python 项目] --> SDK[sdk.Baidu]
    AGENT[AI Agent] --> MCP[mcp_server]
    MCP --> SDK
    SDK --> RT[runtime 装配]
    RT --> CLIENT[BaiduClient]
    RT --> TASKS[TaskManager]
    SDK --> SVC[services]
```

`Baidu` 的三种构造方式：

| 构造方式 | 适用场景 |
| --- | --- |
| `from_account(alias)` | 复用本机已登录账户，自动刷新并校验账号 |
| `from_settings(settings)` | 按 `settings.account` 加载 |
| `from_token(token, app_name=...)` | 外部注入令牌，不读写本地存储，适合 CI/容器 |

### 6.7 本地批量压缩

```mermaid
sequenceDiagram
    autonumber
    participant CLI as cli/compress.py
    participant CS as CompressService
    participant Z as SevenZipRunner
    participant PS as CompressPipelineService
    participant BS as BatchService
    participant DB as TaskStore

    CLI->>CS: compress_dir(...)
    loop 第一层每个子项
        CS->>DB: create/start COMPRESS
        CS->>Z: compress(source, target)
        Z->>Z: 写临时文件 -> 7z t -> 原子改名
        CS->>DB: complete / fail / cancelled
    end
    alt --upload
        CS-->>PS: CompressResult
        loop 每个压缩包或分卷
            PS->>BS: upload_file(...)
            BS->>DB: UPLOAD 任务
        end
        PS->>CS: 全部成功后 delete_source
    end
```

关键点：

- 输出目录默认等于源目录；扫描时会排除形如 `<已有子项>.7z[.001]` 的旧压缩包，避免递归压缩。
- `bd task cancel` 在另一个进程写入 `<profile>/cancel/<id>.cancel`；运行中的压缩进程轮询该标记并终止 7z。
- 压缩任务不支持 `bd task resume`，重新执行 `bd compress dir` 时会跳过已存在的压缩包。

## 7. 循环依赖与边界说明

包级扫描发现 3 处回边，均为有意设计，模块粒度上不会造成导入失败：

| 循环 | 成因 | 处理 |
| --- | --- | --- |
| `adapters ↔ api` | `client/upload/download` 使用 `api.*`；`api/base` 与 `api/transfer` 使用传输层与模型 | 保持现行方向；新增接口时避免 `api` 反向依赖 `client` |
| `services ↔ runtime` | `runtime` 装配 `AuthService` / `UserService`；`BatchService` 调用 `runtime.run_batch` | 仅限并发工具与装配，不扩大到其他业务 |
| `tasks ↔ storage` | `TaskManager` 使用 `task_store`；`task_store` 使用 `tasks.models` | `tasks/__init__.py` 刻意不导入 `manager`，避免包初始化时成环 |

## 8. 多账户与本地存储布局

```text
%LOCALAPPDATA%\baidu-automation\
├── active_profile                # 当前默认账户别名
├── profiles\
│   └── <alias>\
│       ├── profile.toml          # uk、百度账号名、应用名、绑定时间
│       ├── token.dat             # DPAPI 加密令牌
│       ├── token.lock            # 刷新互斥锁
│       ├── tasks.db              # 账户级任务库（WAL）
│       └── cancel\               # 跨进程取消标记 <task_id>.cancel
└── logs\
    └── <alias>\                  # 日志放在 profiles 之外，避免 Windows 句柄占用
```

- 账户解析优先级：`--account` > `BD_ACCOUNT` > `active_profile` > `default`。
- 旧版根目录的 `token.dat` / `tasks.db*` 由 `StorageMigrator` 幂等迁移到 `profiles/default/`。
- 日志目录独立于账户目录：日志文件长期持有句柄，放在账户目录内会导致 Windows 上无法重命名或删除账户。

## 9. 扩展点

| 需求 | 推荐改动位置 |
| --- | --- |
| 新增官方接口 | `api/` 增加方法 → `adapters/` 或 `services/` 编排 → CLI/SDK 暴露 |
| 新增 CLI 命令 | `cli/<域>.py` 命令组 + 在 `cli/app.py` 注册 |
| 新增 HTTP 端点 | `server/models.py` + `server/routes.py` |
| 新增 MCP 工具 | `mcp_server.py` 薄封装 `Baidu` |
| 新增存储后端 | `storage/` 增加实现，保持 `TaskStore` / `TokenStore` 接口形状 |
| 新增压缩格式 | `adapters/sevenzip/runner.py` 的参数拼装 + `services/compress_service.py` 的校验 |
| 新增压缩后处理 | `services/compress_pipeline.py`，保持 `CompressService` 只负责压缩 |
| 新增平台支持 | `core/lock.py`、`storage/token_store.py`、`core/process.py` 的分支实现 |

## 10. 与历史文档的关系

| 文档 | 定位 |
| --- | --- |
| 本文 | 当前代码实际架构，随代码更新 |
| [ARCHITECTURE.md](../../ARCHITECTURE.md) | 项目目标、设计原则、阶段计划与历史决策 |
| [external-capabilities.md](../plans/external-capabilities.md) | SDK / JSON 契约 / HTTP / MCP 的演进方案 |
| [multi-account-isolation.md](../plans/multi-account-isolation.md) | 账户目录、迁移与并发控制的设计依据 |
| [code-index.md](code-index.md) | 逐文件符号与接口索引 |
