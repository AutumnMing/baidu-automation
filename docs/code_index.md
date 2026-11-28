# 代码功能索引

> 本文由 `code_index` 技能自动扫描生成，扫描范围 `project_root="."`，仅整理索引，不修改业务代码。
> 生成方式：Python `ast` 解析模块文档字符串、类/函数签名与导入关系；行数为物理行数。

## 1. 索引口径

| 项目 | 说明 |
| --- | --- |
| 扫描目录 | `src/baidu_automation/` |
| 排除项 | `.venv/`、`build/`、`*.egg-info/`、`__pycache__/`、各类 cache、`.env`、`.phase0/` |
| 敏感文件 | 未读取 `.env`、`.phase0/token.json`；索引中不出现任何令牌或密钥 |
| 源码规模 | 67 个 `.py` 文件，7577 行 |
| 测试规模 | 50 个 `test_*.py` 文件 |
| 版本 | `baidu-automation` 0.2.0，Python `>=3.13` |

## 2. 包级总览

| 包 | 文件 | 行数 | 核心符号 | 职责 |
| --- | ---: | ---: | --- | --- |
| `cli/` | 12 | 1509 | `app.main` / `run`、8 个命令组、`output` | 参数解析与输出，不发 HTTP、不做业务编排 |
| `services/` | 9 | 1501 | `AuthService`、`BatchService`、`FileService`、`CompressService`、`CompressPipelineService`、`Upload/Download/UserService` | 业务编排、任务记录、并发调度、压缩流水线 |
| `adapters/baidu/` | 9 | 821 | `HttpTransport`、`BaiduClient`、`UploadAdapter`、`DownloadAdapter`、`TokenAuth` | HTTP 传输、重试、上传/下载协议执行 |
| `adapters/sevenzip/` | 2 | 285 | `SevenZipRunner`、`locate_sevenzip` | 本地 7-Zip 执行、进度、取消与校验 |
| `core/` | 8 | 805 | `Settings`、异常体系、`FileLock`、日志脱敏、`ErrorCode` | 基础设施，不依赖业务模块 |
| `storage/` | 5 | 644 | `TokenStore`、`ProfileStore`、`TaskStore`、`StorageMigrator` | 本地持久化（令牌、账户档、任务库） |
| `api/` | 6 | 601 | `OAuthAPI`、`FilesAPI`、`TransferAPI`、`UserAPI`、`BaseAPI` | 官方 HTTP 接口封装 |
| `server/` | 7 | 549 | `create_app`、15 个端点、`TransferRunner` | 可选本地 HTTP 服务 |
| 根目录 | 5 | 539 | `Baidu`（SDK 门面）、`runtime`、`mcp_server` | 公开门面、运行时装配、MCP 入口 |
| `tasks/` | 4 | 323 | `TaskManager`、`Task`、`TaskStatus` / `TaskType`（含 `COMPRESS`） | 任务状态机、跨进程取消与生命周期管理 |
| **合计** | **67** | **7577** | | |

## 3. 模块明细

### 3.1 根目录

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 67 | 公开符号 re-export | 无函数；导出 `Baidu`、`Settings`、异常、数据模型、结果类型 | `sdk`、`core`、`adapters`、`services`、`tasks` |
| `__main__.py` | 8 | `python -m baidu_automation` 入口 | 无 | `cli.app.run` |
| `sdk.py` | 132 | `Baidu` | `from_account(account=None, settings=None, verify=True) -> Baidu`；`from_settings(settings, verify=True)`；`from_token(access_token, settings=None, app_name=None, app_id=None, allow_arbitrary_path=False)`；`close()`；上下文管理器 | `runtime`、`adapters.baidu.client`、各 `services`、`tasks.manager` |
| `runtime.py` | 98 | `build_client`、`build_tasks`、`run_batch`、`_verify_account` | `build_client(settings, verify=None) -> BaiduClient`（临近过期先刷新）；`build_tasks(settings, recover=False) -> TaskManager`；`run_batch(items, worker, max_workers) -> list[tuple[item, Exception｜None]]` | `adapters`、`services`、`storage`、`tasks` |
| `mcp_server.py` | 234 | 14 个 MCP 工具 + `run` | `run(account=None)` 以 stdio 启动；工具均为 `Baidu` 门面的薄封装，破坏性操作需 `confirm=true` | `sdk`、`services.auth_service`、`tasks.states` |

