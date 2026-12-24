"""Core implementation for logcraft.

This module provides the core logging infrastructure including:
- log_calls: Decorator for automatic function/method logging
- log_class: Decorator for automatic class method logging
- LogContext: Context manager for scoped logging
- Backend-agnostic logging support
"""

from __future__ import annotations

import functools
import inspect
import os
import types
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import RLock
from time import perf_counter_ns
from typing import Any

from logcraft._call import CallSpec, emit_safely, safe_fields, validate_level
from logcraft._loguru_backend import LoguruBackend, get_loguru_backend
from logcraft._protocol import LoggerProtocol
from logcraft._stdlib_backend import StdlibBackend, get_stdlib_backend

DEFAULT_LOGGER_NAME = "logcraft"
DEFAULT_LOG_DIR = "logs"

_backend: StdlibBackend | LoguruBackend | None = None
_initialized = False  # Retained for compatibility with existing internal tests.
_config_lock = RLock()


def _get_current_backend() -> StdlibBackend | LoguruBackend:
    global _backend
    with _config_lock:
        if _backend is None:
            _backend = get_stdlib_backend()
        return _backend


def _resolve_logger(fn: Any, receiver: Any = None) -> LoggerProtocol | None:
    try:
        if receiver is not None:
            existing = getattr(receiver, "_log", None)
            if existing is not None:
                return existing
        return get_logger(fn.__module__)
    except Exception:
        return None


def log_calls(
    method: Any = None,
    *,
    include_result: bool = True,
    message: str | None = None,
    level: str = "info",
    filter: Callable[..., bool] | None = None,
    include_args: bool = True,
    redact_fields: Iterable[str] = (),
    include_error: bool = True,
    include_duration: bool = False,
) -> Any:
    """Log completed calls without changing their business outcome.

    A filter decides whether to emit events, never whether to execute a call.
    A filter failure defaults to logging; logger failures are non-intrusive.
    Redaction covers only named, top-level captured arguments.
    """
    level = validate_level(level)
    redacted = (redact_fields,) if isinstance(redact_fields, str) else tuple(redact_fields)

    def decorator(fn: Any) -> Any:
        # Support direct decoration of descriptors as well as log_class.
        if isinstance(fn, (staticmethod, classmethod)):
            return type(fn)(decorator(fn.__func__))
        if getattr(fn, "_log_calls", False):
            return fn
        event_base = message if message is not None else fn.__qualname__
        spec = CallSpec(fn, filter, redacted)

        def prepare(args: tuple[Any, ...], kwargs: dict[str, Any]) -> tuple[Any, dict[str, Any], int | None]:
            try:
                bound = spec.bind(args, kwargs) if filter is not None or include_args or spec.receiver else None
                if not spec.should_log(bound, event_base, args, kwargs):
                    return None, {}, None
                receiver = bound.arguments.get(spec.receiver) if bound is not None and spec.receiver else None
                logger = _resolve_logger(fn, receiver)
                fields = spec.capture(bound, args, kwargs) if include_args and logger is not None else {}
                return logger, fields, perf_counter_ns() if include_duration and logger is not None else None
            except Exception:
                return None, {}, None

        def finish(
            logger: Any,
            fields: dict[str, Any],
            started: int | None,
            *,
            result: Any = None,
            error: Exception | None = None,
        ) -> None:
            if logger is None:
                return
            if started is not None:
                fields["duration_ms"] = (perf_counter_ns() - started) / 1_000_000
            if error is not None:
                fields["error" if include_error else "error_type"] = error if include_error else type(error).__name__
                emit_safely(logger, "error", f"{event_base}.error", fields)
            else:
                if include_result:
                    fields["result"] = result
                emit_safely(logger, level, f"{event_base}.done", fields)

        @functools.wraps(fn)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            logger, fields, started = prepare(args, kwargs)
            try:
                result = await fn(*args, **kwargs)
            except Exception as exc:
                finish(logger, fields, started, error=exc)
                raise
            finish(logger, fields, started, result=result)
            return result

        @functools.wraps(fn)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            logger, fields, started = prepare(args, kwargs)
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:
                finish(logger, fields, started, error=exc)
                raise
            finish(logger, fields, started, result=result)
            return result

        wrapper = async_wrapper if inspect.iscoroutinefunction(fn) else sync_wrapper
        wrapper._log_calls = True
        return wrapper

    return decorator(method) if method is not None else decorator


