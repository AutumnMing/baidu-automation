# 对外能力方案：让其他项目复用 bd

> 状态：阶段 1–4 均已实施（0.2.0）
> 目标版本：`0.2.0`
> 基线：`8023dff`（files list 支持递归查看目录）
> 相关文档：[ARCHITECTURE.md](../../ARCHITECTURE.md)、[后续实施计划.md](roadmap.md)、[多账户隔离设计.md](multi-account-isolation.md)

## 1. 结论

以 **Python SDK(软件开发工具包) 作为主通道**，把项目从「CLI 工具」改造成「带 CLI 的库」：

- 新增公开门面 `Baidu`，其他 Python 项目通过 `pip install baidu-automation` 直接调用；
- 保留并规范化 `bd ... --json` 作为语言无关的兼容通道，供非 Python 项目用 `subprocess` 调用；
- HTTP 服务与 MCP Server 做成 optional extra(可选依赖)，等真实调用方出现再实施。

不推荐一步到位做 HTTP 接口。SDK 能完整保留进度回调、并发、多账户、任务库等现有能力，而 `services/` 与 `adapters/` 已经是干净的库形态，改造成本最低。HTTP 服务解决的是「跨语言、跨机器、令牌不下发」三类 SDK 覆盖不到的问题，属于第二阶段需求。

判断依据：项目已有 287 个单元与集成测试、89% 覆盖率，业务能力齐备；缺的不是功能，而是**公开边界**和**装配入口**。

## 2. 目标与非目标

### 2.1 目标

1. 同机的其他 Python 项目能通过稳定的公开 API 调用授权、文件管理、上传、下载与任务能力。
2. 非 Python 项目能通过 `bd --json` 获得结构化结果，且输出契约有文档、有版本号。
3. 多个项目、多个进程可共享同一份已登录账户，不重复登录、不互相破坏令牌。
4. CLI 与 SDK 共用同一套业务实现，不出现「库和命令行行为不一致」。
5. 现有 CLI 行为与退出码保持不变。

### 2.2 非目标

1. 不把 `adapters/baidu/` 或 `api/` 作为公开 API；它们随官方协议变化，允许在任何版本调整。
2. 不在首个版本提供公网 HTTP 服务；服务若实施，只监听本机回环地址。
3. 不做异步客户端(`async client`)。全同步 API，asyncio 调用方用 `asyncio.to_thread` 包装。
4. 不做跨账户的会话池或多账户并发代理；账户仍是进程级或显式参数级上下文。
5. 不承诺 1.0 之前的数据模型绝对稳定，但每次破坏性变更都要记入 CHANGELOG。

## 3. 现状分析

### 3.1 可复用资产

| 能力 | 位置 | 复用价值 |
|---|---|---|
| 业务服务 | [services/](../../src/baidu_automation/services) | 调用方无需接触 HTTP 协议与参数拼装 |
| 客户端注入令牌 | [client.py:25](../../src/baidu_automation/adapters/baidu/client.py:25) | `BaiduClient(settings, access_token=...)` 已支持外部令牌 |
| 进度回调协议 | [progress.py](../../src/baidu_automation/adapters/baidu/progress.py) | `ProgressCallback` / `DownloadProgressCallback` 已是可注入形态 |
| 统一异常 | [exceptions.py](../../src/baidu_automation/core/exceptions.py) | 10 类异常各带 `exit_code`，可映射为结构化错误 |
| 多账户与文件锁 | [auth_service.py:117](../../src/baidu_automation/services/auth_service.py:117) | 多进程共享登录态，避免争抢一次性 `refresh_token` |
| 任务状态机 | [manager.py](../../src/baidu_automation/tasks/manager.py) | 可直接作为公开的任务查询与恢复接口 |
| 配置目录可覆盖 | [config.py:62](../../src/baidu_automation/core/config.py:62) | `user_config_dir` 已可注入，便于隔离测试与多项目共存 |
| JSON 输出 | 各 CLI 命令 | 已有基础，但形状不统一，见 3.2 第 6 条 |

### 3.2 阻碍复用的问题

