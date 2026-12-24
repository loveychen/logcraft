from __future__ import annotations

from typing import Any

import pytest

from logcraft import LogContext, _core, log_calls, log_class, log_context, no_log


class SpyLogger:
    def __init__(self, records: list[tuple[str, str, dict[str, Any]]], bound: dict[str, Any] | None = None) -> None:
        self.records = records
        self.bound = bound or {}

    def bind(self, **ctx: Any) -> SpyLogger:
        return SpyLogger(self.records, {**self.bound, **ctx})

    def _emit(self, level: str, event_name: str, **fields: Any) -> None:
        self.records.append((level, event_name, {**self.bound, **fields}))

    def debug(self, event_name: str, **fields: Any) -> None:
        self._emit("debug", event_name, **fields)

    def info(self, event_name: str, **fields: Any) -> None:
        self._emit("info", event_name, **fields)

    def warning(self, event_name: str, **fields: Any) -> None:
        self._emit("warning", event_name, **fields)

    def error(self, event_name: str, **fields: Any) -> None:
        self._emit("error", event_name, **fields)

    def context(self, event: str, **fields: Any) -> LogContext:
        return LogContext(event, logger_instance=self, **fields)


@pytest.fixture
def records() -> list[tuple[str, str, dict[str, Any]]]:
    return []


@pytest.fixture
def stub_logger(monkeypatch: pytest.MonkeyPatch, records: list[tuple[str, str, dict[str, Any]]]) -> SpyLogger:
    logger = SpyLogger(records)
    monkeypatch.setattr(_core, "get_logger", lambda _name=None: logger)
    return logger


def test_log_calls_sync_success_and_error(
    records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger
) -> None:
    @log_calls
    def add(a: int, b: int) -> int:
        return a + b

    @log_calls
    def explode(x: int) -> int:
        raise ValueError("bad")

    assert add(1, 2) == 3
    with pytest.raises(ValueError):
        explode(1)
    assert any(event.endswith(".add.done") and fields.get("result") == 3 for _, event, fields in records)
    assert any(event.endswith(".explode.error") for _, event, _ in records)


@pytest.mark.asyncio
async def test_log_calls_async_success(records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger) -> None:
    @log_calls
    async def run(v: int) -> int:
        return v + 1

    assert await run(1) == 2
    assert any(event.endswith(".run.done") and fields.get("result") == 2 for _, event, fields in records)


def test_log_calls_message_and_include_result(
    records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger
) -> None:
    @log_calls(message="custom.event", include_result=False)
    def f(message: str) -> str:
        return message

    assert f("ok") == "ok"
    done = next(fields for _, event, fields in records if event == "custom.event.done")
    assert "result" not in done
    assert done["message"] == "ok"


def test_log_class_default_true_and_exclude(
    records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger
) -> None:
    @log_class(default=True, exclude=["helper"])
    class Service:
        def run(self, x: int) -> int:
            return x * 2

        def helper(self, x: int) -> int:
            return x

    s = Service()
    assert s.run(2) == 4
    assert s.helper(2) == 2
    assert any(event.endswith(".Service.run.done") for _, event, _ in records)
    assert not any(event.endswith(".Service.helper.done") for _, event, _ in records)


def test_log_class_include_and_no_log(records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger) -> None:
    @log_class(default=False, include=["run"])
    class Service:
        def run(self, x: int) -> int:
            return x

        @no_log
        def skip(self) -> str:
            return "skip"

    s = Service()
    assert s.run(3) == 3
    assert s.skip() == "skip"
    assert any(event.endswith(".Service.run.done") for _, event, _ in records)
    assert not any(event.endswith(".Service.skip.done") for _, event, _ in records)


def test_log_class_auto_inject_and_preserve_logger(
    records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger
) -> None:
    @log_class(default=True, include=["run"])
    class Auto:
        def __init__(self) -> None:
            pass

        def run(self) -> str:
            return "ok"

    @log_class(default=True, include=["run"])
    class Manual:
        def __init__(self) -> None:
            self._log = _core.get_logger("manual").bind(tag="x")

        def run(self) -> str:
            return "ok"

    a = Auto()
    m = Manual()
    assert a.run() == "ok"
    assert m.run() == "ok"
    assert hasattr(a, "_log")
    assert hasattr(m, "_log")
    assert any(event.endswith(".Auto.run.done") for _, event, _ in records)
    assert any(event.endswith(".Manual.run.done") and fields.get("tag") == "x" for _, event, fields in records)


