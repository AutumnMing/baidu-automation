# P4 本地批量压缩（7-Zip）计划

> 更新时间：2026-11-28
> 状态：已实施（2026-11-28）
> 来源：由 `pikpak-automation/docs/p4-task-plan.md` 改写
> 相关文档：[ARCHITECTURE.md](../../ARCHITECTURE.md)、[architecture.md](../guides/architecture.md)、[code_index.md](../guides/code-index.md)、[后续实施计划.md](roadmap.md)、[cli-json-contract.md](../specs/cli-json-contract.md)

> **编号说明**：本项目 [后续实施计划.md](roadmap.md) 中的 P4 指「多账户增强」（P4-1 至 P4-4）。本文是独立特性计划，建议单独排期，不与 P4-1 至 P4-4 混排；文件名沿用来源文档。

## 1. 目标

上传到百度网盘之前，调用本机 `7z` 对本地文件批量压缩，并可自动衔接上传。沿用现有分层（`cli -> services -> adapters`）和 `TaskManager` 任务机制，不破坏现有 `upload` / `download` / `task` 命令。

首版范围：

- 源目录**第一层**的每个子文件/子目录各压成一个独立压缩包。
- 压缩完成后可选地调用现有上传链路，把压缩包上传到网盘。
- 记录 `COMPRESS` 任务，支持进度、取消、失败隔离，可在 `bd task list` 中查看。
- 不引入 Job/Worker/Cron 调度；执行模型与现有 CLI 一致（同步执行）。

## 2. 从来源计划保留与舍弃的内容

| 来源设计 | 本项目处理 | 原因 |
|---|---|---|
| 压缩 → 上传流水线 | **保留**，用 `--upload` 串联 | 与来源目标一致 |
| 第一层子项各压一个包 | **保留** | 粒度清晰，失败影响小 |
| `compress` Job + Worker 异步执行 | **舍弃**，改为同步 CLI | 本项目没有 Job 队列、handler 与 Worker |
| Job payload / `JobKind` | **舍弃**，改为命令参数 + `Task` 记录 | `Task` 表没有 payload 列，新增需迁移 |
| 压缩成功后派生 upload Job | **改造**为同一命令内调用 `BatchService.upload_file` | 任务之间不建立父子关系，避免改表 |
| Cron 定时 | **舍弃**，改用系统计划任务调用 `bd compress dir` | 本项目没有调度器 |
| `settings.yaml` | **改为** `Settings`（`.env` / TOML / 环境变量） | 与现有配置体系一致 |
| `profile` / `parent_id` 上传参数 | **改为** `--remote` 指定网盘目录 | 与现有上传命令一致 |
| 进度、取消、失败隔离、重试 | **保留**并适配现有 `cancel_event` 与进度回调 | 机制可复用 |
| `7z t` 校验后才删源 | **保留**，并增加上传成功门禁与 `--yes` | 删除不可逆，需要更严格的确认 |
| 分卷（`.7z.001` …） | **保留**，每个分卷都纳入上传 | 分卷是独立文件 |
| 密码不写入 payload | **保留**，改为环境变量或交互输入，不入库、不入日志 | 安全边界一致 |

## 3. 设计决策

| 决策点 | 结论 |
|---|---|
| 场景 | 压缩 →（可选）上传 |
| 粒度 | 源目录第一层的每个子项各压成一个独立压缩包 |
| 执行 | 同步 CLI；每个子项创建一条 `COMPRESS` 任务 |
| 流水线 | 压缩并校验成功后，可选调用 `BatchService.upload_file`；每个压缩包/分卷各创建一条 `UPLOAD` 任务 |
| 任务关系 | 首版不建立父子任务；通过 `source` / `target` 路径关联 |
| 参数 | 格式（7z/zip）、级别、分卷大小、密码、`--delete-source`；默认值来自 `Settings`，命令行可覆盖 |
| 密码 | 不进入 `Settings`、任务库、日志或 JSON；从环境变量或交互输入读取，用 `-p` 传给 7z |
| 命名 | `<子项名>.<格式>`；已存在则跳过，`--overwrite` 重新压缩 |
| 失败 | 单项失败不影响其他项；最终汇总失败列表并返回非零退出码 |
| 删除源 | 默认不删；开启后必须 `7z t` 校验通过，且（如启用上传）上传全部成功后才删除 |
| 并发 | 首版串行；7z 自身会用多线程，另开并发收益低且更难控制取消与磁盘占用 |
| 恢复 | 首版不支持 `bd task resume` 压缩任务；重新执行原命令，已完成的压缩包默认跳过 |

