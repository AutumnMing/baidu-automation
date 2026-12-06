# 多账户隔离设计

> 状态：已实现 P0/P1 与 P2 主体；profile 级配置覆盖、keyring 评估延期
> 适用版本：0.1.0 之后
> 相关文档：[ARCHITECTURE.md](../../ARCHITECTURE.md)、[设备码授权.md](device-code-auth.md)

## 1. 结论

当前版本**不支持多账户隔离**。它只支持"登录时指定授权哪个百度账号"，登录后本地只保留一份账号状态，再次登录会覆盖前一份。

本文给出以 profile(账户配置档)目录为核心的隔离方案：每个账号一个独立目录，令牌、任务库、日志、配置覆盖互不共享；CLI 通过 `--account` 或环境变量 `BD_ACCOUNT` 选择账户，缺省账户保持现有行为并自动迁移旧数据。

### 实施状态

| 阶段 | 状态 | 交付内容 |
|---|---|---|
| P0 | ✅ 已实现 | 账户目录、`--account` / `BD_ACCOUNT`、旧数据自动迁移、存储层隔离 |
| P1 | ✅ 已实现 | `bd account` 命令组、登录身份绑定与调用前校验、日志分目录、`download_root` |
| P2 | 部分实现 | 令牌刷新文件锁、`tasks.owner_pid` 与安全恢复已完成；profile 级 `config.toml` 覆盖与 keyring 评估延期 |

## 2. 目标与非目标

### 2.1 目标

1. 同一台机器上可同时保存 N 个百度账号的授权，互不覆盖。
2. 任一命令明确作用于某一个账户，不存在"悄悄用了另一个账号的令牌"的路径。
3. 任务记录、续传状态、日志按账户隔离，`task resume` 不可能跨账户。
4. 不同账户可同时运行多个进程，不互相破坏令牌与任务状态。
5. 不传 `--account` 时行为与当前版本一致，旧数据自动迁移。

### 2.2 非目标

1. 不实现"同一进程内并发操作多个账户"；账户是进程级上下文。
2. 不实现账户间的数据同步、共享或代理转发。
3. 不改变 OAuth 本身的能力边界（`refresh_token` 一次性、30 天有效期等约束不变）。
4. 不引入服务端或数据库服务，仍为本地单机工具。

## 3. 现状分析

### 3.1 账户相关状态一览

| 维度 | 现状 | 代码位置 |
|---|---|---|
| 令牌 | 固定单文件 `<user_config_dir>/token.dat` | [token_store.py:57](../../src/baidu_automation/storage/token_store.py:57) |
| 任务库 | 固定单库 `<user_config_dir>/tasks.db` | [task_store.py:41](../../src/baidu_automation/storage/task_store.py:41) |
| 任务模型 | 无账户字段 | [models.py:15](../../src/baidu_automation/tasks/models.py:15) |
| 任务恢复 | 用当前令牌续传库中任意任务 | [task.py:92](../../src/baidu_automation/cli/task.py:92) |
| 本地续传 | 默认落 cwd，按本地文件大小判断 | [download_service.py:79](../../src/baidu_automation/services/download_service.py:79) |
| 日志 | 无账户上下文 | [logging.py](../../src/baidu_automation/core/logging.py) |
| 配置 | `app_name` / `app_dir` 为进程级 | [config.py:75](../../src/baidu_automation/core/config.py:75) |

### 3.2 具体问题

1. **覆盖**：`auth login` 成功后 `TokenStore.default()` 固定写同一路径，前一个账号的令牌被覆盖；`logout` 删除唯一令牌。
2. **跨账户续传**：`tasks.db` 不区分账户，`bd task resume <id>` 会用**当前**令牌去续传任务表中任意记录。若该记录属于另一个账号，表现为"路径不存在 / 权限错误"，极端情况下（路径同名）会写入错误账号的远端目录。
3. **本地文件串号**：下载续传以本地已存在文件的大小为起点，A 账号下载一半的同名文件会被 B 账号接着写。
4. **刷新竞态**：`AuthService.refresh()` 失败时直接 `store.clear()`。两个进程同账户并发刷新时，失败的一方会把成功一方刚写入的令牌删掉（[auth_service.py:134](../../src/baidu_automation/services/auth_service.py:134)）。
5. **任务恢复竞态**：`build_tasks(recover=True)` 会把所有 RUNNING 任务标为 PAUSED，包括另一个进程正在跑的任务（[deps.py:39](../../src/baidu_automation/cli/deps.py:39) 注释已承认该风险）。

