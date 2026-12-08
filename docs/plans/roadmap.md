# 后续功能实施计划

> 状态：待执行
> 基线：`de6fae9`（多账户隔离已合并）
> 关联文档：[ARCHITECTURE.md](../../ARCHITECTURE.md)、[多账户隔离设计.md](multi-account-isolation.md)、[Baidu-api-reference.md](../specs/baidu-api-reference.md)

## 1. 范围

ARCHITECTURE 第 1.2 节列出的目标功能（授权、用户/容量、文件管理、上传、下载、任务）已全部完成。本文收录仍未开发或未验证的部分，按优先级分为四个阶段：

| 阶段 | 主题 | 任务编号 | 状态 |
|---|---|---|---|
| P3 | 上传链路优化 | T1 单步上传、T2 秒传 | 已完成（2026-12-08） |
| P4 | 多账户增强 | T3 profile 配置覆盖、T4 跨账户视图、T5 keyring 评估、T6 账户小项 | 已完成（2026-12-08） |
| P5 | 真实账号边界验证 | T7 大文件分片、T8 限流、T9 令牌过期、T10 dlink 过期、T11 搜索分页 | 已完成（2026-12-08，见 `docs/plans/boundary-results.md`） |
| P6 | 平台与工程 | T12 非 Windows 验证、T13 集成测试与 CI | P6-2 已完成；P6-1 已补文档与 Linux CI 单测（Linux 实机 e2e 待验证） |

优先级依据：P3 对每次上传的请求数与耗时影响最直接；P4 解决多账户实际使用中的配置差异；P5 是把“代码已实现”变成“已验证”；P6 决定项目能否离开当前 Windows 环境。

## 2. 任务详情

### P3-1 单步上传接入

**现状**：`TransferAPI.rapid_upload()` 已封装单步上传（`POST /rest/2.0/pcs/file`），但只在 [phase0_probe.py](../../scripts/phase0_probe.py) 中使用。产品上传无论文件大小都走 `precreate → locateupload → 分片 → create`，小文件会多一次 `create` 请求，并多算一次整文件 MD5。

**目标**：小文件走单步上传，减少一次请求与一次整文件读取。

**实施步骤**：

1. 新增配置项 `single_upload_limit`（默认 4 MB，即普通账号的最小分片）。
2. 在 [upload.py](../../src/baidu_automation/adapters/baidu/upload.py) 中按文件大小分流：
   - 超过阈值：保持现有分片流程；
   - 不超过阈值：`precreate`（保留冲突策略）→ `locate_upload` → `rapid_upload`。
3. `rtype` 到 `ondup` 的映射集中在一处，并注释官方语义（`ondup` 取 `fail` / `overwrite` / `newcopy`）。
4. 单步上传返回明确“接口不支持”类错误码时回退到分片路径；其他错误直接抛出，避免重复上传。
5. 单元测试：小文件请求序列无 `create`；大文件序列不变；回退路径只触发一次上传。

**涉及文件**：`core/config.py`、`adapters/baidu/upload.py`、`api/transfer.py`、`tests/unit/adapters/test_upload.py`。

**验收标准**：

- 小文件上传请求序列为 `precreate → locateupload → pcs/file`；
- 大文件请求序列与当前一致；
- 真实账号上传 512 B / 3 MB / 5 MB 三个文件均成功；
- 覆盖 `--overwrite` 与默认冲突策略。

**风险**：`ondup` 与 `rtype` 语义不完全等价；部分应用权限下单步上传可能被拒绝；需以真实账号验证后再决定回退条件。

**规模**：中。

### P3-2 秒传与 `return_type` 处理

**现状**：`precreate` 响应包含 `return_type` 与 `block_list`，但 [upload.py](../../src/baidu_automation/adapters/baidu/upload.py) 未读取 `return_type`；当云端返回的待传分片为空时，代码回退为“上传全部分片”，没有利用云端已有的 block。

**目标**：重复上传相同内容时跳过实际传输。

**实施步骤**：

1. 用真实账号连续两次上传同一文件，抓取 `precreate` 响应，确认 `return_type` 的取值与后续要求（是否需要再调用 `create`）。
2. 把验证结论补进 [Baidu-api-reference.md](../specs/baidu-api-reference.md) 与 [phase0-results.md](phase0-results.md)。
3. 在适配层按确认后的条件短路：云端已具备全部 block 时直接返回 `UploadResult`，不再 `locateupload`、不再传分片。
4. 单元测试覆盖 `return_type` 两种取值；端到端验证第二次上传无分片请求。

**涉及文件**：`adapters/baidu/upload.py`、`api/transfer.py`、`tests/unit/adapters/test_upload.py`、`scripts/e2e_check.py`。

**验收标准**：