1. **没有公开门面（阶段 1 已解决）**：原 [__init__.py](../../src/baidu_automation/__init__.py) 只导出 `__version__`，调用方只能 import 内部路径。现在顶层导出 `Baidu`、公开模型与异常，并有契约测试锁定导出面。

2. **装配逻辑曾位于 CLI 层（阶段 1 已解决）**：`build_client()` 负责「从存储取令牌、临近过期刷新、校验账户绑定」，原写在 `cli/deps.py`。现已下沉到 [runtime.py](../../src/baidu_automation/runtime.py)，CLI 与 SDK 共用。

3. **批量与任务编排曾位于 CLI 层（阶段 1 已解决）**：`upload dir` / `download dir` 的任务记录、并发调度、失败汇总原写在 `cli/upload.py` 与 `cli/download.py`。现已下沉到 [batch_service.py](../../src/baidu_automation/services/batch_service.py)。

4. **数据模型稳定性（阶段 1 已缓解）**：`FileEntry`、`UploadResult`、`DownloadResult`、`Task`、`AuthStatus` 现在从顶层导出并有契约测试；1.0 之前仍允许调整，但需记录变更。

5. **Python 版本门槛偏高**：`requires-python = ">=3.13"`，且 [runtime.py](../../src/baidu_automation/runtime.py) 的 `run_batch[T, R]` 使用 PEP 695 泛型语法，实际下限是 3.12。其他项目若停留在 3.11 将无法安装。

6. **JSON 输出形状不统一（阶段 2 计划）**：`files list` 输出顶层数组，`user info` 输出对象，`upload file` 输出 `{task, path, size}`，`upload dir` 输出 `{total, succeeded, failed, failures}`，且失败时没有结构化错误体。

7. **异常已导出，JSON 错误体待做（阶段 2）**：`APIError` 已带 `errno`、`request_id`，异常类现已公开；但 `--json` 模式失败时仍只走 stderr 文本。

### 3.3 需要先修正的默认值不一致

`allow_arbitrary_path` 有三个来源：

| 来源 | 值 |
|---|---|
| [config/default.toml](../../config/default.toml) | `true` |
| [config.py](../../src/baidu_automation/core/config.py) 代码默认值 | 原为 `False`，阶段 1 改为 `True` |
| README 与 ARCHITECTURE 文档 | `true` |

源码运行时 TOML 生效，所以实际行为一直是 `true`；但 wheel 不包含 `config/default.toml`，`DEFAULT_CONFIG_FILE` 在安装环境下不存在，于是 pip 安装后会回落到代码默认值。对外复用后，这个差异会让库用户看到与文档相反的默认行为。阶段 1 把代码默认值改为 `True`，与 TOML 和文档统一。

## 4. 对外形态选型

### 4.1 四种方式对比

| 方式 | 适用场景 | 开发成本 | 主要优势 | 主要代价 |
|---|---|---|---|---|
| Python SDK | 同机 Python 项目、内部自动化 | 低 | 复用全部能力；类型提示；进度回调；并发 | 仅 Python；需冻结公开 API |
| CLI + JSON | 任意语言、shell 脚本、定时任务 | 极低 | 进程隔离；语言无关；已有基础 | 每次启动进程；长任务需轮询；错误结构待统一 |
| HTTP 服务 | 多语言、远程、令牌不下发 | 中高 | OpenAPI 自动生成客户端；令牌集中；可异步任务 | 需部署守护；文件流与安全边界复杂 |
| MCP Server | Claude Code 等 AI Agent 工作流 | 中低 | 模型可直接调用；工具语义清晰 | 只服务 MCP 客户端；仍需底层封装 |

### 4.2 选择

**阶段 1、2 必做，阶段 3、4 按需。**

- 主通道：Python SDK。SDK 与 CLI 同源，CLI 变成 SDK 的一个薄壳。
- 兼容通道：CLI + JSON。给非 Python 调用方一个正式契约，成本接近零。
- HTTP 与 MCP 都放 optional extra，主包不引入 `fastapi` / `mcp` 依赖。

选择顺序的理由：

