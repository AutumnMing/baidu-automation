"""任务数据模型."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from baidu_automation.tasks.states import TaskStatus, TaskType, is_terminal


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Task:
    """一次上传、下载或压缩任务."""

    type: TaskType
    source: str
    target: str
    id: int | None = None
    size: int = 0
    transferred: int = 0
    status: TaskStatus = TaskStatus.PENDING
    error: str = ""
    # 持有该任务的进程 ID, 用于区分"本进程仍在运行"与"上次进程已退出"
    owner_pid: int = 0
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    @property
    def is_terminal(self) -> bool:
        return is_terminal(self.status)

    @property
    def percent(self) -> float:
        if self.size <= 0:
            return 100.0 if self.status == TaskStatus.COMPLETED else 0.0
        return min(100.0, self.transferred * 100.0 / self.size)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type.value,
            "source": self.source,
            "target": self.target,
            "size": self.size,
            "transferred": self.transferred,
            "status": self.status.value,
            "error": self.error,
            "owner_pid": self.owner_pid,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "percent": round(self.percent, 1),
        }