## 4. 与现有架构的对应关系

| 层 | 文件 | 处理 |
|---|---|---|
| core | `core/config.py`、`config/default.toml`、`.env.example` | 新增 `sevenzip_path`、`compress_format`、`compress_level` 等非敏感配置 |
| tasks | `tasks/states.py` | `TaskType` 增加 `COMPRESS = "COMPRESS"` |
| tasks | `tasks/models.py` | 更新 `Task` 文档字符串为「一次上传、下载或压缩任务」 |
| adapters | `adapters/sevenzip/__init__.py`、`adapters/sevenzip/runner.py` | 新建：定位 7z、拼命令、解析进度、取消、校验 |
| services | `services/compress_service.py` | 新建：扫描第一层、命名、跳过、逐项压缩、校验、汇总、删源判断 |
| services | `services/compress_pipeline.py` | 新建：压缩与上传的编排，依赖 `CompressService` 与 `BatchService` |
| cli | `cli/compress.py` | 新建 `bd compress dir` 命令组 |
| cli | `cli/app.py` | 注册 `compress` 命令组 |
| cli | `cli/task.py` | `resume` 显式拒绝 `COMPRESS`，避免误走上传分支 |
| tests | `tests/unit/adapters/test_sevenzip.py` 等 | 新增适配层、服务层、CLI、流水线测试 |
| docs | `README.md`、`cli-json-contract.md`、`architecture.md`、`code_index.md` | 命令、JSON 契约、模块索引同步更新 |

`TaskStore` 的 `type` 列是 `TEXT`，新增枚举值**不需要数据库迁移**。

## 5. 详细设计

### 5.1 CLI

```bash
# 只压缩：每个第一层子项生成一个 .7z，输出到源目录
bd compress dir D:\data\photos

# 指定输出目录、格式与级别
bd compress dir D:\data\photos --output D:\data\archives --format 7z --level 9

# 压缩后上传到应用目录
bd compress dir D:\data\photos --upload --remote /apps/myapp/backup

# 压缩、上传，全部成功后删除源（必须显式确认）
bd compress dir D:\data\photos --upload --delete-source --yes
```

| 选项 | 默认值 | 说明 |
|---|---|---|
| `--output`, `-o` | 源目录 | 压缩包输出目录；必须与源目录不同或为源目录本身 |
| `--format` | `7z` | `7z` / `zip` |
| `--level` | `5` | 压缩级别 `0`–`9` |
| `--volume-size` | 不分卷 | 仅 7z；例如 `500m`、`2g` |
| `--password-env` | `BD_7Z_PASSWORD` | 从该环境变量读取密码；未设置时不加密 |
| `--password-prompt` | 关闭 | 交互输入密码；与 `--password-env` 互斥 |
| `--overwrite` | 关闭 | 已存在压缩包时重新压缩 |
| `--upload` | 关闭 | 压缩校验成功后上传 |
| `--remote`, `-r` | 应用目录 | 上传目标目录，仅在 `--upload` 时有效 |
| `--upload-overwrite` | 关闭 | 上传时覆盖同名远端文件 |
| `--delete-source` | 关闭 | 校验及上传全部成功后删除源 |
| `--yes`, `-y` | 关闭 | 跳过删除源确认；非交互环境必须显式传入 |
| `--json` | 关闭 | 结构化输出；与全局 `--json-version` 兼容 |

行为约定：

- 任一子项失败时继续处理其余子项，最终退出码为 `1`。
- `--volume-size` 与 `--format zip` 同时使用时报参数错误。
- `--remote` 不带 `--upload` 时报参数错误，避免用户误以为会上传。
- 进度写入 stderr；`--json` 或非 TTY 时不输出进度，沿用 `upload` 命令的现有做法。

### 5.2 压缩执行

适配层 `SevenZipRunner` 负责：

