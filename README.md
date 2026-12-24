# logcraft-aop

[中文文档](https://github.com/loveychen/logcraft/blob/main/README_zh.md) · [Migration guide](https://github.com/loveychen/logcraft/blob/main/docs/migration.md) · [Changelog](https://github.com/loveychen/logcraft/blob/main/CHANGELOG.md)

Lightweight AOP-style logging for Python 3.10+. Standard-library logging is the
default; Loguru is optional. Decorators and context managers emit structured
completion or error events without managing business retries.

> **Contract:** a decorated invocation executes once. Logging and filter failures
> do not replace its return value or ordinary business exception. A failing filter
> falls back to logging; process-control exceptions are not swallowed.

## Install

```bash
pip install logcraft-aop
# Optional alternative backend
pip install 'logcraft-aop[loguru]'
```

## Quick start

```python
from logcraft import get_logger, log_calls, log_class, log_context, no_log, setup_logging

setup_logging(level="INFO", enable_file=False)
logger = get_logger(__name__)

@log_calls(include_duration=True)
def add(a: int, b: int) -> int:
    return a + b

@log_calls(filter=lambda amount: amount > 100, include_result=False)
def process(amount: int = 0) -> int:
    return amount

print(add(2, 3))
process()       # returns 0, no log
process(150)   # returns 150, logs completion

with log_context("batch.process", size=10) as ctx:
    ctx.bind(processed=10)

logger.bind(request_id="r-1").info("ready", count=3)
```

Each successful invocation emits a single `<event>.done`; an ordinary exception
emits `<event>.error` and is re-raised as the original object. For example:

```text
add.done | a=2 b=3 duration_ms=0.012 result=5
```

The default text rendering differs slightly between stdlib and Loguru.
Stdlib handlers can also consume structured fields directly from the LogRecord:
`record.logcraft_event` and `record.logcraft_fields`.

## Public API

### `log_calls`

Use as `@log_calls` or `@log_calls(...)` on regular and async functions.
The original call signature is available through `inspect.signature`.

| Option | Default | Meaning |
|---|---|---|
| `message` | qualified function name | Event prefix |
| `level` | `"info"` | Completion level: debug, info, warning, error |
| `filter` | none | Callable receiving selected bound arguments; true logs, false skips |
| `include_args` | true | Capture named input arguments, excluding self/cls |
| `include_result` | true | Capture the successful return value |
| `include_error` | true | Capture the original exception; false emits only error_type |
| `redact_fields` | empty | Replace named top-level captured arguments with [REDACTED] |
| `include_duration` | false | Add body duration in milliseconds, excluding log emission |

Reserved fields (`event_name`, `result`, `error`, `error_type`, `duration_ms`)
stay available for metadata. A captured argument with one of those names is
renamed with an `arg_` prefix, repeated as needed to avoid collisions.

Filters support defaults, positional-only and keyword-only parameters, `*args`
and `**kwargs`, plus the virtual `func_name` argument. They receive the original
values (not redacted copies). If argument binding or a filter fails, the call
is still made exactly once; a filter exception does not cause a retry.

```python
@log_calls(filter=lambda amount, /: amount > 0)
def charge(amount=0):
    return amount

@log_calls(filter=lambda func_name, **kw: "payment" in func_name)
def payment(order_id, **kwargs):
    return order_id
```

### Sensitive data

Do not capture data just because it is available. Redaction is **shallow**:
named arguments (including named entries passed through variadic keyword
arguments) are masked in log fields, not in the function or filter. It does not
recursively inspect arbitrary objects, return values, or exception messages.

```python
@log_calls(include_args=False, include_result=False, include_error=False, include_duration=True)
def handle_request(payload):
    return payload

@log_calls(redact_fields=["token"], include_result=False, include_error=False)
def fetch(token, resource):
    return resource
```

For a metrics-only context, use `log_context("request", include_error=False,
request_id="r-1")` and bind only explicitly chosen fields. Application-created
sinks, log collectors and explicit exception logging have their own privacy
policies. No automatic deep redaction or durable delivery guarantee is provided.

### `log_class` and `no_log`

`@log_class` applies the same options to a class's own instance, static and
class methods. Its default `include_result=False` keeps method logs smaller.
`default=False` limits wrapping to `include`; exclusions win. Private methods
are skipped unless explicitly included or `skip_private=False`; special
methods are not wrapped. Existing log_calls/no_log markers are respected.

```python
@log_class(default=False, include=["run", "build"], include_duration=True)
class Service:
    def run(self, x):
        return x * 2

    @classmethod
    def build(cls):
        return cls()

    @no_log
    def helper(self):
        return "skip"
```

An existing receiver's `_log` is honored. Classes with a local constructor
receive a default logger when possible; free-function arguments are never
mutated to install a logger.

### `log_context` and bound loggers

```python
logger = get_logger("worker").bind(job_id="j-1")
with logger.context("load", include_error=False, size=10) as ctx:
    ctx.bind(done=10)

# async with log_context("load", include_error=False):
#     await work()
```

`log_context(event, logger=None, level="info", include_error=True, **fields)`
supports sync and async contexts. `bind(**fields)` adds fields to the context;
later fields win. Direct logger methods are `debug`, `info`, `warning`,
`error`, `exception`, `bind`, and `context` (built-in adapters).
Direct logger methods behave like normal logging calls; the best-effort
exception policy applies to instrumentation wrappers/contexts.

### Backend configuration

```python
setup_logging(
    name="myapp", level="INFO", log_dir="logs", backend="stdlib",
    enable_console=True, enable_file=True,
)
# Optional:
# setup_logging(backend="loguru", level="INFO", rotation="1 day", retention=3)
```

Environment defaults: `LOG_LEVEL` (INFO), `LOGCRAFT_LOG_DIR` (logs). Explicit
options take precedence. `get_logger()` does not configure root logging or
create files. Call `setup_logging()` at the application entry point if you
want logcraft-managed sinks. Repeated configuration removes and closes its own
handlers/sinks; switching backends also closes the previous managed output.
Stdlib setup adjusts the root level intentionally and preserves other handlers
by default; use `replace_handlers=True` only to explicitly take over root
handlers. Loguru always preserves other sinks; remove its pre-existing default
sink yourself when you want only logcraft output. Existing bound loggers remain
attached to their original backend. Invalid backend names and levels raise.

| Backend | Extra options |
|---|---|
| stdlib | `format`, `datefmt`, `replace_handlers` |
| Loguru | `rotation`, `retention`; owned sinks use diagnose/backtrace disabled |
| Both | `enable_console`, `enable_file` |

### Scope and limitations

- Regular functions, coroutine functions and ordinary class descriptors are
  supported. Generators/async generators are not instrumented through their
  iterations; use a context inside the generator.
- Cancellation and process-control exceptions (such as KeyboardInterrupt)
  propagate. Logging is best effort and does not promise delivery.
- Explicit setup should take place before worker threads start. Backend
  configuration is serialized, but in-flight logging is not a transactional sink swap.
- Neither decorator nor logger installs a retry mechanism.

## Related projects

See [implementation comparison and positioning](https://github.com/loveychen/logcraft/blob/main/docs/comparison.md) for
direct alternatives (logwrap, logdecorator, Autologging) and complementary
logging layers (structlog, Loguru, Eliot).

Runnable examples:

```bash
python -m examples.quickstart
python -m examples.structured
```

The second demonstrates a custom stdlib handler that emits only selected fields. See [the local benchmark](https://github.com/loveychen/logcraft/blob/main/docs/benchmark.md) for a reproducible microbenchmark and its limitations.

## Development

```bash
python -m pip install -e '.[loguru]' pytest pytest-asyncio ruff build twine
python -m pytest -q
ruff check logcraft tests benchmarks examples
ruff format --check logcraft tests benchmarks examples
python -m build
twine check dist/*
```

CI runs the supported Python versions both with and without Loguru. Publishing
is intentionally tag-triggered; see [RELEASE.md](https://github.com/loveychen/logcraft/blob/main/RELEASE.md). The proposed
changes are not a published package until a maintainer chooses a new version
and tags a tested commit.

## License

[MIT](https://github.com/loveychen/logcraft/blob/main/LICENSE).