def test_log_context_sync(records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger) -> None:
    with log_context("sync.block", k=1) as ctx:
        ctx.bind(done=True, event="kept")
    assert any(event == "sync.block.done" and fields.get("event") == "kept" for _, event, fields in records)


@pytest.mark.asyncio
async def test_log_context_async(records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger) -> None:
    logger = _core.get_logger(__name__)
    async with logger.context("async.block", q=1) as ctx:
        ctx.bind(ok=True)
    assert any(event == "async.block.done" and fields.get("ok") is True for _, event, fields in records)


def test_log_context_error(records: list[tuple[str, str, dict[str, Any]]], stub_logger: SpyLogger) -> None:
    with pytest.raises(RuntimeError), log_context("err.block", x=1):
        raise RuntimeError("boom")
    assert any(event == "err.block.error" for _, event, _ in records)


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
@pytest.mark.parametrize("fails_once", [False, True])
async def test_filtered_failure_never_retries(records, stub_logger, async_mode, fails_once):
    calls = []
    failure = ValueError("original")

    def body():
        calls.append(1)
        if not fails_once or len(calls) == 1:
            raise failure
        return 7

    if async_mode:

        @log_calls(filter=lambda: False)
        async def action():
            return body()
    else:
        action = log_calls(body, filter=lambda: False)

    with pytest.raises(ValueError) as caught:
        if async_mode:
            await action()
        else:
            action()
    assert caught.value is failure
    assert calls == [1]
    assert records == []


def test_reserved_fields_preserve_result_and_error(records, stub_logger):
    @log_calls
    def ok(result, event_name, arg_result):
        return result + 1

    @log_calls
    def fail(error):
        raise ValueError("original")

    assert ok(3, "input", "already occupied") == 4
    fields = records[-1][2]
    assert fields["result"] == 4
    assert fields["arg_event_name"] == "input"
    assert fields["arg_result"] == "already occupied"
    assert fields["arg_arg_result"] == 3
    with pytest.raises(ValueError, match="original"):
        fail("input")
    assert records[-1][2]["arg_error"] == "input"
    assert isinstance(records[-1][2]["error"], ValueError)


def test_filter_default_and_positional_only(records, stub_logger):
    @log_calls(filter=lambda x, /: x > 0)
    def action(x=-1):
        return x

    assert action() == -1
    assert action(-2) == -2
    assert records == []
    assert action(2) == 2
    assert len(records) == 1


def test_filter_keyword_only_and_kwargs(records, stub_logger):
    @log_calls(filter=lambda *, enabled=False, **kw: enabled and kw["func_name"].endswith("action"))
    def action(**kwargs):
        return kwargs

    assert action(enabled=False) == {"enabled": False}
    assert records == []
    assert action(enabled=True) == {"enabled": True}
    assert len(records) == 1


def test_filter_error_falls_back_to_logging(records, stub_logger):
    def bad_filter():
        raise RuntimeError("filter")

    @log_calls(filter=bad_filter)
    def action():
        return 42

    assert action() == 42
    assert len(records) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("async_mode", [False, True])
async def test_logging_failure_does_not_change_business_outcome(monkeypatch, async_mode):
    def logger_error(*args, **kwargs):
        raise RuntimeError("logging")

    monkeypatch.setattr(_core, "get_logger", logger_error)
    original = ValueError("business")
    count = []

    def body(fail):
        count.append(1)
        if fail:
            raise original
        return "ok"

    if async_mode:

        @log_calls
        async def action(fail):
            return body(fail)

        assert await action(False) == "ok"
        with pytest.raises(ValueError) as caught:
            await action(True)
    else:
        action = log_calls(body)
        assert action(False) == "ok"
        with pytest.raises(ValueError) as caught:
            action(True)
    assert caught.value is original
    assert len(count) == 2


def test_logger_emit_failure_and_context_preserve_errors(monkeypatch, records, stub_logger):
    def fail(*args, **kwargs):
        raise RuntimeError("sink")

    monkeypatch.setattr(stub_logger, "info", fail)
    monkeypatch.setattr(stub_logger, "error", fail)

    @log_calls
    def ok():
        return 3

    assert ok() == 3
    original = ValueError("business")

    @log_calls
    def error():
        raise original

    with pytest.raises(ValueError) as caught:
        error()
    assert caught.value is original
    with log_context("success"):
        pass
    with pytest.raises(ValueError) as caught, log_context("failure"):
        raise original
    assert caught.value is original