### 3.3 现有可行做法

`user_config_dir` 是 `BD_` 前缀的配置项，因此不修改代码也能做到粗隔离：

```bash
BD_USER_CONFIG_DIR="$HOME/.config/baidu-automation-work" bd auth login --code
BD_USER_CONFIG_DIR="$HOME/.config/baidu-automation-work" bd files list
```

令牌与任务库会跟随该变量隔离，本地下载目录仍需用户自行指定。这是过渡手段，缺少账户概念、切换体验、防错账号校验与并发安全，因此正式方案仍需实现。

## 4. 方案比较

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **A. 目录级 profile(账户配置档)** | 每账户一个目录，内含 `token.dat`、`tasks.db`、日志、配置覆盖 | 隔离是结构性的，不依赖每条 SQL 都记得过滤；存储层改动小；可整体备份/删除；不同 profile 天然可并发 | 切换账户不能复用已加载的令牌（每次仍是一个进程，无实质影响）；跨账户统计需遍历目录 |
| **B. 单文件多条目** | `token.dat` 存 `{alias: token}`，`tasks` 表加 `account` 列 | 全局视图方便；切换无需重新加载 | 令牌文件需加锁；所有查询必须加 `WHERE account=?`，漏一处即跨账户；删除/备份单账户困难 |
| **C. 多安装 / 多容器** | 每账户一份代码或一个容器 | 隔离最彻底 | 升级、分发、脚本路径全部翻倍，不适合本地 CLI |

**选择 A。** 关键理由：B 方案的隔离正确性依赖"每一处读写都记得过滤"，这是不可验证的；A 方案把正确性交给文件系统路径，只要存储层的默认路径正确，其余代码无需感知账户。

## 5. 总体设计

```text
CLI 根回调
  ├─ 解析账户: --account > BD_ACCOUNT > active_profile > default
  ├─ 解析 profile 目录: <user_config_dir>/profiles/<alias>
  ├─ 迁移旧数据(幂等)
  └─ Settings.with_account(alias) ──> ctx.obj
                                          │
        ┌─────────────────────────────────┼──────────────────────────┐
        ▼                                 ▼                          ▼
   TokenStore                     TaskStore                   ProfileStore
   profile/token.dat              profile/tasks.db            profile/profile.toml
        │                                 │                          │
     AuthService                    TaskManager              身份绑定/校验
```

账户是**进程级**上下文：一次命令只操作一个账户，进程内不切换。

## 6. 详细设计

### 6.1 目录布局

```text
<user_config_dir>/                        # 默认 platformdirs, 可用 BD_USER_CONFIG_DIR 覆盖
├── active_profile                        # 可选: 默认账户别名, 缺省 default
├── profiles/
│   ├── default/                          # 不传 --account 时使用, 兼容旧行为
│   │   ├── token.dat                     # DPAPI 加密, 每账户独立
│   │   ├── tasks.db                      # SQLite + WAL, 每账户独立
│   │   ├── profile.toml                  # 身份绑定与元数据
│   │   ├── config.toml                   # 可选: 该账户的配置覆盖(不含密钥)
│   │   └── token.lock                    # 令牌刷新互斥锁
│   └── work/
│       └── ...
├── logs/
│   ├── default/bd.log                    # 日志放在 profiles 之外, 见 6.8
│   └── work/bd.log
└── token.dat / tasks.db                  # 旧版本遗留, 迁移后删除
```

日志不放进账户目录：当前进程会长期持有日志文件句柄，在 Windows 上会导致该目录无法重命名或删除，`bd account rename/remove` 因此失败。

`profile.toml` 示例：

```toml
alias = "work"
uk = 123456789
baidu_name = "示例账号"
app_name = "autobp"
created_at = "2026-11-15T20:30:00"
updated_at = "2026-11-15T20:30:00"
```

### 6.2 配置层

`Settings` 增加账户字段与派生属性：

```python
DEFAULT_ACCOUNT = "default"
ALIAS_PATTERN = r"^[a-z0-9][a-z0-9_-]{0,31}$"

class Settings(BaseSettings):
    account: str | None = None          # 环境变量 BD_ACCOUNT

    @property
    def profile_name(self) -> str:
        """账户别名, 未指定时为 default."""
        return self.account or DEFAULT_ACCOUNT

    @property
    def profile_dir(self) -> Path:
        """该账户的配置目录."""
        return self.user_config_dir / "profiles" / self.profile_name

    def with_account(self, account: str | None) -> Settings:
        """返回指定账户的配置副本, 不修改全局单例."""
        return self.model_copy(update={"account": account})
```