### 3.2 `adapters/`（底层适配层）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 18 | 适配层导出 | 导出 `BaiduClient`、`HttpTransport`、`TokenAuth`、`FileEntry` | 同包 |
| `transport.py` | 252 | `HttpTransport`、`parse_payload` | `request(method, url, params?, data?, files?, headers?, raise_for_status=True) -> httpx.Response`；`stream(...) -> httpx.Response`；`get_json` / `post_json`；`parse_payload(payload) -> dict` | `core.constants`、`core.enums`、`core.exceptions`、`core.logging` |
| `client.py` | 61 | `BaiduClient` | 构造 `(settings=None, access_token=None, transport=None)`；暴露 `files` / `transfer` / `user`；`set_token`、`is_authenticated`、`close()` | 同包 + `api.files` / `api.transfer` / `api.user` |
| `auth.py` | 43 | `TokenAuth` | `access_token` 属性；`is_authenticated`；`set_token(token)`；`clear()`；`require_token() -> str` | `core.exceptions` |
| `models.py` | 86 | `DeviceCodeResponse`、`TokenResponse`、`UserInfo`、`Quota`、`FileEntry` | Pydantic 模型；`FileEntry.is_dir`、`Quota.used_ratio`、`UserInfo.is_svip` | 无项目内依赖 |
| `upload.py` | 163 | `UploadAdapter`、`UploadResult`、`compute_block_md5` | `upload_file(local_path, remote_path, chunk_size=4MB, rtype=1, progress=None) -> UploadResult`；`compute_block_md5(path, chunk_size) -> list[str]` | `api.transfer`、`progress` |
| `download.py` | 154 | `DownloadAdapter`、`DownloadResult`、`DownloadSource` | `download(remote_path, local_path, app_id=None, user_id=None, resume=True, progress=None) -> DownloadResult` | `api.transfer`、`progress`、`core.exceptions` |
| `progress.py` | 44 | `UploadProgress`、`DownloadProgress` | 数据类，`percent` 属性；回调签名 `Callable[[Progress], None]` | 无项目内依赖 |
| `sevenzip/__init__.py` | 17 | 适配层导出 | 导出 `SevenZipRunner`、`SevenZipResult`、`SevenZipCancelled`、`locate_sevenzip` | `sevenzip.runner` |
| `sevenzip/runner.py` | 268 | `SevenZipRunner`、`SevenZipResult`、`locate_sevenzip` | `compress(source, target, format, level, volume_size, password, progress, should_cancel) -> SevenZipResult`；`verify(archive)`；`locate_sevenzip(configured=None) -> Path` | `core.exceptions`、`core.logging` |