1. SDK 改造的是「装配位置」，不改变任何业务逻辑，回归风险最低。
2. CLI 已经是业务能力的完整消费者，把它改成 SDK 的薄壳后，两条通道自动一致。
3. HTTP 服务需要额外的部署、鉴权、大文件流式传输设计；在没有明确调用方之前做，容易过度设计。

## 5. 目标架构

### 5.1 分层调整

```text
现状                              目标
CLI ──> services ──> adapters     CLI ──> sdk(Baidu) ──> services ──> adapters
 │                                  │
 └── 装配/批量/任务都在 CLI          └── runtime: 客户端装配
                                     └── services/batch_service: 批量+任务编排
```

新增三个位置：

| 位置 | 职责 |
|---|---|
| `src/baidu_automation/runtime.py` | 客户端装配：`build_client()`、`build_tasks()`、`run_batch()` 从 `cli/deps.py` 下沉 |
| `src/baidu_automation/services/batch_service.py` | 目录上传/下载的任务记录、并发调度、失败汇总，从 `cli/upload.py`、`cli/download.py` 下沉 |
| `src/baidu_automation/sdk.py` | 公开门面 `Baidu`，组装 settings、客户端、各 service 与任务管理器 |

`cli/deps.py` 保留为兼容转发层，内部改为调用 `runtime`，避免大量改动测试导入。

### 5.2 公开门面

```python
# src/baidu_automation/sdk.py (草案)

class Baidu:
    """公开入口: 持有客户端与各业务服务, 需用 with 或显式 close()."""

    files: FileService
    user: UserService
    upload: UploadService
    download: DownloadService
    batches: BatchService
    tasks: TaskManager

    @classmethod
    def from_account(
        cls,
        account: str | None = None,
        *,
        settings: Settings | None = None,
        verify: bool = True,
    ) -> "Baidu":
        """复用本机已登录账户; account 为空时按 BD_ACCOUNT / active_profile / default 解析."""

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        verify: bool = True,
    ) -> "Baidu":
        """按 settings.account 从令牌存储取令牌并刷新."""

    @classmethod
    def from_token(
        cls,
        access_token: str,
        *,
        settings: Settings | None = None,
        app_name: str | None = None,
        app_id: str | None = None,
        allow_arbitrary_path: bool = False,
    ) -> "Baidu":
        """外部注入令牌, 不读也不写本地令牌存储; 用于 CI、容器与远程机器."""

    def close(self) -> None: ...
    def __enter__(self) -> "Baidu": ...
    def __exit__(self, *exc_info: object) -> None: ...
```

构造方式的边界：

| 构造方式 | 读本地令牌 | 写本地令牌 | 刷新令牌 | 账户一致性校验 | 典型场景 |
|---|---|---|---|---|---|
| `from_account` | 是 | 刷新时写 | 是 | 默认开启 | 同机 Python 项目 |
| `from_settings` | 是 | 刷新时写 | 是 | 默认开启 | 需要自定义配置目录 |
| `from_token` | 否 | 否 | 否 | 否 | CI / 容器 / 远程 |

`from_token` 的 `Settings` 处理原则：显式参数优先于环境变量；如果调用方要求完全不受宿主机 `.env` 影响，传 `Settings(_env_file=None, ...)`。这一点必须写入 API 文档。

### 5.3 公开数据模型与异常

公开模型（`baidu_automation` 顶层直接导出）：

| 模型 | 来源模块 | 用途 |
|---|---|---|
| `FileEntry` | `adapters/baidu/models.py` | 文件/目录元数据 |
| `ListResult` | `services/file_service.py` | 列表结果与「回落到根目录」标记 |
| `UserInfo` / `Quota` | `adapters/baidu/models.py` | 账号信息与容量 |
| `UploadResult` | `adapters/baidu/upload.py` | 上传结果：路径、大小、分片数、`fs_id` |
| `DownloadResult` | `adapters/baidu/download.py` | 下载结果：本地路径、大小、续传起点、尝试次数 |
| `UploadProgress` / `DownloadProgress` | `adapters/baidu/progress.py` | 进度事件 |
| `Task` / `TaskStatus` / `TaskType` | `tasks/` | 任务查询 |
| `AuthStatus` | `services/auth_service.py` | 登录状态快照 |
| `BatchItemResult` / `BatchResult` | `services/batch_service.py` | 单文件与批量结果 |