要点：

1. **别名校验**：只允许 `[a-z0-9_-]`，长度 1–32，必须在构造路径前校验。否则 `--account ../../x` 会造成路径穿越；Windows 大小写不敏感，统一转小写后再落盘。`model_copy` 不会重新执行校验器，因此校验必须放在独立的 `parse_account()` 中显式调用。
2. **不接受路径**：`--account` 只接受别名，不接受绝对路径；需要自定义目录时使用 `BD_USER_CONFIG_DIR`。
3. **配置优先级**：`命令行 > 环境变量 > profile/config.toml > .env > config/default.toml > 代码默认值`。
4. **实现约束**：`settings_customise_sources()` 在实例化前调用，拿不到实例属性。因此账户与 profile 目录需要在模块级 `resolve_profile()` 中解析（依次读 `BD_ACCOUNT`、`active_profile`、默认值），再把该路径传给 `TomlConfigSettingsSource`。不要在 `settings_customise_sources` 内部调用 `get_settings()`，会递归。
5. **凭据仍为应用级**：`app_key` / `app_secret` 属于开放平台应用，多个百度账号通常共用一个应用。密钥不写入 `profile.toml`。若某账户确实属于另一个应用，P2 再评估系统密钥环(keyring)支持。

### 6.3 存储层

改动集中在两个 `default()` 工厂：

```python
class TokenStore:
    @classmethod
    def default(cls, settings: Settings | None = None) -> TokenStore:
        settings = settings or get_settings()
        return cls(settings.profile_dir / "token.dat")

class TaskStore:
    @classmethod
    def default(cls, settings: Settings | None = None) -> TaskStore:
        settings = settings or get_settings()
        return cls(settings.profile_dir / "tasks.db")
```

新增 `storage/profile_store.py`：

```python
class ProfileMeta(BaseModel):
    alias: str
    uk: int = 0
    baidu_name: str = ""
    app_name: str = ""
    created_at: str = ""
    updated_at: str = ""

class ProfileStore:
    """账户元数据的读写与枚举."""

    def __init__(self, root: Path) -> None: ...
    def load(self, alias: str) -> ProfileMeta | None: ...
    def save(self, meta: ProfileMeta) -> None: ...
    def bind(self, alias: str, *, uk: int, baidu_name: str, force: bool = False) -> ProfileMeta: ...
    def list(self) -> list[ProfileMeta]: ...
    def remove(self, alias: str, *, purge: bool = False) -> None: ...
```

`TokenData` 可选增加 `uk` 字段（`extra="ignore"` 保证旧文件可读），用于"令牌文件与账户档错配"的兜底校验；权威绑定仍以 `profile.toml` 为准。

### 6.4 CLI 接口

根命令增加全局选项：

```bash
bd --account work auth login --code
bd -a work files list
BD_ACCOUNT=work bd upload file ./a.zip /apps/autobp
```

顺序要求：根回调上的 `-a` 必须写在子命令之前（Typer 的限制）。若希望支持 `bd auth login -a work` 这种写法，P1 提供一个共享装饰器，把 `--account` 加到各叶子命令的参数上；这会改动所有命令签名，因此不放进 P0。

新增 `account` 命令组：

| 命令 | 行为 |
|---|---|
| `bd account list` | 列出别名、uk、百度账号名、令牌状态、是否默认 |
| `bd account current` | 显示当前进程生效的账户与 profile 目录 |
| `bd account use <alias>` | 写入 `active_profile` |
| `bd account remove <alias>` | 删除 `token.dat` 与 `profile.toml`（注销该账户档），保留 `tasks.db`；日志在 `logs/` 下独立存放，不受影响。`--purge` 才删除整个账户目录，需二次确认 |
| `bd account rename <old> <new>` | 重命名目录并同步 `profile.toml`；`active_profile` 指向旧名时一并更新 |

所有命令组共用 `current_settings(ctx)`；根回调必须把 `ctx.obj` 设为 `with_account(...)` 的副本，不能保留全局单例，否则 `-a` 会被静默忽略。

输出调整：