### 3.3 `api/`（官方接口封装层）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 9 | 接口层导出 | 导出 `BaseAPI`、`FilesAPI`、`UserAPI` | 同包 |
| `base.py` | 22 | `BaseAPI` | 构造 `(transport, auth)`；`_params(**extra) -> dict` 统一注入 `access_token` | `adapters.baidu.auth` / `transport` |
| `auth.py` | 144 | `OAuthAPI` | `request_device_code(client_id, scope) -> DeviceCodeResponse`；`poll_device_token(client_id, client_secret, device_code) -> TokenResponse｜None`；`exchange_code(client_id, client_secret, code, redirect_uri="oob")`；`refresh(...)` | `adapters.baidu.models` / `transport` |
| `files.py` | 173 | `FilesAPI` | `list_dir(dir_path, order="time", desc=1, start=0, limit=100)`；`list_all(...)`；`probe_path(path)`；`meta(path, dlink=False)`；`search(key, dir_path=None, category=None, recursion=1)`；`create_dir(path, rtype=0)`；`file_manager(opera, filelist, ondup=None, async_mode=0)`；`rename` / `move` / `copy` / `delete` | `adapters.baidu.models`、`api.base` |
| `transfer.py` | 223 | `TransferAPI`、`DownloadStream` | `precreate(path, size, block_list, isdir=0, rtype=1)`；`locate_upload(path, uploadid) -> host`；`upload_part(host, path, uploadid, partseq, data)`；`create_file(...)`；`rapid_upload(host, path, data, ondup="fail")`；`get_dlink(path)`；`open_download(path, app_id=None, user_id=None, start=None) -> DownloadStream` | `api.base`、`adapters.baidu.transport` |
| `user.py` | 30 | `UserAPI` | `uinfo() -> UserInfo`；`quota() -> Quota` | `api.base`、`models` |

### 3.4 `cli/`（命令行层）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 0 | — | — | — |
| `app.py` | 165 | 主程序与全局选项 | `main(--version, --verbose, --account, --json-version)`；子命令 `serve`、`mcp`、`config show`、`config check`、`version`；`run()` 为控制台入口 | 各命令模块、`core`、`server`、`mcp_server`、`storage.migrator` |
| `account.py` | 126 | `account` 命令组 | `list --json`、`current`、`use <alias>`、`rename <old> <new>`、`remove <alias> --purge --yes` | `cli.deps`、`storage.profile_store` / `token_store` |
| `auth.py` | 191 | `auth` 命令组 | `login --code --force`（设备码或授权码）；`status --remote`；`logout` | `services.auth_service`、`services.file_service`、`storage` |
| `files.py` | 177 | `files` 命令组 | `list`、`search`、`info`、`mkdir`、`rename`、`move`、`copy`、`delete` | `services.file_service` |
| `upload.py` | 130 | `upload` 命令组 | `file <local> --remote --name --overwrite --json`；`dir <local> --remote --overwrite --concurrency` | `services.batch_service` |
| `download.py` | 137 | `download` 命令组 | `file <remote> --local --name --no-resume --json`；`dir <remote> --local --no-resume --concurrency` | `services.batch_service`、`download_service` |
| `task.py` | 147 | `task` 命令组 | `list --status --limit`、`show <id>`、`cancel <id>`、`resume <id>`；压缩任务拒绝 `resume` | `services.upload/download_service`、`tasks` |
| `compress.py` | 258 | `compress` 命令组 | `dir <local> --output --format --level --volume-size --password-env/--password-prompt --overwrite --delete-source --yes --upload --remote --upload-overwrite --json` | `services.compress_service`、`services.compress_pipeline`、`services.batch_service` |
| `user.py` | 59 | `user` 命令组 | `info --json`、`quota --json` | `services.user_service` |
| `deps.py` | 41 | `current_settings`、`format_bytes` | 从 Typer 上下文取配置，兜底全局单例 | `runtime`、`cli.output` |
| `output.py` | 78 | JSON 输出状态机 | `configure(json_version)`；`bind_json(enabled)`；`emit_json(data)`；`emit_error(exc)`；schema 1 保持历史形状，schema 2 用统一外壳 | `core.exceptions` |