- 同一文件第二次上传不产生分片请求；
- 返回的 `path` / `fs_id` 与正常上传一致；
- 冲突策略（`rtype`）仍然生效。

**风险**：官方文档只列出字段名，未定义取值；不同会员等级或文件类型可能行为不同，必须以实测为准。

**规模**：中，其中实测确认占主要工作量。

### P4-1 profile 级配置覆盖

**现状**：`profile.toml` 已记录 `app_name`，但只用于展示；[config.py](../../src/baidu_automation/core/config.py) 的配置源在实例化前确定，拿不到命令行 `--account`。结果是不同账户无法使用不同的 `app_name` / `allow_arbitrary_path` / `download_root`。

**目标**：每个账户可用 `<user_config_dir>/profiles/<别名>/config.toml` 覆盖非敏感配置。

**实施步骤**：

1. 重构配置装配：先解析账户（`--account` > `BD_ACCOUNT` > `active_profile` > `default`），再构造 `Settings`，最后加载该账户的 `config.toml`。
2. 优先级固定为：命令行 > 环境变量 > `profile/config.toml` > `.env` > `config/default.toml` > 代码默认值。
3. 处理 `get_settings()` 的进程级缓存：改为按账户取配置，或去掉缓存，避免 `-a` 与其他账户互相污染。
4. 密钥不进入 profile 配置；损坏的 `config.toml` 记录警告并回退到默认值。
5. 测试优先级矩阵、损坏文件回退、两个账户不同 `app_name` 同时生效。

**涉及文件**：`core/config.py`、`cli/app.py`、`storage/profile_store.py`、`tests/unit/test_config.py`。

**验收标准**：

- `BD_APP_NAME` 未设置时，账户 work 的 `config.toml` 生效；
- 设置 `BD_APP_NAME` 后环境变量覆盖 profile 配置；
- 账户 personal 不受 work 的配置影响；
- 现有 `config show` 输出仍完整。

**风险**：配置源顺序与 pydantic-settings 的实例化时机；重构期间容易引入“默认账户配置泄漏到其他账户”的问题，需要专项测试。

**规模**：中。

### P4-2 跨账户视图

**现状**：任务与容量只能按当前账户查看；`bd task list --all`、`bd account usage` 不存在。

**目标**：提供只读的跨账户汇总，便于脚本与日常巡检。

**实施步骤**：

1. `bd task list --all`：遍历 `profiles/*/tasks.db`，逐库读取并合并排序，输出增加 `account` 字段；损坏的库跳过并告警。
2. `bd account usage`：对每个已绑定账户调用 `quota`，输出总容量/已用/可用；单个账户失败不影响其他账户。
3. 明确只读语义：跨账户命令不创建任务、不刷新令牌以外的状态。

**涉及文件**：`cli/account.py`、`cli/task.py`、`storage/profile_store.py`。

**验收标准**：两个账户的任务出现在同一列表且带账户名；单账户配额查询失败时输出部分结果并返回非零退出码。

**风险**：账户多时逐个联网查询较慢；需要并发与超时控制。

**规模**：小到中。

### P4-3 多应用凭据（keyring）评估

**现状**：所有账户共用 `.env` 中的一套 `BD_APP_KEY` / `BD_APP_SECRET`。

**目标**：先给出结论，再决定是否实现。

**实施步骤**：

1. 调研 `keyring` 在 Windows（Credential Manager）、macOS（Keychain）、Linux（Secret Service）的可用性。
2. 评估读取优先级：环境变量 > keyring > `.env`。
3. 输出 `docs/多应用凭据评估.md`，结论为“实现 / 不实现 / 有条件实现”，并给出依赖与迁移方案。
4. 只有结论为“实现”时才进入编码。

**验收标准**：评估文档包含平台支持矩阵、密钥读取优先级、失败回退行为与安全说明。

**规模**：小（评估）；若实现则为大。

### P4-4 账户小项

| 项目 | 内容 | 规模 |
|---|---|---|
| 日志清理 | `account remove --purge` 同时清理 `logs/<别名>/`；需先释放当前进程的日志句柄或改为进程退出后异步清理 | 小 |
| 交互式选择 | `bd account use --interactive` 列出账户并选择；默认账户的 `*` 标记已实现 | 小 |
| 导入导出 | 明确“不做”的结论并写入文档（令牌与密钥安全边界） | 小 |

### P5 真实账号边界验证

**现状**：代码路径已实现，但以下场景没有真实账号验证记录。

