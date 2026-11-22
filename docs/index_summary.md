# 文档归档汇总

> `code_index` 技能执行记录。扫描根目录 `.`，本次为正式生成（非 dry_run）。
> 仅新增文档并更新 `README.md` 文档索引，未修改任何业务代码。

## 1. 完成清单

- [x] 代码功能索引已完成　→ [code_index.md](code_index.md)
- [x] 项目架构文档 + Mermaid 图已生成　→ [architecture.md](architecture.md)、[architecture.mmd](architecture.mmd)
- [x] 开发踩坑记录文档已创建　→ [dev_troubleshoot.md](dev_troubleshoot.md)
- [x] README、INSTALL 文档齐全　→ [README.md](../README.md)（已存在，追加索引）、[INSTALL.md](INSTALL.md)
- [x] 模块依赖关系梳理完成　→ [architecture.md](architecture.md) 第 4、7 节
- [x] 归档汇总清单已生成　→ 本文

## 2. 本次产物

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `docs/code_index.md` | 新增 | 62 个源码模块的包级统计、逐文件符号、接口与依赖 |
| `docs/architecture.md` | 新增 | 实现快照：分层、目录、依赖图、6 条关键数据流、扩展点 |
| `docs/architecture.mmd` | 新增 | 模块依赖图源文件（Mermaid `graph TD`） |
| `docs/dev_troubleshoot.md` | 新增 | 8 类共 30 余条问题的现象 / 根因 / 处理 / 备注 |
| `docs/INSTALL.md` | 新增 | 环境要求、安装、配置、登录、验证、可选组件、升级卸载 |
| `README.md` | 修改 | 仅在「文档」小节追加 4 条链接 |
| `docs/index_summary.md` | 新增 | 本汇总 |

未改动：`ARCHITECTURE.md`（保留其未提交改动）、`src/`、`tests/`、`scripts/`、`config/`、CI 配置。

## 3. 扫描口径

| 项目 | 值 |
| --- | --- |
| 源码文件 | 62 个 `.py`，6457 行 |
| 测试文件 | 46 个 `test_*.py` |
| 包数量 | 9 个（含根目录模块） |
| 包级依赖边 | 38 组 |
| 排除项 | `.venv/`、`build/`、`*.egg-info/`、`__pycache__/`、cache、`.env`、`.phase0/` |

## 4. 文档关系

```text
README.md
├── docs/INSTALL.md                 安装与部署
├── docs/architecture.md            当前实现架构（快照）
│   └── docs/architecture.mmd       依赖图源文件
├── docs/code_index.md              逐文件索引
├── docs/dev_troubleshoot.md        问题与踩坑
├── ARCHITECTURE.md                 历史设计与阶段计划
└── docs/对外能力方案.md            后续演进方案
```

`ARCHITECTURE.md` 与 `docs/architecture.md` 分工：

- `ARCHITECTURE.md`：为什么这样设计、阶段计划、历史风险与决策。
- `docs/architecture.md`：代码现在实际怎么分层、怎么调用，随代码更新。

## 5. 生成过程中发现、但未修改的问题

以下为文档整理时的观察，均未改动代码，供后续单独处理：

1. **`account remove --purge` 帮助文本与实现不一致**：帮助写作「同时删除任务库与日志」，实现只删除 `profiles/<alias>/`；日志位于 `logs/<alias>/`，不会被清除。已记录在 `dev_troubleshoot.md` 7.3。
2. **3 处包级循环依赖**：`adapters ↔ api`、`services ↔ runtime`、`tasks ↔ storage`。模块粒度上不阻断导入，且 `tasks` 的循环是有意设计，已记录在 `architecture.md` 第 7 节。
3. **`bd files list` 的 Git Bash 路径转换**：属于环境行为，已在 README 与 `dev_troubleshoot.md` 记录规避方式。

## 6. 验证情况

- [x] 扫描结果与实际文件清单一致（62 个源码文件、46 个测试文件）
- [x] 新文档中的相对链接指向存在的文件
- [x] 未读取或写入任何令牌、密钥、`.env`
- [x] `docs/architecture.mmd` 与 `architecture.md` 中的依赖图一致
- [ ] Mermaid 渲染未在浏览器中实际验证（语法按标准 `graph TD` / `sequenceDiagram` / `flowchart` 编写）
- [ ] 文档中的测试数量与覆盖率沿用 README 口径，本次未重新运行测试

## 7. 后续维护建议

1. 代码结构变化后重新运行 `code_index`，优先更新 `code_index.md` 与 `architecture.md`。
2. 新增踩坑记录使用 `dev_troubleshoot.md` 第 9 节的模板。
3. 修复第 5 节列出的不一致后，同步更新对应文档条目。
