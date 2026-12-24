from __future__ import annotations

import io
import logging

import pytest

from logcraft import _core, get_logger, setup_logging
from logcraft._loguru_backend import HAS_LOGURU, LoguruBackend
from logcraft._stdlib_backend import StdlibLogger


@pytest.fixture
def isolated_root(monkeypatch):
    root = logging.getLogger()
    original = root.handlers[:]
    original_level = root.level
    monkeypatch.setattr(_core, "_backend", None)
    monkeypatch.setattr(_core, "_initialized", False, raising=False)
    from logcraft import _loguru_backend, _stdlib_backend

    monkeypatch.setattr(_stdlib_backend, "_stdlib_backend", None)
    monkeypatch.setattr(_loguru_backend, "_loguru_backend", None)
    root.handlers = []
    try:
        yield root
    finally:
        for handler in root.handlers:
            if handler not in original:
                handler.close()
        root.handlers = original
        root.setLevel(original_level)


def test_get_logger_does_not_configure_root(isolated_root, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = isolated_root
    baseline = root.handlers[:]
    root.setLevel(logging.ERROR)
    external = logging.StreamHandler(io.StringIO())
    root.addHandler(external)
    get_logger("test")
    assert root.handlers == [*baseline, external]
    assert root.level == logging.ERROR
    assert not (tmp_path / "logs").exists()


def test_configuration_preserves_external_handlers_and_reconfigures(isolated_root, tmp_path):
    root = isolated_root
    baseline = root.handlers[:]
    other = logging.StreamHandler(io.StringIO())
    root.addHandler(other)
    setup_logging(level="DEBUG", log_dir=tmp_path, enable_file=False)
    assert other in root.handlers
    assert len(root.handlers) == len(baseline) + 2
    old_owned = next(h for h in root.handlers if h is not other and h not in baseline)
    setup_logging(level="WARNING", log_dir=tmp_path, enable_console=False, enable_file=True)
    assert root.level == logging.WARNING
    assert other in root.handlers
    assert old_owned not in root.handlers
    assert len(root.handlers) == len(baseline) + 2
    get_logger("integration").warning("test", code=42)
    assert "code=42" in (tmp_path / "logcraft.log").read_text()


def test_setup_validation(isolated_root, tmp_path):
    baseline = isolated_root.handlers[:]
    with pytest.raises(ValueError, match="backend"):
        setup_logging(backend="unknown")
    with pytest.raises(ValueError, match="level"):
        setup_logging(level="undefined", log_dir=tmp_path)
    assert isolated_root.handlers == baseline


def test_stdlib_structured_record_and_disabled_repr(caplog):
    class BadRepr:
        def __repr__(self):
            raise AssertionError("repr must not happen at disabled level")

    inner = logging.getLogger("structured.check")
    logger = StdlibLogger(inner).bind(request_id="r")
    with caplog.at_level(logging.INFO, logger=inner.name):
        logger.debug("disabled", expensive=BadRepr())
        logger.info("ready", result=3)
    record = caplog.records[-1]
    assert record.logcraft_event == "ready"
    assert record.logcraft_fields == {"request_id": "r", "result": 3}
    assert "ready" in record.getMessage()


def test_stdlib_unprintable_fields_do_not_break_logging(caplog):
    class BadRepr:
        def __repr__(self):
            raise ValueError("no repr")

    logger = StdlibLogger(logging.getLogger("badrepr"))
    with caplog.at_level(logging.INFO, logger="badrepr"):
        logger.info("safe", value=BadRepr())
    assert "<unprintable BadRepr>" in caplog.text


@pytest.mark.skipif(not HAS_LOGURU, reason="optional dependency not installed")
def test_loguru_preserves_external_sink_and_literal_braces(tmp_path):
    from loguru import logger

    received = []
    sid = logger.add(received.append, format="{message}", level="DEBUG")
    backend = LoguruBackend()
    try:
        backend.setup(level="DEBUG", log_dir=str(tmp_path), enable_console=False, enable_file=True)
        backend.get_logger("test").info("literal {value}", data={"value": "{oops}"})
        assert received and "literal {value}" in str(received[-1])
        contents = (tmp_path / "logcraft.log").read_text()
        assert "literal {value}" in contents and "{oops}" in contents
        backend.setup(level="INFO", enable_console=False, enable_file=False)
        backend.get_logger("test").info("third party retained")
        assert "third party retained" in str(received[-1])
    finally:
        backend.close()
        logger.remove(sid)


@pytest.mark.skipif(not HAS_LOGURU, reason="optional dependency not installed")
def test_switching_removes_only_owned_handlers(isolated_root, tmp_path):
    baseline = isolated_root.handlers[:]
    external = logging.StreamHandler(io.StringIO())
    isolated_root.addHandler(external)
    setup_logging(backend="stdlib", level="INFO", log_dir=tmp_path, enable_file=False)
    setup_logging(backend="loguru", level="INFO", log_dir=tmp_path, enable_console=False, enable_file=False)
    assert isolated_root.handlers == [*baseline, external]
    setup_logging(backend="stdlib", level="INFO", log_dir=tmp_path, enable_console=False, enable_file=False)
    assert isolated_root.handlers == [*baseline, external]