### 3.5 `core/`（基础设施）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 27 | 核心导出 | 导出 `Settings`、异常 | `config`、`exceptions` |
| `config.py` | 279 | `Settings`、账户解析、压缩默认值 | `normalize_account(account) -> str`；`read_active_profile(dir) -> str｜None`；`resolve_account(account, settings) -> str`；`resolve_account` 优先级为命令行 > 环境变量 > active_profile > default；`get_settings()` / `reset_settings()` | `pydantic-settings`、`platformdirs`、`constants` |
| `constants.py` | 55 | 常量 | 域名、OAuth 路径、`APP_DIR_TEMPLATE`、`DEFAULT_ACCOUNT`、`ACCOUNT_ALIAS_PATTERN`、`SENSITIVE_KEYS` 等 | 无 |
| `enums.py` | 91 | `ErrorCode`、`describe_error` | `describe_error(errno) -> str`；只收录语义稳定的公共错误码 | 无 |
| `exceptions.py` | 140 | 异常体系 | 基类 `BaiduAutomationError`；`ConfigError`、`AuthenticationError`、`APIError`、`UploadError`、`DownloadError`、`TaskError`、`StorageError`、`NetworkError`、`HTTPError`；`error_code(exc) -> str` | 无 |
| `lock.py` | 89 | `FileLock`、`LockTimeout` | 构造 `(path, timeout=30.0, poll_interval=0.05)`；上下文管理器；Windows 用 `msvcrt.locking`，其他平台 `fcntl.flock` | `core.exceptions` |
| `logging.py` | 84 | 日志与脱敏 | `redact(text) -> str`；`setup_logging(level, log_file=None, colorize=None, account=None)`；`get_logger()` | `core.constants` |
| `process.py` | 40 | 进程存活检测 | `pid_alive(pid) -> bool`；Windows 走 `ctypes.WinDLL` | 无 |

### 3.6 `services/`（业务编排层）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 0 | — | — | — |
| `auth_service.py` | 197 | `AuthService`、`AuthStatus` | `login_device(on_device_code=None) -> TokenData`；`login_code(code, redirect_uri="oob")`；`load_token()`；`ensure_valid(refresh_before=24h)`；`refresh(previous=None)`；`status() -> AuthStatus`；`logout()` | `api.auth`、`storage.token_store`、`core.lock` |
| `batch_service.py` | 389 | `BatchService`、`BatchResult`、`BatchItemResult` | `upload_file(...) -> BatchItemResult`；`upload_dir(local_dir, remote_dir=None, overwrite=False, concurrency=None, progress=None, on_plan=None) -> BatchResult`；`download_file(...)`；`download_dir(...)`；`run_upload_task` / `run_download_task` 供任务恢复 | `services.*`、`tasks.manager`、`runtime.run_batch` |
| `compress_service.py` | 326 | `CompressService`、`CompressResult`、`CompressItemResult`、`CompressProgress` | `scan(source_dir) -> list[Path]`；`compress_dir(source_dir, output_dir=None, format=None, level=None, volume_size=None, password=None, overwrite=False, delete_source=False, progress=None, should_cancel=None) -> CompressResult`；`delete_source(item)` | `adapters.sevenzip`、`tasks.manager` |
| `compress_pipeline.py` | 161 | `CompressPipelineService`、`CompressUploadResult`、`CompressUploadItem` | `run(source_dir, output_dir=None, remote_dir=None, ..., overwrite=False, upload_overwrite=False, delete_source=False, compress_progress=None, upload_progress=None, should_cancel=None) -> CompressUploadResult` | `compress_service`、`batch_service` |
| `download_service.py` | 110 | `DownloadService` | `download_file(remote_path, local_dir=None, name=None, resume=True, progress=None) -> DownloadResult`；`download_dir(remote_dir, local_dir, resume=True, progress=None) -> list[DownloadResult]`；`local_path(...)` | `adapters.baidu.download` |
| `file_service.py` | 212 | `FileService`、`ScopeProbe`、`PathScope`、`ListResult` | `list_tree(path=None, dirs_only=False, max_depth=None, order="time", desc=True, page_size=1000) -> ListResult`；`list_dir(...)`；`search(...)`；`info` / `mkdir` / `rename` / `move` / `copy` / `delete`；`probe_scope() -> ScopeProbe` | `adapters.baidu.client`、`core.enums` |
| `upload_service.py` | 87 | `UploadService` | `upload_file(local_path, remote_dir=None, name=None, overwrite=False, progress=None) -> UploadResult`；`target_path(...)`；`chunk_size` 属性（普通 4 MB / 会员 16 MB / 超会 32 MB） | `adapters.baidu.upload` |
| `user_service.py` | 19 | `UserService` | `info() -> UserInfo`；`quota() -> Quota` | `adapters.baidu.client` |

