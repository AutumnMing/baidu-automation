## 变更说明

<!-- 简要说明本次 PR 解决了什么问题或新增了什么功能 -->

## 关联 Issue

<!-- 例如：Closes #123 -->

## 变更类型

- [ ] Bug 修复（`fix`）
- [ ] 新功能（`feat`）
- [ ] 文档更新（`docs`）
- [ ] 代码重构或格式整理（`refactor` / `style`）
- [ ] 构建、CI 或杂项（`chore` / `ci`）

## 自查清单

- [ ] 已运行 `ruff check src tests scripts` 且无告警
- [ ] 已运行 `ruff format --check src tests scripts` 且格式一致
- [ ] 已运行 `mypy` 且类型检查通过
- [ ] 已运行 `python -m pytest -q -m "not integration"` 且全部通过
- [ ] 已确认未包含 `.env`、真实令牌、密钥或个人隐私信息
- [ ] 如有公开 CLI / SDK / 配置变更，已同步更新 `README.md`、`CHANGELOG.md` 或相关文档