- `bd auth status` 增加 `账户 : work (uk=...)` 与 `配置目录 : ...`；
- `bd config show` 增加 `account`、`profile_dir`；
- `bd config check` 在账户已绑定但令牌缺失时给出针对性提示。

### 6.5 登录与身份绑定

`auth login` 流程增加三步：

1. 解析并校验别名，创建 `profile_dir`；
2. 完成 OAuth（设备码或授权码），拿到令牌；
3. 调 `UserService.info()` 取 `uk`、`baidu_name`，写入 `profile.toml`。

冲突规则：

- 别名未被占用：直接绑定；
- 别名已绑定同一 `uk`：更新 `updated_at` 后覆盖令牌；
- 别名已绑定其他 `uk`：拒绝并提示 `--force`，避免把工作账号的令牌写进个人账户档。

网络失败导致步骤 3 无法完成时，令牌照常保存，`profile.toml` 中 `uk = 0` 表示未绑定；下次 `bd auth status --remote` 或首次校验时补齐。

**防跨账户校验**：`build_client()` 在首次联网时比对 `uinfo().uk` 与 `profile.toml` 的 `uk`，不一致抛 `AuthenticationError`。进程内缓存结果，一次命令最多多一个轻量请求。新增配置 `verify_account = true` 可关闭（例如离线调试）。

```python
def build_client(settings: Settings) -> BaiduClient:
    service = AuthService(settings)
    try:
        token = service.ensure_valid()
        client = BaiduClient(settings, access_token=token.access_token)
    finally:
        service.close()
    if settings.verify_account:
        _verify_account_binding(client, settings)  # 失败时 client.close() 并抛错
    return client
```

### 6.6 任务与续传

- `tasks.db` 位于 profile 目录内，任务隔离是结构性的，`TaskStore` 的 SQL 不需要改动。
- `Task` 模型暂不加 `account` 字段；若未来需要跨账户统计，由上层遍历各 profile 的库实现。
- `task list` / `task show` / `task resume` 自动只看到当前账户的任务。
- 本地续传：新增 `download_root: Path | None` 配置。设置后下载目标解析为 `<download_root>/<profile_name>/<相对路径>`；显式 `--local` 始终优先，保持现有语义。
- 上传任务的 `source` 是本地路径，天然与账户无关，但任务记录随 profile 隔离，`task resume` 不会跨账户重传。

### 6.7 并发控制

**令牌刷新互斥**：

```text
with FileLock(profile_dir / "token.lock"):
    data = store.load()
    if now < data.expires_at - refresh_before:
        return data                     # 已被其他进程刷新, 直接复用
    refresh_token_snapshot = data.refresh_token
    try:
        token = oauth.refresh(...)
    except ...:
        # 只有磁盘上的 refresh_token 仍是本次尝试的值时才清除,
        # 避免误删其他进程刚写入的新令牌
        if store.load().refresh_token == refresh_token_snapshot:
            store.clear()
        raise
    store.save(...)
```

锁的实现优先使用标准库（Windows `msvcrt.locking`、POSIX `fcntl.flock`），封装为 `core/lock.py`，避免新增依赖；若跨平台细节过多，再引入 `filelock`。

**任务恢复**：`tasks` 表增加 `owner_pid INTEGER NOT NULL DEFAULT 0`（幂等 `ALTER TABLE` 迁移）。`TaskManager.start()` 写入当前 PID；`recover()` 只清理 `owner_pid = 0` 或进程已不存在的 RUNNING 任务。跨平台存活检查：POSIX 用 `os.kill(pid, 0)`，Windows 用 `ctypes` 调用 `OpenProcess`。

**账户级互斥**（可选，P2）：`bd account remove` 与正在运行的进程之间用 `profile_dir/.lock` 协调，避免删除正在使用的目录。

### 6.8 日志

现状：CLI 只调用 `setup_logging(level)` 输出到控制台，`log_file` 参数虽已存在但仅测试使用，没有落盘日志。

目标：

- CLI 启用落盘日志，路径为 `<user_config_dir>/logs/<账户>/bd.log`，每账户独立轮转；
  不放在 `profiles/<账户>/` 内，避免日志句柄阻塞账户目录的重命名与删除；
- 通过 `logger.configure(extra={"account": name})` 注入账户字段，格式中增加 `{extra[account]}`，便于事后区分账户；
- 直接调用 `setup_logging()` 且不传 `log_file` 的代码（测试）行为不变。