| 编号 | 验证项 | 方法 | 通过标准 |
|---|---|---|---|
| T7 | 大文件分片（> 4 MB）与 1024 分片上限 | 新增 `scripts/boundary_check.py`，按会员等级生成 5 MB / 100 MB / 接近上限的文件 | 分片数与大小符合预期，MD5/字节校验一致 |
| T8 | 限流阈值与触发形态 | 小并发连续请求，逐步提升频率 | 记录触发码（20012 / 31034）与恢复时间，验证退避有效 |
| T9 | 30 天令牌过期表现 | 使用已过期或临近过期的令牌 | 自动刷新或给出明确的重新授权提示 |
| T10 | dlink 过期 + Range | 等待 dlink 过期后继续断点下载 | 重试能重新取链并完成续传 |
| T11 | `search` 的 `num` / `page` 上限 | 分页拉取大结果集 | 不丢失、不重复，记录实际上限 |

**实施步骤**：

1. 新建 `scripts/boundary_check.py`，沿用 `phase0_probe.py` 的记录格式（PASS/FAIL/SKIP）。
2. 所有会写远端的用例使用独立临时目录，结束时清理。
3. 结果写入 `docs/phase0-results.md` 或新建的边界验证报告，并在 [Baidu-api-reference.md](../specs/baidu-api-reference.md) 的 TBD 表更新结论。

**验收标准**：每项都有结论（PASS / FAIL / 暂不适用）与原始响应片段；失败项对应到明确的后续修复任务。

**风险**：需要真实账号与较长等待时间；限流测试可能影响同一应用的其他任务，需控制频率。

**规模**：中。

### P6-1 非 Windows 平台

**现状**：README 明确“Windows 10/11（其他平台未验证）”；非 Windows 的令牌存储降级为 0600 明文文件。

**实施步骤**：

1. 在 Linux / macOS 上跑完整单元测试与 `scripts/e2e_check.py`。
2. 检查路径拼接、大小写、锁实现与信号处理；`FileLock` 的 POSIX 分支已在 CI 覆盖，但真实进程竞争尚未验证。
3. 决定非 Windows 的令牌存储方案：保持 0600 文件，或复用 P4-3 的 keyring 结论。
4. 更新 README 的平台支持说明与安全提示。

**验收标准**：Linux 上完成一次真实账号上传/下载/续传；文档明确各平台的令牌保护强度。

**风险**：DPAPI 不可用导致安全等级下降；需要明确告知用户。

**规模**：中。

### P6-2 集成测试与 CI

**现状**：`tests/conftest.py` 的自动夹具会清空 `BD_APP_KEY` 等环境变量，`tests/integration` 在 pytest 下始终被跳过；真实账号验证实际只依赖手动触发的 `scripts/e2e_check.py`。

**实施步骤**：

1. 为集成测试增加显式开关（例如 `BD_RUN_INTEGRATION=1`），开关打开时不清空凭据、不使用临时配置目录，并打印实际使用的账户与配置目录。
2. CI 的 `e2e` job 在 `run_e2e` 时先跑集成测试，再跑端到端脚本；两者都应真实执行而不是 SKIP。
3. 增加“跳过原因”输出，避免把 SKIP 误读为 PASS。
4. 评估把 e2e 放到定时任务（每日或每周）与发布前必跑。

**涉及文件**：`tests/conftest.py`、`.github/workflows/ci.yml`、`README.md`。

**验收标准**：手动 dispatch 时集成测试与端到端脚本都真实执行；本地默认运行仍不依赖真实账号。

**规模**：小。

## 3. 实施顺序与里程碑

| 里程碑 | 包含任务 | 完成标志 |
|---|---|---|
| M7 上传优化 | T1、T2 | 小文件请求数下降，秒传实测通过 |
| M8 多账户增强 | T3、T4、T6 | 账户级配置生效，跨账户视图可用 |
| M9 边界验证 | T7–T11 | 各项有真实账号结论并更新文档 |
| M10 平台与工程 | T12、T13 | 非 Windows 可运行，CI 集成测试真实执行 |

T5（keyring 评估）可与任一阶段并行，结论出来后再决定是否插入编码任务。

## 4. 质量门禁

每个任务合并前必须满足：

- `ruff check src tests scripts`、`ruff format --check src tests scripts`、`mypy` 全部通过；
- 新增或修改的逻辑有单元测试，整体覆盖率不低于当前 89%；
- 涉及真实账号的改动，在任务说明中附上验证记录（命令、结果、日期）；
- 文档同步更新：README、ARCHITECTURE、API 参考或本计划。

## 5. 风险与依赖

| 风险 | 影响 | 应对 |
|---|---|---|
| 官方文档字段语义不明确 | 秒传、分页、限流可能返工 | 先实测再编码，结论写回文档 |
| 真实账号资源有限 | 边界验证排队 | 集中批量验证，使用临时目录并清理 |
| 配置重构影响面大 | 多账户配置错乱 | 优先级矩阵测试 + 双账户回归 |
| 平台差异 | 非 Windows 行为不一致 | CI 跑 Linux 单测，真实账号 e2e 单独验证 |
| 安全降级 | 非 Windows 令牌明文 | 文档明示；优先复用 keyring 方案 |
