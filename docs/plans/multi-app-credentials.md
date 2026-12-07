# 多应用凭据隔离实施计划

> 状态：已实现（Batch 1 / Batch 2 / Batch 3 全部完成并经独立测试 Agent 验收）
> 相关文档：[multi-account-isolation.md](multi-account-isolation.md)、[architecture.md](../guides/architecture.md)

## 1. 背景与目标

当前所有账户共享全局 `.env` / 环境变量中的 `BD_APP_KEY`、`BD_APP_SECRET`、`BD_APP_ID` 与 `BD_APP_NAME`。当不同百度账号需要绑定不同的百度网盘开放平台应用（或不同的 `/apps/{app_name}` 沙箱目录）时，用户只能通过外部环境变量手动切换。

本计划实现**账户级多应用凭据与配置隔离**，核心设计已对齐如下：

1. **存储模型**：在 `<user_config_dir>/profiles/<alias>/` 内支持 `credentials.dat`（`app_key`、`app_secret`、`app_id`、`app_name`）与可选的 `config.toml`（非密钥配置覆盖）。
2. **加密方案**：`credentials.dat` 复用 `TokenStore` 同款加密机制（Windows 下使用 DPAPI，非 Windows 降级为 `0600` 权限文件），零新增第三方依赖。
3. **配置优先级**：
   `显式代码传参 / OS 环境变量 > 账户级 credentials.dat 与 config.toml > .env > config/default.toml > 代码默认值`
   `.env` 作为全局默认兜底，不会覆盖已配置专属凭据的账户。
4. **CLI 交互**：新增 `bd account set-app` / `bd account clear-app`，并在 `bd config show`、`bd account list` 展示生效的 `app_name` 与凭据来源（密钥脱敏）。
5. **生命周期联动**：更换 `app_key` 或清理专属凭据时，自动清除该账户旧 `token.dat`（因令牌与原应用绑定）并提示重新登录；`bd account remove` 默认保留 `credentials.dat` 与 `config.toml`，仅 `--purge` 时删除整个目录。

---

## 2. 分批次实施计划

### Batch 1：加密基础设施与账户级凭据存储（`storage/`）

**目标**：抽取共享加密模块，落地 `CredentialStore` 并更新 `ProfileStore` 账户识别与清理边界。

| 改动 | 文件 | 说明 |
|---|---|---|
| `[NEW]` | `src/baidu_automation/storage/_crypto.py` | 从 `token_store.py` 抽取 `protect()` / `unprotect()`（DPAPI + `0600` 降级） |
| `[MODIFY]` | `src/baidu_automation/storage/token_store.py` | 复用 `_crypto.py`，保持对外接口与二进制格式（`BDDPAPI1\n` / `BDPLAIN1\n`）完全兼容 |
| `[NEW]` | `src/baidu_automation/storage/credential_store.py` | 定义 `AppCredentials(BaseModel)` 与 `CredentialStore`（读写/删除 `profiles/<alias>/credentials.dat`） |
| `[MODIFY]` | `src/baidu_automation/storage/profile_store.py` | `ACCOUNT_FILES` 纳入 `credentials.dat` 与 `config.toml`；`remove(purge=False)` 保留二者 |

**独立测试 Agent 验收范围**：
- `tests/unit/storage/test_token_store.py` 无回归。
- 新增 `tests/unit/storage/test_credential_store.py`：保存、读取、清空、损坏处理、非 Windows 权限分支。
- 更新 `tests/unit/storage/test_profile_store.py`：仅含 `credentials.dat` 的目录被识别为账户；`remove(purge=False)` 保留 `credentials.dat` 与 `config.toml`。

---

### Batch 2：配置装配与优先级引擎（`core/config.py`）

**目标**：在 `Settings.with_account()` 中按约定优先级叠加 `profiles/<alias>/credentials.dat` 与 `profiles/<alias>/config.toml`。

| 改动 | 文件 | 说明 |
|---|---|---|
| `[MODIFY]` | `src/baidu_automation/core/config.py` | 1. 通过 `_explicit_fields`（`PrivateAttr`）与 `os.environ` 区分"代码显式传参/OS 环境变量"与"`.env`/`default.toml` 兜底"<br>2. 在 `with_account()` 中读取 `profile_dir / "config.toml"` 与 `CredentialStore`，仅覆盖未被 OS 环境变量或显式传参锁定的字段<br>3. 新增 `credential_source` 属性（`explicit` / `env` / `profile` / `dotenv` / `none`）并写入 `to_public_dict()` |

**允许在 `profiles/<alias>/config.toml` 中覆盖的非密钥字段**：
`app_name`、`app_id`、`allow_arbitrary_path`、`download_root`、`auto_refresh`、`verify_account`、`request_timeout`、`max_concurrency`。

**独立测试 Agent 验收范围**：
- 更新 `tests/unit/test_config.py`：覆盖 `OS env > profile > .env > default.toml`、`init_settings > profile`、`with_account()` 切换账户后旧账户凭据不泄漏到新副本、`credential_source` 准确性。

---

### Batch 3：CLI 管理命令、生命周期联动与服务端对齐（`cli/`, `server/`）

**目标**：提供完整的账户应用凭据管理命令与状态可观测性，确保变更 `app_key` 时令牌生命周期一致。

| 改动 | 文件 | 说明 |
|---|---|---|
| `[MODIFY]` | `src/baidu_automation/cli/account.py` | 1. 新增 `bd account set-app <alias>`（`--app-key`、`--app-secret`、`--app-name`、`--app-id`，缺省 `app_secret` 时 `typer.prompt(..., hide_input=True)`）<br>2. 新增 `bd account clear-app <alias>`<br>3. 当 `app_key` 变更或清理时，若存在 `token.dat` 则自动清除并提示重新登录<br>4. `bd account list`（含 `--json`）增加 `credential_source` 与生效 `app_name` |
| `[MODIFY]` | `src/baidu_automation/server/routes.py` | `GET /accounts` 增加 `app_name` 与 `credential_source` 字段 |

**独立测试 Agent 验收范围**：
- 更新 `tests/unit/cli/test_account_cli.py`：测试 `set-app`（含交互输入 secret）、`app_key` 变更清 `token.dat`、`clear-app`、`account list --json` 字段。
- 更新 `tests/unit/server/test_server.py`：验证 `GET /accounts` 返回 `credential_source`。
- 全量回归：`pytest tests/unit -q`、`ruff check src tests`、`mypy src`。