### 6.9 旧数据迁移

在根回调中调用 `StorageMigrator.migrate(settings)`，幂等：

1. 若 `<user_config_dir>/token.dat` 存在且 `profiles/default/token.dat` 不存在 → 移动（先复制再删除，失败时保留源文件并报错）；
2. `tasks.db` 及 `tasks.db-wal`、`tasks.db-shm` 同样处理；
3. 两者都存在时不覆盖旧文件，打印一次警告并建议手工确认；
4. 迁移成功后写 `<user_config_dir>/.migrated-v2` 标记，避免每次启动重复检查；
5. 只做自动迁移，不提供单独的 `account migrate` 命令：根回调会在任何子命令前完成迁移，单独命令无法在迁移前观察旧数据；冲突场景通过警告与 README 排查表处理。

旧数据按定义属于 `default` 账户，因此即使当前命令指定了其他账户，迁移仍应执行。

### 6.10 错误与边界

| 场景 | 行为 |
|---|---|
| 别名为空或含非法字符 | `ConfigError`，提示允许的字符集 |
| 别名大小写不同 | 统一转小写，视为同一账户 |
| 指定的账户不存在 | 读操作报"账户不存在, 请先 bd auth login -a X"；`account remove` 报错 |
| 账户目录不可写 | `StorageError`，保留原始 `OSError` 信息 |
| 删除当前默认账户 | 允许；`active_profile` 重置为 `default` |
| 令牌绑定的 uk 与账户档不符 | `AuthenticationError`，提示重新登录或使用正确账户 |
| `profile.toml` 损坏 | 视为未绑定，允许重新登录修复；不阻断登录流程 |
| 目录里只有 `logs/` | 不算账户：`bd account list` 与 `bd account use` 都忽略，避免日志目录污染账户列表 |
| DPAPI 文件跨机器拷贝 | 解密失败，提示"请在该机器重新登录"（现有行为不变） |

## 7. 向后兼容

- 不传 `--account`、未设置 `BD_ACCOUNT`、无 `active_profile` 时，等价于 `default`，路径经迁移后与旧版数据一致。
- `TokenStore` / `TaskStore` 的构造函数签名不变，仅 `default()` 的路径变化；测试中显式传路径的用例不受影响。
- `auth login` 输出的令牌路径会变化，README 与端到端脚本需同步。
- 环境变量新增 `BD_ACCOUNT`、`BD_VERIFY_ACCOUNT`、`BD_DOWNLOAD_ROOT`；`tests/conftest.py` 的 `BD_ENV_KEYS` 必须补充，防止本机配置泄漏进测试。

## 8. 实施计划

### P0：可用隔离（核心）

| 步骤 | 内容 | 文件 |
|---|---|---|
| 1 | 常量与别名校验 | `core/constants.py` |
| 2 | `account` / `profile_dir` / `with_account`；模块级 `resolve_profile()` | `core/config.py` |
| 3 | 两个 `default()` 改指向 profile 目录 | `storage/token_store.py`、`storage/task_store.py` |
| 4 | 根选项 `--account`、`ctx.obj` 装配、旧数据迁移 | `cli/app.py`、新增 `storage/migrator.py` |
| 5 | 登录/状态/登出回显账户 | `cli/auth.py` |
| 6 | 单元测试与夹具更新 | `tests/conftest.py`、`tests/unit/...` |

P0 完成后即可安全地保存并切换多个账号，任务与令牌不串。

### P1：日常可用

| 步骤 | 内容 | 文件 |
|---|---|---|
| 7 | `ProfileStore` 与 `bd account` 命令组 | 新增 `storage/profile_store.py`、`cli/account.py` |
| 8 | 登录后身份绑定、`build_client` 校验 | `services/auth_service.py`、`cli/deps.py` |
| 9 | 日志按账户分文件 | `core/logging.py`、`cli/app.py` |
| 10 | `download_root` 配置与路径解析 | `core/config.py`、`services/download_service.py` |
| 11 | 文档更新 | `README.md`、`ARCHITECTURE.md` |

### P2：并发与多应用

| 步骤 | 内容 | 文件 |
|---|---|---|
| 12 | 令牌刷新文件锁与竞态修复 | 新增 `core/lock.py`、`services/auth_service.py` |
| 13 | `tasks.owner_pid` 迁移与安全恢复 | `storage/task_store.py`、`tasks/manager.py` |
| 14 | profile 级 `config.toml` 覆盖 `app_name` 等（延期） | `core/config.py` |
| 15 | 多应用凭据（keyring）评估（延期） | 待定 |