def test_optional_capture_controls(records, stub_logger):
    @log_calls(include_args=False, include_result=False, include_error=False, include_duration=True)
    def action(secret, *, fail=False):
        if fail:
            raise ValueError("secret marker")
        return secret

    assert action("secret marker") == "secret marker"
    assert records[-1][2].keys() == {"duration_ms"}
    assert records[-1][2]["duration_ms"] >= 0
    with pytest.raises(ValueError, match="secret marker"):
        action("secret marker", fail=True)
    assert records[-1][2]["error_type"] == "ValueError"
    assert "secret marker" not in repr(records)

    @log_calls(redact_fields=["token"], include_result=False)
    def masked(token, visible):
        return token

    assert masked("secret marker", 1) == "secret marker"
    assert records[-1][2] == {"token": "[REDACTED]", "visible": 1}


def test_class_descriptors_and_explicit_include(records, stub_logger):
    @log_class(default=True, skip_private=True, include=["_explicit"], exclude=["ignored"])
    class Service:
        @staticmethod
        def static(x):
            return x

        @classmethod
        def klass(cls):
            return cls

        @staticmethod
        @no_log
        def hidden():
            return 1

        @no_log
        @classmethod
        def hidden_cls(cls):
            return cls

        def _explicit(self):
            return 2

        def ignored(self):
            return 3

    s = Service()
    assert s.static(3) == 3
    assert s.klass() is Service
    assert s.hidden() == 1
    assert s.hidden_cls() is Service
    assert s._explicit() == 2
    assert s.ignored() == 3
    assert {event.rsplit(".Service.", 1)[1] for _, event, _ in records} == {
        "static.done",
        "klass.done",
        "_explicit.done",
    }


def test_free_function_does_not_mutate_argument(records, stub_logger):
    class Payload:
        pass

    p = Payload()

    @log_calls
    def action(payload):
        return payload

    assert action(p) is p
    assert not hasattr(p, "_log")


def test_context_error_message_can_be_excluded(records, stub_logger):
    with pytest.raises(ValueError), log_context("failure", include_error=False, error="user field"):
        raise ValueError("secret marker")
    assert records[-1][2] == {"arg_error": "user field", "error_type": "ValueError"}


def test_class_init_logging_failure_is_nonintrusive(monkeypatch):
    def unavailable(*a, **kw):
        raise RuntimeError("logging unavailable")

    monkeypatch.setattr(_core, "get_logger", unavailable)

    @log_class
    class Service:
        def __init__(self):
            self.ready = True

    assert Service().ready


def test_variadic_keyword_redaction_is_shallow_and_preserves_business_value(records, stub_logger):
    @log_calls(redact_fields=["token"], include_result=False)
    def action(**kwargs):
        return kwargs

    assert action(token="secret", mode="ok")["token"] == "secret"
    assert records[-1][2]["kwargs"] == {"token": "[REDACTED]", "mode": "ok"}


def test_logger_context_works_with_bound_fields(caplog):
    import logging

    from logcraft._stdlib_backend import StdlibLogger

    logger = StdlibLogger(logging.getLogger("context.integration")).bind(request_id="r")
    with caplog.at_level(logging.INFO, logger="context.integration"), logger.context("work", count=2):
        pass
    assert caplog.records[-1].logcraft_fields == {"request_id": "r", "count": 2}


def test_reused_decorator_does_not_exhaust_redaction_iterator(records, stub_logger):
    decorate = log_calls(redact_fields=iter(["secret"]), include_result=False)

    @decorate
    def first(secret):
        return secret

    @decorate
    def second(secret):
        return secret

    assert first("one") == "one"
    assert second("two") == "two"
    assert [fields["secret"] for _, _, fields in records] == ["[REDACTED]", "[REDACTED]"]


def test_direct_descriptor_and_double_decoration(records, stub_logger):
    class Service:
        @log_calls
        @staticmethod
        def twice(x):
            return 2 * x

        @log_calls
        @classmethod
        def cls_method(cls):
            return cls

    assert Service.twice(4) == 8
    assert Service.cls_method() is Service

    @log_calls
    @log_calls
    def action(x):
        return x

    assert action(1) == 1
    assert len(records) == 3


def test_signature_is_cached_at_decoration(records, stub_logger, monkeypatch):
    import inspect

    original = inspect.signature

    def count(*args, **kwargs):
        seen.append(args[0])
        return original(*args, **kwargs)

    seen = []
    monkeypatch.setattr(inspect, "signature", count)

    @log_calls(filter=lambda value: value > 0)
    def work(value):
        return value

    assert len(seen) == 2
    for i in range(8):
        work(i)
    assert len(seen) == 2
    assert len(records) == 7
