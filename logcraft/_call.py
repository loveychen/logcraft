"""Call inspection and emission policy, shared by sync and async wrappers."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from typing import Any

REDACTED = "[REDACTED]"
_RESERVED_FIELDS = frozenset({"event_name", "result", "error", "error_type", "duration_ms"})
_LEVELS = frozenset({"debug", "info", "warning", "error"})


def validate_level(level: str) -> str:
    normalized = level.lower()
    if normalized not in _LEVELS:
        raise ValueError(f"Unsupported event level: {level!r}")
    return normalized


def signature_of(fn: Callable[..., Any]) -> inspect.Signature | None:
    try:
        return inspect.signature(fn)
    except (TypeError, ValueError):
        return None


def safe_fields(fields: Mapping[str, Any], redact: frozenset[str] = frozenset()) -> dict[str, Any]:
    """Keep ordinary names flat while preserving both arguments and reserved metadata."""
    result: dict[str, Any] = {}
    occupied = set(fields) | _RESERVED_FIELDS
    for key, value in fields.items():
        name = key
        if name in _RESERVED_FIELDS:
            name = f"arg_{key}"
            while name in occupied:
                name = f"arg_{name}"
        occupied.add(name)
        result[name] = REDACTED if key in redact else value
    return result


class CallSpec:
    """Compile signatures once; bind and inspect a call at most once."""

    __slots__ = ("signature", "filter", "filter_signature", "receiver", "redact")

    def __init__(self, fn: Callable[..., Any], filter_fn: Callable[..., bool] | None, redact: Iterable[str]) -> None:
        self.signature = signature_of(fn)
        self.filter = filter_fn
        self.filter_signature = signature_of(filter_fn) if filter_fn is not None else None
        first = next(iter(self.signature.parameters), None) if self.signature is not None else None
        self.receiver = first if first in {"self", "cls"} else None
        self.redact = frozenset([redact] if isinstance(redact, str) else redact)

    def bind(self, args: tuple[Any, ...], kwargs: dict[str, Any]) -> inspect.BoundArguments | None:
        if self.signature is None:
            return None
        try:
            bound = self.signature.bind(*args, **kwargs)
            bound.apply_defaults()
            return bound
        except TypeError:
            # Invalid business calls should raise their original Python error.
            return None

    def should_log(
        self, bound: inspect.BoundArguments | None, event: str, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> bool:
        if self.filter is None:
            return True
        try:
            if bound is None or self.filter_signature is None:
                return bool(self.filter(*args, **kwargs))
            available = dict(bound.arguments)
            for key, param in bound.signature.parameters.items():
                if param.kind is inspect.Parameter.VAR_KEYWORD:
                    for name, value in bound.arguments.get(key, {}).items():
                        available.setdefault(name, value)
            available["func_name"] = event
            params = self.filter_signature.parameters
            # A variadic filter receives the positional call as before; otherwise
            # select explicitly named fields, including positional-only parameters.
            if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params.values()):
                positional = list(bound.args)
                partial = self.filter_signature.bind_partial(*positional)
                consumed = set(partial.arguments)
            else:
                positional = []
                consumed = set()
                for p in params.values():
                    if p.kind is inspect.Parameter.POSITIONAL_ONLY:
                        if p.name in available:
                            positional.append(available[p.name])
                        elif p.default is not inspect.Parameter.empty:
                            positional.append(p.default)
                        else:
                            raise TypeError(f"Missing filter parameter {p.name}")
                        consumed.add(p.name)

            named = {
                name: available[name]
                for name, p in params.items()
                if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
                and name in available
                and name not in consumed
            }
            if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
                named.update(
                    {k: v for k, v in available.items() if k not in consumed and k not in params and k not in named}
                )
            return bool(self.filter(*positional, **named))
        except Exception:
            # Filters decide observability only. Keep the historical fail-open policy.
            return True

    def capture(
        self, bound: inspect.BoundArguments | None, args: tuple[Any, ...], kwargs: dict[str, Any]
    ) -> dict[str, Any]:
        if bound is None:
            # Unknown binding cannot be reliably sanitized by argument name.
            fields = {} if self.redact else {"args": args, "kwargs": kwargs}
        else:
            fields = dict(bound.arguments)
            if self.receiver:
                fields.pop(self.receiver, None)
            if self.redact:
                for name, param in bound.signature.parameters.items():
                    if param.kind is inspect.Parameter.VAR_KEYWORD and name in fields:
                        fields[name] = {k: REDACTED if k in self.redact else v for k, v in fields[name].items()}
        return safe_fields(fields, self.redact)


def emit_safely(logger: Any, level: str, event: str, fields: dict[str, Any]) -> None:
    """Instrumentation must not replace a business result or ordinary exception."""
    if logger is None:
        return
    # Do not recursively log a logging failure or swallow process-control exceptions.
    with suppress(Exception):
        getattr(logger, level)(event, **fields)