批量结果的形状：

```python
@dataclass
class BatchItemResult:
    source: str                    # 本地路径或远端路径
    target: str
    task: Task
    error: str | None = None
    upload: UploadResult | None = None
    download: DownloadResult | None = None

@dataclass
class BatchResult:
    items: list[BatchItemResult]   # 保持输入顺序

    @property
    def total(self) -> int: ...
    @property
    def succeeded(self) -> int: ...
    @property
    def failures(self) -> list[BatchItemResult]: ...
```

异常全部公开，且保持 `exit_code` 不变：`BaiduAutomationError`、`ConfigError`、`AuthenticationError`、`APIError`、`UploadError`、`DownloadError`、`TaskError`、`StorageError`、`NetworkError`、`HTTPError`。

稳定性等级约定：

- `sdk.py` 导出的符号：公开 API，破坏性变更需主版本或明确的 0.x 破坏说明。
- `services/` 与 `tasks/` 下的类：半公开，方法签名尽量稳定，不承诺内部字段。
- `adapters/` 与 `api/`：私有实现，任何版本可调整。

### 5.4 CLI 与 SDK 的关系

CLI 命令改写为：

```python
with Baidu.from_account(settings.profile_name) as bd:
    result = bd.upload.upload_file(local, remote_dir, overwrite=overwrite, progress=printer)
```

任务记录行为保持不变：`bd upload file` 仍产生一条任务；SDK 是否落任务由调用方选择——`bd.upload.upload_file()` 是纯业务服务，`bd.batches.upload_file()` 是带任务记录的高层封装。两者都要在文档中写清，避免调用方意外污染任务库。

## 6. 阶段计划

### 阶段 1：分层收口与公开 SDK

**目标**：其他 Python 项目能 `from baidu_automation import Baidu` 完成全部核心操作；CLI 改为 SDK 的薄壳。

**实施状态**：已完成（2026-11-22）。`runtime.py`、`services/batch_service.py`、`sdk.py` 已落地；
CLI 的上传下载命令已改为调用 `BatchService`；新增公开导出面、SDK 与批量服务测试。

**实施步骤**：

1. 把 `allow_arbitrary_path` 的代码默认值改为 `True`，与 `config/default.toml`、README 和 ARCHITECTURE 统一（见 3.3）。
2. 新建 `src/baidu_automation/runtime.py`，迁移 `build_client()`、`_verify_account()`、`build_tasks()`、`run_batch()`；`cli/deps.py` 改为转发。
3. 新建 `src/baidu_automation/services/batch_service.py`：
   - `upload_file(local_path, remote_dir=None, *, name=None, overwrite=False, progress=None) -> BatchItemResult`
   - `upload_dir(local_dir, remote_dir=None, *, overwrite=False, concurrency=None, progress=None, on_plan=None) -> BatchResult`
   - `download_file(remote_path, local_dir=None, *, name=None, resume=True, progress=None) -> BatchItemResult`
   - `download_dir(remote_dir, local_dir, *, resume=True, concurrency=None, progress=None, on_plan=None) -> BatchResult`
   - 任务创建、开始、完成、失败的记录逻辑从 CLI 原样迁移；单文件与目录共用同一套任务记录实现。
4. 新建 `src/baidu_automation/sdk.py`，实现 `Baidu` 的三种构造与 `close()` 生命周期。
5. 改写 `src/baidu_automation/__init__.py`，导出稳定符号；`__all__` 明确列出。
6. 改写 `cli/upload.py`、`cli/download.py`：批量逻辑改调 `BatchService`，输出格式保持不变。
7. 新增 `tests/unit/test_public_api.py`：断言公开符号存在、关键签名参数名与默认值不变。
8. 新增 `tests/unit/services/test_batch_service.py`：覆盖并发、单个失败不影响其他项、任务状态正确流转。
9. 在 `README.md` 增加「作为库使用」一节，附最小示例。

**涉及文件**：`src/baidu_automation/{runtime,sdk,__init__}.py`、`src/baidu_automation/services/batch_service.py`、`src/baidu_automation/cli/{deps,upload,download}.py`、`tests/unit/`、`README.md`。