### 3.7 `storage/`（持久化层）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 0 | — | — | — |
| `migrator.py` | 72 | `StorageMigrator` | `migrate(settings)`：把旧版根目录 `token.dat` / `tasks.db*` 迁入 `profiles/default/`，幂等且不覆盖目标 | `core.config` / `constants` / `logging` |
| `profile_store.py` | 237 | `ProfileStore`、`ProfileMeta` | `list()`；`load(alias)`；`save(meta)`；`bind(alias, uk, baidu_name="", app_name="", force=False)`；`rename(old, new)`；`remove(alias, purge=False)`；`active()` / `set_active(alias)` | `core` |
| `task_store.py` | 166 | `TaskStore` | `default(settings=None)`；`initialize()`；`add(task)`；`update(task)`；`get(task_id)`；`list(status=None, limit=50)`；每次操作独立连接，SQLite WAL | `tasks.models` / `states` |
| `token_store.py` | 169 | `TokenStore`、`TokenData` | `default(settings=None)`；`load()`；`save(data)`；`clear()`；`exists()`；Windows 使用 DPAPI，其他平台降级为 0600 明文 | `core.config` / `exceptions` |

### 3.8 `tasks/`（任务管理层）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 24 | 模型导出 | 只导出 `models` / `states`；不导入 `manager`，避免循环导入 | `models`、`states` |
| `states.py` | 52 | `TaskStatus`、`TaskType`、`can_transition` | `TaskType` 含 `UPLOAD` / `DOWNLOAD` / `COMPRESS`；`can_transition(current, target) -> bool`；`is_terminal(status) -> bool` | 无 |
| `models.py` | 56 | `Task` | `is_terminal`、`percent`、`to_dict() -> dict` | `states` |
| `manager.py` | 191 | `TaskManager` | `create(type, source, target, size=0)`；`update(task)`；`transition(...)`；`start` / `complete` / `fail` / `pause`；`cancel(task_id)`（跨进程标记）；`cancel_event(task_id)`；`is_cancelled(task)`；`recover()`；`resume(task_id)` | `storage.task_store`、`core.process` |

### 3.9 `server/`（可选 HTTP 服务）

| 文件 | 行数 | 主要符号 | 关键接口（入参 → 输出） | 依赖 |
| --- | ---: | --- | --- | --- |
| `__init__.py` | 10 | 服务导出 | 导出 `create_app` | `server.app` |
| `app.py` | 134 | `create_app` | `create_app(settings=None, baidu_factory=None, runner=None) -> FastAPI`；统一异常处理 | `sdk`、`server.routes` / `deps` / `executor` |
| `auth.py` | 20 | `verify_token` | 校验 `Authorization: Bearer <BD_SERVER_TOKEN>` | 无 |
| `deps.py` | 41 | `get_baidu`、`get_tasks`、`resolve_settings` | 按 `X-BD-Account` 解析账户；请求结束后关闭客户端 | `runtime`、`sdk`、`tasks.manager` |
| `executor.py` | 111 | `TransferRunner` | `submit(base_settings, account, job) -> task_id`；线程池执行上传/下载并写入任务库；`close()` | `sdk`、`services.*` |
| `models.py` | 76 | 请求/响应模型 | `Mkdir/Rename/Move/Copy/Delete/TransferRequest`、`TransferCreated`、`ErrorResponse` | 无 |
| `routes.py` | 157 | 15 个端点 | 见「HTTP 端点索引」 | `server.auth` / `deps` / `executor`、`services` |

## 4. 公开 API 边界

`baidu_automation/__init__.py` 只导出稳定符号，其他模块属于内部实现：