1. **定位 7z**：`settings.sevenzip_path` → `shutil.which("7z")` / `7zz` → 常见安装目录（`C:\Program Files\7-Zip\7z.exe`、`C:\Program Files (x86)\7-Zip\7z.exe`）。找不到时抛 `ConfigError`，提示安装 7-Zip 或配置 `BD_SEVENZIP_PATH`。
2. **拼命令**：使用参数列表启动 `subprocess.Popen`，不经过 shell，避免空格、中文与特殊字符转义问题。

   ```text
   7z a -t7z -mx5 -bsp1 -bso0 -bse1 -sccUTF-8 -y [-v500m] [-p<password>] <目标> <源>
   ```

   - `-bsp1` 把进度写到 stdout，`-bso0` 关闭普通输出，`-bse1` 保留错误输出。
   - `-sccUTF-8` 统一控制台字符集，避免 Windows 代码页导致进度解析失败。
   - 密码只通过 `-p` 传入；日志与异常中不得回显完整命令行，需提供脱敏后的展示版本。

3. **解析进度**：逐行读取 stdout，匹配 `\d+%`，回调 `(percent: float)`；服务层据此换算整体进度。
4. **取消**：接收 `should_cancel: Callable[[], bool]`；轮询间隔约 0.5 秒，命中后终止子进程并清理临时文件。
5. **校验**：压缩完成后执行 `7z t -sccUTF-8 <包>`，返回码非 0 视为失败。
6. **原子落盘**：先写入临时文件名（如 `<目标>.tmp-<pid>`），成功校验后再重命名为最终名称；失败或取消时删除临时文件与分卷，避免留下半成品。

### 5.3 任务模型

- 每个第一层子项创建一条 `COMPRESS` 任务：
  - `source` = 源子项绝对路径；
  - `target` = 压缩包基准路径（分卷时取 `.7z` 基准名）；
  - `size` = 源大小；
  - `transferred` = 按 7z 百分比换算的已处理字节数。
- 上传阶段沿用 `BatchService.upload_file`，每个压缩包/分卷各创建一条 `UPLOAD` 任务。
- 任务之间不建立父子关系；需要串联时按路径或时间顺序人工关联。
- `bd task cancel` 的取消信号由运行中的 `bd compress dir` 检查：在子项之间检查，适配层在 7z 运行期间也会轮询。
- `bd task resume` 遇到 `COMPRESS` 时抛出 `TaskError`，提示「压缩任务不支持 resume，请重新执行 bd compress dir」。需要在 `cli/task.py` 的 `resume` 中显式判断类型，避免落入现有 `else` 上传分支。
- 进程中断后，`recover()` 仍会把 `RUNNING` 的压缩任务标为 `PAUSED`；这与现有任务语义一致，但恢复方式是重新执行命令。

### 5.4 服务层

`CompressService(settings, tasks, runner=None)`：

- `scan(source_dir)`：只取第一层子项，按名称排序；跳过符号链接与不存在的项。
- `compress_dir(source_dir, output_dir=None, *, format, level, volume_size, password, overwrite, delete_source, progress, should_cancel) -> CompressResult`：
  - 计算目标路径；已存在且未 `--overwrite` 时记录为跳过（不计失败）。
  - 逐项创建并启动 `COMPRESS` 任务；成功则 `complete`，失败则 `fail` 并继续。
  - 所有项结束后返回汇总，保持输入顺序。
- `delete_source(item)`：仅在 `verify` 通过、且上传全部成功时调用；删除目录使用 `shutil.rmtree`，删除文件使用 `unlink`。

`CompressPipelineService(compress, batch)`：

- `run(...)` 先调用 `CompressService.compress_dir`，再对每个成功项调用 `BatchService.upload_file`。
- 上传失败只影响当前子项；该子项的源不删除。
- 返回结果同时包含压缩结果与上传结果，供 CLI 输出和 JSON 序列化。

### 5.5 进度、JSON 与错误

- 整体进度 =（已完成子项数 + 当前子项百分比）/ 总子项数，映射到 0–100。
- 人类可读输出示例：

  ```text
  [3/10] photos  45%  压缩中
  完成: 成功 9, 跳过 1, 失败 0
  ```

