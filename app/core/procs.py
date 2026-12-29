from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000
WINWS_NAMES = ("winws.exe", "winws2.exe")


def _iter_procs(attrs: list[str]):
    import psutil

    clear = getattr(psutil.process_iter, "cache_clear", None)
    if callable(clear):
        clear()
    return psutil.process_iter(attrs)


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str

    @property
    def text(self) -> str:
        return (self.out + "\n" + self.err).strip()


def _decode(raw: bytes) -> str:
    for encoding in ("oem", "utf-8"):
        try:
            return raw.decode(encoding)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def run(
    args: list[str],
    timeout: float = 30.0,
    cwd: Path | None = None,
) -> Result:
    try:
        completed = subprocess.run(
            [str(part) for part in args],
            capture_output=True,
            timeout=timeout,
            cwd=str(cwd) if cwd else None,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return Result(-2, "", "timeout")
    except OSError as exc:
        return Result(-1, "", str(exc))
    return Result(completed.returncode, _decode(completed.stdout), _decode(completed.stderr))


def winws_pids() -> list[int]:
    import psutil

    pids: list[int] = []
    for proc in _iter_procs(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").lower()
        except psutil.Error:
            continue
        if name in WINWS_NAMES:
            pids.append(int(proc.info["pid"]))
    return pids


def winws_running() -> bool:
    return bool(winws_pids())


def kill_winws(timeout: float = 8.0) -> int:
    import psutil

    killed = 0
    for proc in _iter_procs(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").lower()
        except psutil.Error:
            continue
        if name not in WINWS_NAMES:
            continue
        try:
            proc.kill()
            proc.wait(timeout=timeout)
            killed += 1
        except psutil.NoSuchProcess:
            continue
        except psutil.Error as exc:
            from ..logs import get_logger

            get_logger("z-gui.procs").warning(
                "не удалось завершить %s (pid %s): %s", name, proc.info.get("pid"), exc
            )
    return killed


def _norm(path: str | None) -> str:
    if not path:
        return ""
    return os.path.normcase(os.path.abspath(path))


def foreign_winws(our_exe: Path) -> int:
    import psutil

    target = _norm(str(our_exe))
    killed = 0
    for proc in _iter_procs(["pid", "name", "exe"]):
        try:
            if (proc.info.get("name") or "").lower() not in WINWS_NAMES:
                continue
            exe = _norm(proc.info.get("exe"))
            if not exe or exe == target:
                continue
            proc.kill()
            killed += 1
        except psutil.Error:
            continue
    return killed


def foreign_apps(our_exe: Path) -> int:
    import psutil

    target = _norm(str(our_exe))
    current = os.getpid()
    killed = 0
    for proc in _iter_procs(["pid", "name", "exe"]):
        try:
            if int(proc.info.get("pid") or 0) == current:
                continue
            if (proc.info.get("name") or "").lower() != "z-gui.exe":
                continue
            exe = _norm(proc.info.get("exe"))
            if not exe or exe == target:
                continue
            proc.kill()
            killed += 1
        except psutil.Error:
            continue
    return killed