**验收标准**：

- 现有 287 个测试全部通过，CLI 行为与退出码不变；
- `from_account` / `from_token` 两条路径各有单元测试，后者不读写令牌文件；
- `Baidu` 在 `with` 块结束后关闭 HTTP 连接；
- `ruff`、`mypy`、覆盖率不低于 89%；
- 用另一个项目（或临时脚本）完成一次真实上传与下载。

**实际结果**：323 个单元测试通过、1 个平台相关用例跳过；覆盖率 90%；`ruff` 与 `mypy` 无告警。

**规模**：中（2–3 天）。

**风险**：任务逻辑下沉时若改变时序，`task resume` 的恢复语义可能受影响；需要保留现有 `owner_pid` 与文件锁行为，并以集成测试回归。

### 阶段 2：CLI JSON 契约

**目标**：非 Python 调用方拿到稳定的结构化输出与错误码。

**实施状态**：已完成（2026-11-22）。新增 `cli/output.py`，`--json-version 2` 输出统一外壳，
失败结构体写 stderr；契约文档见 [cli-json-contract.md](../specs/cli-json-contract.md)。

**现状问题**：各命令输出形状不同，且没有统一成功/失败外壳。

**实施步骤**：

1. 定义 JSON 输出外壳：

   ```json
   {"ok": true,  "schema": 2, "data": {...}}
   {"ok": false, "schema": 2,
    "error": {"code": "AUTHENTICATION", "exit_code": 3, "message": "...", "detail": "..."}}
   ```

2. 新增全局选项 `--json-version`，默认 `1` 保持现状，`2` 使用新外壳。计划在 `0.3.0` 把默认值切到 `2`。
3. 错误输出统一由 `run()` 顶层捕获后生成，确保 `APIError` 带上 `errno` 与 `request_id`。
4. 新增 `docs/cli-json-contract.md`：逐命令列出字段、类型、可空性、退出码。
5. 增加 CLI 输出快照测试，锁定 schema 2 的形状。

**退出码表**（沿用现有异常定义）：

| 退出码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 未分类错误 / 批量任务部分失败 |
| 2 | 配置缺失或非法 |
| 3 | 未登录、令牌失效、授权失败 |
| 4 | 接口业务错误（带 `errno`） |
| 5 | 上传失败 |
| 6 | 下载失败 |
| 7 | 任务状态或操作非法 |
| 8 | 网络失败 |
| 9 | HTTP 状态码异常 |
| 10 | 本地持久化失败 |

**涉及文件**：`src/baidu_automation/cli/app.py`、`src/baidu_automation/cli/deps.py`、各命令文件、`docs/cli-json-contract.md`、`tests/unit/cli/`。

**验收标准**：schema 2 下成功与失败均可被 `json.loads` 解析；`files list`、`upload file`、`task list` 三个阶段各有一份契约示例；旧格式在 schema 1 下完全不变。

**实际结果**：9 个契约测试覆盖 schema 1/2、错误体、`errno`、无 `--json` 与非法版本；契约文档已产出。

**规模**：小到中（1–2 天）。

**风险**：统一外壳是破坏性变更，必须靠版本开关过渡；不要在没有版本开关的情况下直接改输出。

### 阶段 3：HTTP 服务（可选）

**触发条件**：出现「调用方不是 Python」「调用方在另一台机器」「不希望调用方持有令牌」之一。

**实施状态**：已完成（2026-11-22）。`server/` 模块与 `bd serve` 已落地；
传输采用「服务端本地路径」模式，未引入 multipart。端点与错误映射见
[http-server.md](../specs/http-server.md)。

**设计要点**：

- 新增 optional extra `[server]`：`fastapi` + `uvicorn`，代码放 `src/baidu_automation/server/`。
- 默认监听 `127.0.0.1`，Bearer token 鉴权；**不提供公网部署支持**。
- 多账户用请求头 `X-BD-Account`。
- 长传输改为异步任务：`POST /transfers` 创建任务，`GET /tasks/{id}` 轮询。
- 大文件上传用流式 multipart 或「服务端本地路径」二选一；当前实现选择后者，避免临时文件与清理逻辑。
- 由 FastAPI 自动生成 OpenAPI，其他语言按规范生成客户端。