class LogContext:
    """Context manager for scoped logging.

    This class provides a context manager that automatically logs
    completion or error when exiting the context.

    Attributes:
        _event: Base event name for the context.
        _log: Logger instance to use.
        _fields: Initial fields for the log.
        _extra: Additional fields bound during the context.
        _level: Log level to use on successful completion.
    """

    __slots__ = ("_event", "_log", "_fields", "_extra", "_level", "_include_error")

    def __init__(
        self,
        event: str,
        *,
        logger_instance: LoggerProtocol | None,
        level: str = "info",
        include_error: bool = True,
        **fields: Any,
    ) -> None:
        """Initialize the LogContext.

        Args:
            event: Base event name for the context.
            logger_instance: Logger to use for logging.
            level: Log level for successful completion.
            **fields: Initial fields to include in the log.
        """
        self._event = event
        self._log = logger_instance
        self._fields = fields
        self._extra: dict[str, Any] = {}
        self._level = validate_level(level)
        self._include_error = include_error

    def bind(self, **extra: Any) -> LogContext:
        """Bind additional fields to the context.

        Args:
            **extra: Key-value pairs to add to the log.

        Returns:
            Self for method chaining.
        """
        self._extra.update(extra)
        return self

    def _emit(self, exc_val: BaseException | None) -> None:
        """Emit the log message when exiting the context.

        Args:
            exc_val: Exception if one occurred, None otherwise.
        """
        all_fields = safe_fields({**self._fields, **self._extra})
        if exc_val is not None:
            all_fields["error" if self._include_error else "error_type"] = (
                exc_val if self._include_error else type(exc_val).__name__
            )
            emit_safely(self._log, "error", f"{self._event}.error", all_fields)
        else:
            emit_safely(self._log, self._level, f"{self._event}.done", all_fields)

    def __enter__(self) -> LogContext:
        """Enter the synchronous context."""
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Exit the synchronous context and emit log.

        Args:
            exc_type: Exception type if an exception occurred.
            exc_val: Exception value if an exception occurred.
            exc_tb: Exception traceback if an exception occurred.
        """
        self._emit(exc_val)

    async def __aenter__(self) -> LogContext:
        """Enter the asynchronous context."""
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Exit the asynchronous context and emit log.

        Args:
            exc_type: Exception type if an exception occurred.
            exc_val: Exception value if an exception occurred.
            exc_tb: Exception traceback if an exception occurred.
        """
        self._emit(exc_val)


def log_context(
    event: str, *, logger: LoggerProtocol | None = None, level: str = "info", include_error: bool = True, **fields: Any
) -> LogContext:
    """Create a logging context manager.

    This is a convenience function for creating LogContext instances.

    Args:
        event: Base event name for the context.
        logger: Logger instance to use. Defaults to the default logger.
        level: Log level for successful completion.
        **fields: Initial fields to include in the log.

    Returns:
        A LogContext instance for use with 'with' or 'async with'.

    Example:
        with log_context("processing_data", user_id=123):
            # ... do work ...
            pass  # Logs "processing_data.done" on exit
    """
    try:
        lg = logger if logger is not None else get_logger(DEFAULT_LOGGER_NAME)
    except Exception:
        lg = None
    return LogContext(event, logger_instance=lg, level=level, include_error=include_error, **fields)


def no_log(fn: Any) -> Any:
    """Mark a function to be excluded from log_class decoration.

    Use this decorator on methods that should not be automatically
    logged when using @log_class on the containing class.

    Args:
        fn: The function to mark as excluded from logging.

    Returns:
        The same function with a _no_log marker attribute.

    Example:
        @log_class
        class MyClass:
            def public_method(self):
                pass  # This will be logged

            @no_log
            def internal_method(self):
                pass  # This will NOT be logged
    """
    fn._no_log = True
    return fn


