"""任务管理层: 模型与状态机.

注意: `TaskManager` 依赖 `storage.task_store`, 而 `task_store` 又依赖本包的模型,
因此这里不导入 `manager`, 需要时请从 `baidu_automation.tasks.manager` 直接导入,
避免循环导入。
"""

from __future__ import annotations

from baidu_automation.tasks.models import Task
from baidu_automation.tasks.states import (
    TaskStatus,
    TaskType,
    can_transition,
    is_terminal,
)

__all__ = [
    "Task",
    "TaskStatus",
    "TaskType",
    "can_transition",
    "is_terminal",
]