> 延期说明：`settings_customise_sources()` 在实例化前调用，拿不到命令行指定的账户；
> 要做正确的优先级（命令行 > 环境变量 > profile 配置）需要重构配置装配流程，
> 不适合与本次隔离改造一起落地。当前账户级差异可通过环境变量按需覆盖。

## 9. 验收与测试

### 9.1 单元测试

1. 两个账户先后 `login` 写入不同 `token.dat`，互不覆盖；
2. `TaskStore.default()` 随账户解析到不同路径，`task list` 结果不交叉；
3. 非法别名（`../x`、`-x`、含中文或空格、超长、空串）被拒绝；`Work` 被规范化为 `work`；
4. `--account` > `BD_ACCOUNT` > `active_profile` > `default` 的优先级；
5. 迁移：旧令牌与任务库被移动到 `profiles/default/`，重复执行幂等；
6. 登录绑定冲突：同别名不同 `uk` 被拒绝，`--force` 可覆盖；
7. 校验失败：`uinfo().uk` 与绑定不一致时抛出 `AuthenticationError`；
8. `download_root` 拼接包含账户子目录，显式 `--local` 优先。

### 9.2 集成与端到端

- 路径隔离不需要第二个真实账号：两个 profile 各写一份桩令牌与任务记录，验证互不覆盖即可；
- 真实账号集成测试保持现有形式，只验证 `default` 账户流程未回归；
- `scripts/e2e_check.py` 增加 `--account` 参数，默认 `default`，保证已有流程不变；
- 并发场景用两个进程同时 `bd auth status --remote`，验证不出现令牌被清空。

### 9.3 质量门禁

- `ruff`、`mypy` 无告警；覆盖率不低于当前基线（90%）；
- 新增模块的文档字符串与注释遵循项目现有中文风格。

## 10. 风险与权衡

| 风险 | 说明 | 缓解 |
|---|---|---|
| 路径迁移失败 | 令牌或任务库移动中断 | 先复制再删除；失败时保留源文件并中止启动 |
| 额外网络请求 | 每次进程多一次 `uinfo` 校验 | 进程内缓存；`verify_account = false` 可关闭 |
| 跨平台锁差异 | Windows 与 POSIX 语义不同 | 封装统一 `FileLock`，测试覆盖两平台；必要时引入 `filelock` |
| Windows 大小写 | `Work` 与 `work` 指向同一目录 | 别名统一转小写 |
| 跨机器迁移 | DPAPI 加密无法在新机器解密 | 文档明示"换机需重新登录" |
| 用户误用 | 忘记 `-a` 导致操作默认账户 | `auth status` 与所有写操作输出当前账户；`--json` 中包含 `account` |

## 11. 待定问题

1. 是否需要全局跨账户视图（`bd task list --all`、`bd account usage`）？建议 P2 之后按需求决定。
2. 是否需要 `bd account export/import` 备份账户档？涉及密钥安全，倾向不做。
3. 多应用凭据是否进入范围？若一个账户对应一个开放平台应用，需要系统密钥环或每账户 `.env`，复杂度明显上升，建议单独立项。
4. `active_profile` 是否需要在 `bd account list` 中以 `*` 标记默认账户并支持交互式选择？属于体验优化，不阻塞 P0。

上述延期项与跨账户视图、导入导出等事宜已纳入 [后续实施计划.md](roadmap.md) 的 P4 阶段。

## 附录 A：新增配置项

| 配置键 | 环境变量 | 默认值 | 说明 |
|---|---|---|---|
| `account` | `BD_ACCOUNT` | 空 | 账户别名；空表示按 `active_profile`，再缺省为 `default` |
| `verify_account` | `BD_VERIFY_ACCOUNT` | `true` | 是否校验令牌绑定的 `uk` |
| `download_root` | `BD_DOWNLOAD_ROOT` | 空 | 下载根目录；设置后自动追加账户子目录 |
| `user_config_dir` | `BD_USER_CONFIG_DIR` | platformdirs 路径 | 已有配置项，现用于容纳 `profiles/` |

优先级与现有配置一致：命令行 > 环境变量 > `profile/config.toml` > `.env` > `config/default.toml` > 代码默认值。
