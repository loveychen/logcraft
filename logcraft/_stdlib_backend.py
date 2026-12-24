"""Standard-library backend with owned handlers and structured LogRecords."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

from logcraft._protocol import LoggerBackend, LoggerProtocol


def _safe_repr(value: Any) -> str:
    try:
        return repr(value)
    except Exception:
        return f"<unprintable {type(value).__name__}>"


class StdlibLogger(LoggerProtocol):
    __slots__ = ("_inner", "_bound_ctx")

    def __init__(self, inner: logging.Logger, bound_ctx: dict[str, Any] | None = None) -> None:
        self._inner = inner
        self._bound_ctx = dict(bound_ctx or {})

    def _emit(self, level: int, event_name: str, fields: dict[str, Any], *, exc_info: bool = False) -> None:
        if not self._inner.isEnabledFor(level):
            return
        all_fields = {**self._bound_ctx, **fields}
        rendered = " ".join(f"{key}={_safe_repr(value)}" for key, value in sorted(all_fields.items()))
        message = f"{event_name} | {rendered}" if rendered else event_name
        self._inner.log(
            level,
            message,
            exc_info=exc_info,
            stacklevel=3,
            extra={"logcraft_event": event_name, "logcraft_fields": all_fields},
        )

    def debug(self, event_name: str, **fields: Any) -> None:
        self._emit(logging.DEBUG, event_name, fields)

    def info(self, event_name: str, **fields: Any) -> None:
        self._emit(logging.INFO, event_name, fields)

    def warning(self, event_name: str, **fields: Any) -> None:
        self._emit(logging.WARNING, event_name, fields)

    def error(self, event_name: str, **fields: Any) -> None:
        self._emit(logging.ERROR, event_name, fields)

    def exception(self, event_name: str, **fields: Any) -> None:
        self._emit(logging.ERROR, event_name, fields, exc_info=True)

    def bind(self, **ctx: Any) -> StdlibLogger:
        return StdlibLogger(self._inner, {**self._bound_ctx, **ctx})

    def context(self, event: str, **fields: Any) -> Any:
        from logcraft._core import log_context

        return log_context(event, logger=self, **fields)


class StdlibBackend(LoggerBackend):
    def __init__(self) -> None:
        self._handlers: list[logging.Handler] = []
        self._prior_level: int | None = None
        self._owned_level: int | None = None

    def get_logger(self, name: str) -> StdlibLogger:
        return StdlibLogger(logging.getLogger(name))

    def close(self) -> None:
        root = logging.getLogger()
        for handler in self._handlers:
            root.removeHandler(handler)
            handler.close()
        self._handlers = []
        if self._prior_level is not None and root.level == self._owned_level:
            root.setLevel(self._prior_level)
        self._prior_level = self._owned_level = None

    def setup(self, level: str = "INFO", log_dir: str | None = None, **options: Any) -> StdlibLogger:
        numeric = logging.getLevelName(level.upper())
        if not isinstance(numeric, int):
            raise ValueError(f"Unsupported logging level: {level!r}")
        root = logging.getLogger()
        fmt = options.get(
            "format", "%(asctime)s || %(levelname)s || %(process)d || %(thread)d || %(name)s:%(lineno)d || %(message)s"
        )
        formatter = logging.Formatter(fmt, datefmt=options.get("datefmt", "%Y-%m-%d %H:%M:%S"))
        new: list[logging.Handler] = []
        try:
            if options.get("enable_console", True):
                new.append(logging.StreamHandler(sys.stdout))
            if options.get("enable_file", True) and log_dir:
                path = Path(log_dir)
                path.mkdir(parents=True, exist_ok=True)
                new.append(logging.FileHandler(path / "logcraft.log", encoding="utf-8"))
            for handler in new:
                handler.setFormatter(formatter)
                handler.setLevel(numeric)
        except Exception:
            for handler in new:
                handler.close()
            raise

        self.close()
        self._prior_level = root.level
        if options.get("replace_handlers", False):
            # Explicitly requested legacy takeover. Do not close another library's
            # handlers: the application's owner may still have references.
            for handler in root.handlers[:]:
                root.removeHandler(handler)
        root.setLevel(numeric)
        self._owned_level = numeric
        for handler in new:
            root.addHandler(handler)
        self._handlers = new
        return self.get_logger("logcraft")


_stdlib_backend: StdlibBackend | None = None


def get_stdlib_backend() -> StdlibBackend:
    global _stdlib_backend
    if _stdlib_backend is None:
        _stdlib_backend = StdlibBackend()
    return _stdlib_backend
