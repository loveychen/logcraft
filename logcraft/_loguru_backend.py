"""Optional Loguru backend. Only sinks installed by this backend are managed."""

from __future__ import annotations

import sys
from contextlib import suppress
from pathlib import Path
from typing import Any

try:
    from loguru import logger as _loguru
except ImportError:
    _loguru = None

from logcraft._protocol import LoggerBackend, LoggerProtocol

HAS_LOGURU = _loguru is not None


def _format_extra(fields: dict[str, Any]) -> str:
    parts = []
    for key, value in sorted(fields.items()):
        try:
            if isinstance(value, BaseException):
                rendered = f"{type(value).__name__}: {value}"
            elif isinstance(value, (dict, list, tuple)):
                rendered = repr(value)[:200]
            else:
                rendered = str(value)
        except Exception:
            rendered = f"<unprintable {type(value).__name__}>"
        # This is a dynamic Loguru format template, not already-rendered text.
        key = key.replace("{", "{{").replace("}", "}}")
        rendered = rendered.replace("\n", "\\n").replace("{", "{{").replace("}", "}}")
        parts.append(f"{key}={rendered}")
    return ", ".join(parts)


def _log_formatter(record: dict[str, Any]) -> str:
    extra = _format_extra({k: v for k, v in record["extra"].items() if not k.startswith("_")})
    prefix = "{time:YYYY-MM-DD HH:mm:ss.SSS} || {level} || {process.id} || {thread.id} || {name}:{line} || {message}"
    return prefix + (f" || {extra}" if extra else "") + "\n{exception}"


class LoguruLogger(LoggerProtocol):
    __slots__ = ("_inner",)

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def _emit(self, level: str, event_name: str, fields: dict[str, Any], *, exception: bool = False) -> None:
        lg = self._inner.bind(**fields).opt(depth=2, exception=exception)
        lg.log(level, event_name)

    def debug(self, event_name: str, **fields: Any) -> None:
        self._emit("DEBUG", event_name, fields)

    def info(self, event_name: str, **fields: Any) -> None:
        self._emit("INFO", event_name, fields)

    def warning(self, event_name: str, **fields: Any) -> None:
        self._emit("WARNING", event_name, fields)

    def error(self, event_name: str, **fields: Any) -> None:
        self._emit("ERROR", event_name, fields)

    def exception(self, event_name: str, **fields: Any) -> None:
        self._emit("ERROR", event_name, fields, exception=True)

    def bind(self, **ctx: Any) -> LoguruLogger:
        return LoguruLogger(self._inner.bind(**ctx))

    def context(self, event: str, **fields: Any) -> Any:
        from logcraft._core import log_context

        return log_context(event, logger=self, **fields)


class LoguruBackend(LoggerBackend):
    def __init__(self) -> None:
        if not HAS_LOGURU:
            raise ImportError("loguru is not installed. Install logcraft-aop[loguru].")
        self._sinks: list[int] = []

    def get_logger(self, name: str) -> LoguruLogger:
        return LoguruLogger(_loguru.bind(module=name))

    def close(self) -> None:
        for sink in self._sinks:
            # Application may already have removed the sink.
            with suppress(ValueError):
                _loguru.remove(sink)
        self._sinks = []

    def setup(self, level: str = "INFO", log_dir: str | None = None, **options: Any) -> LoguruLogger:
        if options.get("replace_handlers", False):
            raise ValueError("Loguru external sinks must be managed by the application")
        level = level.upper()
        try:
            _loguru.level(level)
        except ValueError as exc:
            raise ValueError(f"Unsupported logging level: {level!r}") from exc
        new: list[int] = []
        common = {"format": _log_formatter, "level": level, "colorize": False, "diagnose": False, "backtrace": False}
        try:
            if options.get("enable_console", True):
                new.append(_loguru.add(sys.stdout, **common))
            if options.get("enable_file", True) and log_dir:
                path = Path(log_dir)
                path.mkdir(parents=True, exist_ok=True)
                new.append(
                    _loguru.add(
                        str(path / "logcraft.log"),
                        rotation=options.get("rotation", "1 day"),
                        retention=options.get("retention", 3),
                        encoding="utf-8",
                        **common,
                    )
                )
        except Exception:
            for sid in new:
                _loguru.remove(sid)
            raise
        self.close()
        self._sinks = new
        return self.get_logger("logcraft")


_loguru_backend: LoguruBackend | None = None


def get_loguru_backend() -> LoguruBackend:
    global _loguru_backend
    if _loguru_backend is None:
        _loguru_backend = LoguruBackend()
    return _loguru_backend