**端点草案**：

| 方法与路径 | 用途 |
|---|---|
| `GET /health` | 存活探测 |
| `GET /auth/status` | 登录状态 |
| `GET /user/info`、`GET /user/quota` | 账号与容量 |
| `GET /files?path=&recursive=&depth=` | 列表与递归 |
| `GET /files/search?q=` | 搜索 |
| `POST /files/mkdir`、`POST /files/rename`、`POST /files/move`、`POST /files/copy` | 文件管理 |
| `DELETE /files` | 删除 |
| `POST /transfers` | 创建上传/下载任务 |
| `GET /tasks`、`GET /tasks/{id}`、`POST /tasks/{id}/cancel` | 任务查询与控制 |

**验收标准**：OpenAPI 文档可生成；上传下载均为流式；服务重启后任务记录仍可查询；令牌不出现在任何响应与日志中。

**实际结果**：10 个服务测试覆盖鉴权、账户头、错误映射、传输创建与任务查询；
OpenAPI 在 `/docs` 可访问；后台传输写入同一 SQLite 任务库。

**规模**：大（3–5 天）。

**风险**：若上传走 multipart，服务端会多一次磁盘落盘；需要明确「本地路径模式」与「上传模式」的权限边界。

### 阶段 4：MCP Server（可选）

**触发条件**：出现 AI Agent 或 Claude Code 工作流需要直接操作网盘。

**实施状态**：已完成（2026-11-22）。新增 `mcp_server.py` 与 `bd mcp`，共注册 14 个工具；
破坏性工具采用显式 `confirm=true`，而不是「默认不注册」。工具清单与客户端配置见
[mcp-server.md](../specs/mcp-server.md)。

- optional extra `[mcp]`，薄封装 `Baidu`，不重复业务逻辑。
- 已注册工具：`list_files`、`search_files`、`file_info`、`mkdir`、`rename`、`move`、
  `copy`、`delete_files`、`upload_file`、`download_file`、`list_tasks`、`get_task`、
  `cancel_task`、`auth_status`。
- 破坏性工具（`delete_files`、覆盖上传）需要显式确认参数。

**规模**：小到中（1–2 天）。

## 7. 横切约束

| 事项 | 约定 |
|---|---|
| 版本策略 | `0.2.0` 引入 SDK；0.x 允许破坏但必须写 CHANGELOG；1.0 冻结公开符号 |
| Python 版本 | 先维持 `>=3.13`。若外部项目确有 3.11/3.12 需求，评估降到 3.12（PEP 695 语法的下限）；3.11 需改写 `run_batch` 泛型语法 |
| 线程模型 | 全同步 API。`BaiduClient` 内部为 `httpx.Client`，线程安全；跨线程共享同一 `Baidu` 实例时，进度回调需自行保证线程安全 |
| 令牌存储 | 默认共享 `%LOCALAPPDATA%\baidu-automation`；跨机器与容器只能 `from_token` 注入。DPAPI 绑定当前 Windows 用户，不可复制 |
| 任务库 | 默认按账户共享 `tasks.db`，`bd task list` 可看到所有项目产生的任务；需要隔离时用 `user_config_dir` 或后续增加 `task_db_path` |
| 日志 | SDK 默认不配置日志；由调用方决定是否调用 `setup_logging`。CLI 保持现有初始化行为 |
| 依赖隔离 | 主包依赖不变；`server` 与 `mcp` 只放 extra，避免为 CLI 用户引入服务端依赖 |
| 敏感信息 | 异常与日志不得包含 `access_token`、`refresh_token`、`app_secret`；JSON 输出沿用现有脱敏规则 |

## 8. 质量门禁

每个阶段合并前必须满足：

- `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy` 全部通过；
- 新增逻辑有单元测试，整体覆盖率不低于 89%；
- 公开 API 有任何增减时，同步更新本文第 5 节与 `README.md`；
- 涉及真实账号的验证，附命令、结果与日期；
- 阶段 2 之后，任何 JSON 输出变更都要同时更新 `docs/cli-json-contract.md`。