def log_class(
    cls: Any = None,
    *,
    default: bool = True,
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    skip_private: bool = True,
    include_result: bool = False,
    level: str = "info",
    filter: Callable[..., bool] | None = None,
    include_args: bool = True,
    redact_fields: Iterable[str] = (),
    include_error: bool = True,
    include_duration: bool = False,
) -> Any:
    """Decorator for automatic class method logging.

    This decorator wraps all methods of a class with log_calls.
    It automatically injects a logger instance into the class.

    Args:
        cls: The class to decorate (when used without parentheses).
        default: If True, log all methods except those in exclude.
                 If False, only log methods in include. Explicit excludes win.
        include: List of method names to always log.
        exclude: List of method names to never log.
        skip_private: Whether to skip methods starting with underscore.
        include_result: Whether to include return values in logs.
        level: Log level (debug, info, warning, error).
        include_args: Capture named input arguments (default True).
        redact_fields: Top-level argument names to mask.
        include_error: Include original exception text/object (default True).
        include_duration: Include duration_ms (default False).
        filter: Optional callable for conditional logging. Receives function arguments
                and optionally `func_name` as keyword argument if the callable accepts it.
                Returns True to log, False to skip. Applied to all methods.

    Returns:
        The decorated class with method logging enabled.

    Example:
        @log_class
        class MyService:
            def process(self, data):
                return data.upper()  # Automatically logged

        @log_class(exclude=["internal_helper"])
        class MyService:
            def process(self, data):
                return data.upper()

            def internal_helper(self):
                pass  # Not logged

        # Filter by arguments only
        @log_class(filter=lambda self, value: value > 100)
        class Processor:
            def process(self, value):
                return value * 2

        # Filter by function name (must accept func_name or **kwargs)
        @log_class(filter=lambda self, *args, func_name="", **kwargs: "process" in func_name)
        class ConditionalService:
            def process(self, value):
                return value * 2  # Only logs for methods with "process" in name
    """

    level = validate_level(level)
    include_names, exclude_names = set(include or ()), set(exclude or ())
    redacted = (redact_fields,) if isinstance(redact_fields, str) else tuple(redact_fields)

    def decorator(klass: Any) -> Any:
        own_init = klass.__dict__.get("__init__")
        if own_init is not None and not getattr(own_init, "_logcraft_init", False):

            @functools.wraps(own_init)
            def _patched_init(self: Any, *args: Any, **kwargs: Any) -> None:
                own_init(self, *args, **kwargs)
                try:
                    if not getattr(self, "_log", None):
                        self._log = get_logger(klass.__module__)
                except Exception:
                    pass

            _patched_init._logcraft_init = True
            klass.__init__ = _patched_init

        for name, obj in list(klass.__dict__.items()):
            fn = obj.__func__ if isinstance(obj, (staticmethod, classmethod)) else obj
            if not isinstance(fn, types.FunctionType):
                continue
            if name.startswith("__") and name.endswith("__"):
                continue
            if name in exclude_names or (skip_private and name.startswith("_") and name not in include_names):
                continue
            if getattr(obj, "_no_log", False) or getattr(fn, "_no_log", False) or getattr(fn, "_log_calls", False):
                continue
            if default or name in include_names:
                setattr(
                    klass,
                    name,
                    log_calls(
                        obj,
                        include_result=include_result,
                        level=level,
                        filter=filter,
                        include_args=include_args,
                        redact_fields=redacted,
                        include_error=include_error,
                        include_duration=include_duration,
                    ),
                )
        return klass

    if cls is not None:
        return decorator(cls)
    return decorator


def setup_logging(
    name: str = DEFAULT_LOGGER_NAME,
    level: str | None = None,
    log_dir: str | Path | None = None,
    backend: str = "stdlib",
    **options: Any,
) -> LoggerProtocol:
    """Set up logging with console and optional file output.

    Explicitly configure logcraft-owned handlers. Existing application handlers
    are preserved by default; repeated setup replaces only logcraft-owned handlers.

    Args:
        name: Logger name. Defaults to "logcraft".
        level: Log level (DEBUG, INFO, WARNING, ERROR).
               Defaults to LOG_LEVEL env var or INFO.
        log_dir: Directory for log files. Defaults to LOGCRAFT_LOG_DIR env var or "logs".
        backend: Logging backend - "stdlib" (default) or "loguru".
        **options: Backend-specific options.

    Returns:
        A Logger instance for the specified name.

    Example:
        # Basic setup with stdlib (default)
        log = setup_logging()

        # Use loguru backend
        log = setup_logging(backend="loguru", level="DEBUG")

        # Custom configuration
        log = setup_logging(
            level="DEBUG",
            log_dir="var/logs",
            backend="stdlib",
        )
    """
    global _initialized, _backend
    if backend not in {"stdlib", "loguru"}:
        raise ValueError(f"Unknown backend: {backend!r}. Use 'stdlib' or 'loguru'.")
    raw_level = (level or os.getenv("LOG_LEVEL") or "INFO").upper()
    effective_dir = str(log_dir if log_dir is not None else os.getenv("LOGCRAFT_LOG_DIR", DEFAULT_LOG_DIR))
    with _config_lock:
        target = get_stdlib_backend() if backend == "stdlib" else get_loguru_backend()
        target.setup(level=raw_level, log_dir=effective_dir, **options)
        if _backend is not None and _backend is not target:
            _backend.close()
        _backend = target
        _initialized = True
        return target.get_logger(name)


def get_logger(name: str = DEFAULT_LOGGER_NAME) -> LoggerProtocol:
    """Retrieve a logger without implicitly altering the application's logging."""
    return _get_current_backend().get_logger(name)