- `--json` 的 schema 1 形状建议：

  ```json
  {
    "total": 10,
    "succeeded": 9,
    "skipped": 1,
    "failed": 0,
    "items": [
      {
        "source": "D:/data/photos/a",
        "archives": ["D:/data/photos/a.7z"],
        "status": "COMPLETED",
        "task_id": 12,
        "size": 1048576,
        "error": "",
        "uploads": [{"path": "/apps/demo/a.7z", "task_id": 13, "status": "COMPLETED"}]
      }
    ]
  }
  ```

- schema 2 由现有 `emit_json` 自动包成 `{"ok": true, "schema": 2, "data": ...}`；失败项与退出码规则补进 [cli-json-contract.md](../specs/cli-json-contract.md)。
- 密码、7z 完整命令行、临时文件路径不得出现在任务库、日志与 JSON 中。

### 5.6 配置

| 配置项 | 环境变量 | 默认值 | 说明 |
|---|---|---|---|
| `sevenzip_path` | `BD_SEVENZIP_PATH` | 空 | 7z 可执行文件路径；空时自动查找 |
| `compress_format` | `BD_COMPRESS_FORMAT` | `7z` | 默认格式 |
| `compress_level` | `BD_COMPRESS_LEVEL` | `5` | 默认压缩级别 |
| `compress_volume_size` | `BD_COMPRESS_VOLUME_SIZE` | 空 | 默认分卷大小 |

- 以上字段加入 `Settings`、`config/default.toml`、`.env.example` 与 `Settings.to_public_dict()`（均为非敏感值）。
- 密码**不加入** `Settings`，避免进入 `bd config show`、日志脱敏白名单之外的路径。
- 密码来源优先级：`--password-prompt` > `--password-env` 指定的变量 > 不加密。

### 5.7 非目标

- 不做 HTTP 服务与 MCP 工具（后续可基于同一服务层接入）。
- 不做 Cron/调度器；需要定时执行时，用 Windows 计划任务调用 `bd compress dir ... --upload`。
- 不做解压、远端压缩、压缩流直接上传。
- 不做压缩并发；首版串行，避免 CPU 与磁盘争用。
- 不支持压缩任务的 `bd task resume`。

## 6. 风险与处理

| 风险 | 处理 |
|---|---|
| 密码通过 `-p` 出现在进程命令行，同机其他进程可见 | 7z 无 stdin 读密码选项；文档明确说明，优先使用环境变量，避免密码进入 shell 历史与日志 |
| 取消或失败留下半成品 | 写临时文件，成功校验后原子重命名；失败/取消时清理临时文件与分卷 |
| 7z 未安装或版本差异（`7z` / `7zz`） | 启动时定位并校验版本；找不到时给出安装与 `BD_SEVENZIP_PATH` 提示 |
| Windows 控制台编码导致进度解析失败 | 统一 `-sccUTF-8`；按字节读取并按 UTF-8 解码，无法解码时降级为 `replace` |
| 压缩期间磁盘空间不足 | 启动前用 `shutil.disk_usage` 检查输出目录，空间不足时拒绝执行；压缩可能膨胀，需留出余量 |
| `--delete-source` 误删 | 默认关闭；要求 `7z t` 通过且上传全部成功；非交互环境必须 `--yes`，交互环境二次确认 |
| 分卷上传部分失败 | 每个分卷独立记录上传任务；任一分卷失败，该子项不删源，并在汇总中列出 |
| 压缩任务无法 `task resume` | `resume` 显式返回 `TaskError`；重新执行命令，已完成的压缩包默认跳过 |
| 新增 `TaskType` 影响现有消费者 | `TaskStore.type` 为 TEXT，无需迁移；检查 `cli/task.py`、HTTP 任务接口与 MCP 工具对未知类型的处理 |
| 长路径、中文与特殊字符 | `Popen` 参数列表不经过 shell；测试覆盖空格、中文、括号等路径 |
| 杀毒软件/索引服务锁文件 | 失败时保留源文件并提示重试；不自动删除源 |

## 7. 实施步骤