## 9. 风险与未决事项

| 风险 | 影响 | 应对 |
|---|---|---|
| 公开 API 过早冻结 | 后续重构受限 | 0.x 明确标注实验性；1.0 前只冻结 `sdk.py` 导出面 |
| 任务逻辑下沉改变时序 | `task resume` 行为回归 | 保留 `owner_pid` 与文件锁；批量路径补集成测试 |
| 多项目共享 `tasks.db` | 并发写冲突或状态互相干扰 | 确认 WAL 与连接隔离；必要时增加 `task_db_path` 配置 |
| Python 版本门槛 | 部分项目无法安装 | 先调研调用方版本；必要时降到 3.12 |
| HTTP 服务安全边界 | 令牌与文件被未授权访问 | 仅回环地址、Bearer 鉴权、默认不启用 |
| 非 Windows 令牌降级 | 明文存储风险 | 文档明示；优先在阶段 3 前完成 keyring 评估 |
| 文档漂移 | 调用方按错误默认值使用 | 阶段 1 先修正 README 与代码不一致项 |

未决事项：

1. `Baidu` 门面是否需要在 `close()` 之外支持重连（长时间驻留的服务进程）。
2. `from_token` 是否要支持传入 `Settings` 之外的轻量配置对象，避免 pydantic-settings 读宿主 `.env`。
3. SDK 是否提供同步的「任务取消回调」，让调用方在批量传输中主动中止。
4. 是否把 `bd` 的账户解析逻辑直接暴露为 `resolve_account()` 公开函数。

## 附录 A：调用示例

### A.1 同机 Python 项目复用已登录账户

```python
from baidu_automation import Baidu

with Baidu.from_account("work") as bd:
    for entry in bd.files.list_dir("/apps/autobp").entries:
        print(entry.path, entry.size)
```

### A.2 CI / 容器注入令牌

```python
from baidu_automation import Baidu

with Baidu.from_token(
    token,
    app_name="autobp",
    allow_arbitrary_path=False,
) as bd:
    result = bd.upload.upload_file("D:/data/a.zip", remote_dir="/apps/autobp/backup")
    print(result.path, result.size)
```

### A.3 批量上传与进度

```python
from baidu_automation import Baidu

with Baidu.from_account() as bd:
    outcome = bd.batches.upload_dir(
        "D:/data/photos",
        remote_dir="/apps/autobp/photos",
        concurrency=4,
        progress=lambda event: print(f"{event.percent:.1f}%"),
    )
    for failure in outcome.failures:
        print("失败", failure.source, failure.error)
```

### A.4 非 Python 项目通过 CLI

```bash
bd --json-version 2 files list /apps/autobp --json
```

```bash
bd --json-version 2 upload file D:/data/a.zip --remote /apps/autobp --json
```

### A.5 asyncio 调用方

```python
import asyncio
from baidu_automation import Baidu

async def main() -> None:
    with Baidu.from_account() as bd:
        entries = await asyncio.to_thread(bd.files.list_dir, "/apps/autobp")
        print(len(entries.entries))
```

## 附录 B：公开符号清单（草案）

`src/baidu_automation/__init__.py` 的 `__all__`：

| 类别 | 符号 |
|---|---|
| 门面 | `Baidu` |
| 配置 | `Settings` |
| 模型 | `FileEntry`、`ListResult`、`UserInfo`、`Quota`、`UploadResult`、`DownloadResult`、`UploadProgress`、`DownloadProgress`、`Task`、`TaskStatus`、`TaskType`、`AuthStatus`、`BatchResult` |
| 异常 | `BaiduAutomationError`、`ConfigError`、`AuthenticationError`、`APIError`、`UploadError`、`DownloadError`、`TaskError`、`StorageError`、`NetworkError`、`HTTPError` |
| 版本 | `__version__` |

不导出：`BaiduClient`、各 `*API` 类、`HttpTransport`、`TokenStore`、`TaskStore`、`FileLock`。调用方需要这些说明它正在越过公开边界，应在文档中引导使用 `Baidu`。
