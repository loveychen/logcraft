# Related implementations and positioning / 竞品与定位

Evidence: public maintainer documentation consulted on 2026-12-24. This is a
comparison of documented capabilities, not a performance ranking or a claim
that a project lacks features not mentioned here. The Logcraft column concerns
the **unreleased refactor**, not the currently published wheel.

## Direct alternatives: automatic function instrumentation

| Project | Interface and focus | Useful design lesson for Logcraft |
|---|---|---|
| [logwrap 11.2.0](https://pypi.org/project/logwrap/11.2.0/) | Function call, return and error diagnostics with readable complex-object representations; argument exclusion, exception detail controls, representation bounds and preprocessing hooks. | Avoid oversized fields and make capture policy explicit. Logcraft's focus is compact structured completion/error events and backend adapters, not pretty-printing arbitrary object graphs. |
| [logdecorator 2.5](https://pypi.org/project/logdecorator/2.5/) | Separate start/end/error decorators with message templates and corresponding async decorators. Error propagation is configurable. | Support concrete lifecycle needs while keeping the same decorator for both sync and async. Do not turn observation into an error-handling policy by default. |
| [Autologging 1.3](https://autologging.readthedocs.io/en/latest/) | Logger injection and class/function flow tracing with a dedicated TRACE level; includes generator iteration events and a no-op mode. | A disabled instrumentation path should be inexpensive, and class wrapping should preserve method descriptors. Logcraft does not currently instrument generator iteration. |

## Complementary logging and observability layers

| Project | Interface and focus | Relationship |
|---|---|---|
| [structlog](https://www.structlog.org/en/stable/bound-loggers.html) | Bound context, event dictionaries and processor chains before output; [context-local fields](https://www.structlog.org/en/stable/contextvars.html). | Stronger field processing and request-scoped context; can complement automatic business call instrumentation. Dedicated structlog integration is not yet included. |
| [Loguru](https://loguru.readthedocs.io/en/latest/api/logger.html) | Logger, sinks, formatting, rotation, contextualization and exception capture. Its documented catch decorator can propagate or suppress exceptions depending on configuration. | Logcraft already supports Loguru as an optional backend. It should not duplicate the sink ecosystem. |
| [Eliot](https://eliot.readthedocs.io/en/stable/generating/actions.html) | Structured actions, nested causal/task context, and log_call for input/result capture. | Consider correlation and causal relationships without claiming that flat completion events are distributed traces. |

## Why Logcraft? / 为什么用 Logcraft

Logcraft is a lightweight business-call instrumentation layer, not a new
logging storage system. It automatically produces one completion or ordinary
error event per selected call, with the same sync/async interface, signature-aware
filters, class-level adoption, optional capture/redaction/duration, and a
stdlib or Loguru adapter. The focus is predictable execution semantics and
low friction for existing applications.

- Choose Logcraft when you want to add consistent function and method telemetry
  without putting repeated event-building code into business logic.
- Choose logwrap when readable, detailed object diagnostics are the priority;
  logdecorator when lifecycle-specific text templates are the priority.
- Use structlog or Loguru when you need their wider logging configuration
  and formatting ecosystem; use a tracing/action system such as Eliot or
  OpenTelemetry when you need causal spans across components.

中文定位：Logcraft 更适合作为**业务调用观测层**，而不是重新发明日志后端。
直接竞品是 logwrap、logdecorator、Autologging；structlog、Loguru、Eliot
则分别提供结构化处理器、日志输出配置和因果 action 等更完整的能力。
本次重构先稳定同步/异步、过滤、原始异常传播、字段控制和后端接入，
并不把未实施的能力写为已支持。

## Future extensions (not implemented)

1. ContextVar-based request correlation with explicit binding, token reset,
   nested scopes and async isolation tests.
2. Field processors with defined ordering and safe capture contracts; optional
   structlog adapter without mandatory third-party dependencies.
3. Optional start events or generator iteration instrumentation with an explicit
   event contract, rather than changing completion event semantics silently.
4. Explicit OpenTelemetry adapter for span correlation if needed; do not equate
   logs with distributed traces.