1. **配置与任务类型**：新增 `Settings` 字段、`TaskType.COMPRESS`、更新 `Task` 文档字符串；补配置与状态测试。
2. **7z 适配层**：实现 `SevenZipRunner`（定位、命令、进度、取消、校验、临时文件），用假进程做单元测试，不依赖本机 7z。
3. **压缩服务**：实现 `CompressService`（扫描、命名、跳过、逐项压缩、校验、汇总、删源判断）及测试。
4. **CLI 与任务联动**：新增 `bd compress dir`，注册命令组；接入进度、取消、`--json`；修改 `cli/task.py` 拒绝压缩任务 `resume`；补 CLI 与任务测试。
5. **上传流水线**：实现 `CompressPipelineService`，用 `BatchService` 上传压缩包/分卷，落实「上传成功后才删源」；用假上传服务做测试。
6. **文档与验收**：更新 README、`cli-json-contract.md`、`architecture.md`、`code_index.md`；运行 ruff、mypy、pytest；用本机 7z 做一次真实目录验收。

## 8. 验收标准

- 对含多个子文件/子目录的测试目录，第一层每个子项生成对应数量的压缩包，`7z t` 校验通过。
- 已存在压缩包时默认跳过；加 `--overwrite` 时重新压缩。
- 单项失败时其余项继续执行，命令退出码为 `1`，汇总列出失败项。
- 取消后 7z 进程退出，且无残留临时文件或半成品分卷。
- 开启 `--delete-source` 时，仅在 `7z t` 通过且（如启用上传）全部分卷上传成功后才删除源；失败项保留源。
- 非交互环境使用 `--delete-source` 而未传 `--yes` 时拒绝执行。
- 密码不出现在任务库、日志、JSON 输出与异常信息中。
- `bd task list` 能看到 `COMPRESS` 任务；上传阶段能看到对应的 `UPLOAD` 任务。
- `bd task resume <压缩任务>` 返回明确错误，不会误走上传逻辑。
- `--json` 与 `--json-version 2` 输出符合契约，失败时退出码正确。
- ruff、mypy、pytest 全部通过。

## 9. 实施前需确认

1. `--delete-source` 是否必须同时要求 `--yes`（本文按「是」设计；交互环境再加一次确认）。
2. 首版是否接受「压缩任务不支持 `bd task resume`」（本文按「接受」设计，重新执行命令并跳过已完成压缩包）。
3. 分卷上传是否每个分卷各建一条 `UPLOAD` 任务（本文按「是」设计，便于定位失败分卷）。

## 10. 实施状态（2026-11-28）

按批次完成：

- [x] 批次 1：配置项与 `TaskType.COMPRESS`
- [x] 批次 2：`adapters/sevenzip/runner.py` 与单元测试
- [x] 批次 3：`services/compress_service.py` 与单元测试
- [x] 批次 4：`bd compress dir`、`task resume` 拒绝压缩任务
- [x] 批次 5：`services/compress_pipeline.py` 与上传/删源测试
- [x] 批次 6：README、INSTALL、JSON 契约、架构与索引文档同步

实现时相对本计划的补充：

| 补充 | 原因 |
|---|---|
| `TaskManager` 增加取消标记文件 `<profile>/cancel/<task_id>.cancel` | `bd task cancel` 在另一个进程执行，原内存事件无法跨进程传递；标记文件让运行中的压缩进程能感知取消 |
| `TaskManager.update(task)` 与每 5% 落库 | 压缩过程较长，`bd task show` 能看到实时 `transferred` / 进度 |
| 输出目录等于源目录时，排除 `.7z` 与 `.zip` 两种旧压缩包 | 避免切换 `--format` 后把上一次的产物再压一遍 |
| `bd task resume` 对 `COMPRESS` 显式报错 | 避免落入原有 `else` 上传分支 |

验证结果：

- 单元测试：419 通过、1 跳过，覆盖率 88%；`ruff`、`mypy` 无告警。
- 真实 7-Zip 24.08 验收：7z / zip、跳过、`--overwrite`、分卷（`.001`–`.006`）、`7z t` 校验、`--delete-source --yes` 均通过。
- 未验证：真实百度账号下的压缩后上传（上传链路用假上传器做单元测试）；`--password-prompt` 的交互输入；HTTP/MCP 接入（本计划非目标）。