| 类别 | 符号 |
| --- | --- |
| 入口 | `Baidu` |
| 配置 | `Settings` |
| 数据模型 | `FileEntry`、`UserInfo`、`Quota`、`Task`、`TaskStatus`、`TaskType`（含 `COMPRESS`） |
| 结果类型 | `UploadResult`、`DownloadResult`、`BatchResult`、`BatchItemResult`、`ListResult`、`AuthStatus` |
| 进度 | `UploadProgress`、`DownloadProgress` |
| 异常 | `BaiduAutomationError` 及其子类 |

`adapters/`、`api/`、`services/`、`storage/`、`tasks/` 均不承诺稳定，外部项目不应直接依赖。

## 5. CLI 命令索引

| 命令组 | 子命令 |
| --- | --- |
| `bd` | `version`、`serve`、`mcp`、`config show`、`config check` |
| `bd auth` | `login`、`status`、`logout` |
| `bd account` | `list`、`current`、`use`、`rename`、`remove` |
| `bd user` | `info`、`quota` |
| `bd files` | `list`、`search`、`info`、`mkdir`、`rename`、`move`、`copy`、`delete` |
| `bd upload` | `file`、`dir` |
| `bd download` | `file`、`dir` |
| `bd compress` | `dir` |
| `bd task` | `list`、`show`、`cancel`、`resume` |

## 6. HTTP 端点索引

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/auth/status` | 本地认证状态 |
| GET | `/user/info` | 账号信息 |
| GET | `/user/quota` | 容量 |
| GET | `/files` | 列出目录（`recursive`、`dirs_only`、`depth`、`limit`） |
| GET | `/files/search` | 关键词搜索 |
| GET | `/files/info` | 文件详情 |
| POST | `/files/mkdir` | 创建目录 |
| POST | `/files/rename` | 重命名 |
| POST | `/files/move` | 移动 |
| POST | `/files/copy` | 复制 |
| DELETE | `/files` | 删除（进入回收站） |
| POST | `/transfers` | 创建上传/下载任务，返回 202 + `task_id` |
| GET | `/tasks` | 任务列表 |
| GET | `/tasks/{task_id}` | 任务详情 |
| POST | `/tasks/{task_id}/cancel` | 取消任务 |

## 7. MCP 工具索引

| 分类 | 工具 |
| --- | --- |
| 查询 | `list_files`、`search_files`、`file_info`、`auth_status` |
| 文件管理 | `mkdir`、`rename`、`move`、`copy`、`delete_files` |
| 传输 | `upload_file`、`download_file` |
| 任务 | `list_tasks`、`get_task`、`cancel_task` |

`delete_files` 必须显式传 `confirm=true`；`upload_file` 的 `overwrite=true` 会覆盖同名远端文件。

## 8. 测试索引

| 目录 | 覆盖内容 |
| --- | --- |
| `tests/unit/adapters/` | `transport`、`client`、`upload`、`download`、`sevenzip` |
| `tests/unit/api/` | `auth`、`files`、`download`、`user` |
| `tests/unit/cli/` | `auth_login`、`auth`、`account`、`files`、`upload`、`download`、`compress`、`task`、`user`、`serve`、`batch`、`json_contract`、`verify_account` |
| `tests/unit/services/` | `auth`、`batch`、`compress`、`compress_pipeline`、`file`、`download`、`upload`、`user` |
| `tests/unit/storage/` | `token_store`、`task_store`、`profile_store`、`profile_paths`、`migrator` |
| `tests/unit/tasks/` | `states`、`manager` |
| `tests/unit/server/` | `server`、`executor` |
| `tests/unit/`（根） | `config`、`exceptions`、`lock`、`logging`、`process`、`main`、`public_api`、`sdk`、`mcp_server`、`cli` |
| `tests/integration/` | 真实账号端到端，未登录自动跳过 |

## 9. 维护说明

- 本文为快照，代码变更后应重新运行 `code_index` 更新。
- 索引只描述结构，不评价实现质量，也不构成修改建议。
- 新增模块时请同步更新对应包的小节与包级统计。
