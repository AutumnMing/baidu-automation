"""7-Zip 子进程执行: 定位可执行文件、压缩、进度与校验."""

from __future__ import annotations

import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from baidu_automation.core.exceptions import CompressError, ConfigError
from baidu_automation.core.logging import get_logger

logger = get_logger()

_PROGRESS_RE = re.compile(r"(\d{1,3})%")
_WINDOWS_CANDIDATES = (
    Path(r"C:\Program Files\7-Zip\7z.exe"),
    Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
)
_UNIX_CANDIDATES = (
    Path("/usr/bin/7z"),
    Path("/usr/local/bin/7z"),
    Path("/opt/homebrew/bin/7z"),
)

ProgressCallback = Callable[[float], None]
CancelCheck = Callable[[], bool]


class SevenZipCancelled(CompressError):
    """压缩被用户取消."""


@dataclass(slots=True)
class SevenZipResult:
    """一次压缩的产物."""

    target: Path
    parts: list[Path]
    command: str


def locate_sevenzip(configured: Path | str | None = None) -> Path:
    """定位 7z 可执行文件: 显式配置 > PATH > 常见安装目录."""
    if configured:
        path = Path(configured).expanduser()
        if not path.is_file():
            raise ConfigError("7-Zip 可执行文件不存在", detail=str(path))
        return path
    for name in ("7z", "7zz", "7z.exe"):
        found = shutil.which(name)
        if found:
            return Path(found)
    candidates = _WINDOWS_CANDIDATES if sys.platform == "win32" else _UNIX_CANDIDATES
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ConfigError(
        "未找到 7-Zip 可执行文件",
        detail="请安装 7-Zip, 或设置 BD_SEVENZIP_PATH 指向 7z 可执行文件",
    )


class SevenZipRunner:
    """调用本机 7z 完成压缩与校验."""

    def __init__(
        self,
        executable: Path | str | None = None,
        *,
        popen_factory: Callable[..., subprocess.Popen[bytes]] | None = None,
    ) -> None:
        self._executable = Path(executable).expanduser() if executable else None
        self._popen_factory = popen_factory or subprocess.Popen

    @property
    def executable(self) -> Path:
        if self._executable is None:
            self._executable = locate_sevenzip()
        return self._executable

    def compress(
        self,
        source: Path | str,
        target: Path | str,
        *,
        format: str = "7z",
        level: int = 5,
        volume_size: str | None = None,
        password: str | None = None,
        progress: ProgressCallback | None = None,
        should_cancel: CancelCheck | None = None,
    ) -> SevenZipResult:
        """把 source 压缩为 target, 先写临时文件, 校验通过后再落盘."""
        source_path = Path(source).expanduser()
        target_path = Path(target).expanduser()
        fmt = format.strip().lower()
        if fmt not in {"7z", "zip"}:
            raise CompressError("不支持的压缩格式", detail=format)
        if not 0 <= level <= 9:
            raise CompressError("压缩级别必须在 0-9 之间", detail=str(level))
        if volume_size and fmt != "7z":
            raise CompressError("只有 7z 格式支持分卷", detail=fmt)
        if not source_path.exists():
            raise CompressError("压缩源不存在", detail=str(source_path))

        target_path.parent.mkdir(parents=True, exist_ok=True)
        temp_dir = Path(
            tempfile.mkdtemp(prefix=f".{target_path.name}.tmp-", dir=target_path.parent)
        )
        temp_target = temp_dir / target_path.name
        args = [
            str(self.executable),
            "a",
            f"-t{fmt}",
            f"-mx{level}",
            "-bsp1",
            "-bso0",
            "-bse1",
            "-sccUTF-8",
            "-y",
        ]
        display = list(args)
        if volume_size:
            volume = volume_size.lower()
            args.append(f"-v{volume}")
            display.append(f"-v{volume}")
        if password:
            args.append(f"-p{password}")
            display.append("-p***")
        args.extend([str(temp_target), str(source_path)])
        display.extend([str(temp_target), str(source_path)])

        try:
            self._run(
                args,
                progress=progress,
                should_cancel=should_cancel,
                display=" ".join(display),
            )
            parts = sorted(path for path in temp_dir.iterdir() if path.is_file())
            if not parts:
                raise CompressError("7z 没有生成压缩包", detail=str(source_path))
            self.verify(parts[0])

            final_parts: list[Path] = []
            for part in parts:
                suffix = part.name[len(temp_target.name) :]
                final = target_path.with_name(target_path.name + suffix)
                if final.exists():
                    final.unlink()
                part.replace(final)
                final_parts.append(final)
            return SevenZipResult(
                target=target_path,
                parts=final_parts,
                command=" ".join(display),
            )
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def verify(self, archive: Path | str) -> None:
        """用 `7z t` 校验压缩包, 失败时抛 CompressError."""
        archive_path = Path(archive)
        if not archive_path.is_file():
            raise CompressError("压缩包不存在", detail=str(archive_path))
        args = [str(self.executable), "t", "-sccUTF-8", str(archive_path)]
        try:
            completed = subprocess.run(args, capture_output=True, check=False)
        except OSError as exc:
            raise CompressError("启动 7z 校验失败", detail=str(exc)) from exc
        if completed.returncode != 0:
            output = (completed.stdout + completed.stderr).decode("utf-8", errors="replace")
            raise CompressError(
                "压缩包校验失败",
                detail=f"退出码 {completed.returncode}: {output.strip()[-500:]}",
            )

    def _run(
        self,
        args: list[str],
        *,
        progress: ProgressCallback | None,
        should_cancel: CancelCheck | None,
        display: str,
    ) -> None:
        logger.debug("执行 7z: {}", display)
        try:
            process = self._popen_factory(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except OSError as exc:
            raise CompressError("启动 7z 失败", detail=str(exc)) from exc

        lines: queue.Queue[bytes | None] = queue.Queue()
        errors: list[bytes] = []

        def read_stdout() -> None:
            stream = process.stdout
            if stream is None:
                lines.put(None)
                return
            try:
                for line in stream:
                    lines.put(line)
            finally:
                lines.put(None)

        def read_stderr() -> None:
            stream = process.stderr
            if stream is None:
                return
            for line in stream:
                errors.append(line)
                if len(errors) > 20:
                    errors.pop(0)

        stdout_thread = threading.Thread(target=read_stdout, daemon=True)
        stderr_thread = threading.Thread(target=read_stderr, daemon=True)
        stdout_thread.start()
        stderr_thread.start()

        cancelled = False
        try:
            while True:
                if should_cancel is not None and should_cancel():
                    cancelled = True
                    self._terminate(process)
                    break
                try:
                    raw = lines.get(timeout=0.2)
                except queue.Empty:
                    if process.poll() is not None:
                        break
                    continue
                if raw is None:
                    break
                match = _PROGRESS_RE.search(raw.decode("utf-8", errors="replace"))
                if match is not None and progress is not None:
                    progress(min(100.0, float(match.group(1))))
            returncode = process.wait()
        finally:
            stdout_thread.join(timeout=2)
            stderr_thread.join(timeout=2)

        if cancelled:
            raise SevenZipCancelled("压缩已取消")
        if returncode != 0:
            detail = b"".join(errors).decode("utf-8", errors="replace").strip()
            suffix = f": {detail[-500:]}" if detail else ""
            raise CompressError("7z 执行失败", detail=f"退出码 {returncode}{suffix}")

    @staticmethod
    def _terminate(process: subprocess.Popen[bytes]) -> None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
