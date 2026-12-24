# logcraft-aop

[English](https://github.com/loveychen/logcraft/blob/main/README.md) · [迁移说明](https://github.com/loveychen/logcraft/blob/main/docs/migration.md) · [更新记录](https://github.com/loveychen/logcraft/blob/main/CHANGELOG.md)

轻量级、框架无关的 Python 3.10+ AOP 日志工具。默认使用标准库 logging，
可选 Loguru。通过装饰器和上下文管理器记录结构化的完成或异常事件。

> **核心约定：** 被装饰的函数只执行一次。日志和过滤器故障不改变业务返回值，
> 不覆盖原始业务异常。过滤器异常时默认记录日志；不吞掉进程控制类异常。

## 安装

```bash
pip install logcraft-aop
# 可选 Loguru 后端
pip install 'logcraft-aop[loguru]'
```

## 快速开始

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
process()       # 返回 0，不记录日志
process(150)   # 返回 150，记录完成事件

with log_context("batch.process", size=10) as ctx:
    ctx.bind(processed=10)

logger.bind(request_id="r-1").info("ready", count=3)
```

成功执行记录一个 `<event>.done`，普通异常记录 `<event>.error` 并重新抛出
同一个异常对象。

```text
add.done | a=2 b=3 duration_ms=0.012 result=5
```

stdlib 和 Loguru 的默认文本格式略有不同。stdlib 的自定义 Handler 还可以从
LogRecord 读取 `record.logcraft_event` 和 `record.logcraft_fields`，
直接获得结构化字段，无须解析字符串。

## 公共 API

### `log_calls`

支持 `@log_calls` 和 `@log_calls(...)`，适用于同步函数及协程函数。
`inspect.signature` 可读取原函数签名。

| 参数 | 默认值 | 含义 |
|---|---|---|
| `message` | 函数限定名 | 事件前缀 |
| `level` | `"info"` | 完成事件级别：debug、info、warning、error |
| `filter` | 无 | 根据绑定参数返回布尔值；false 只跳过日志 |
| `include_args` | true | 捕获输入参数（不含 self/cls） |
| `include_result` | true | 捕获返回值 |
| `include_error` | true | 捕获原异常；false 仅记录 error_type |
| `redact_fields` | 空 | 将指定顶层参数值替换为 [REDACTED] |
| `include_duration` | false | 记录业务执行耗时（毫秒，不含日志发送） |

`event_name`、`result`、`error`、`error_type`、`duration_ms` 是保留元数据字段。
若业务参数同名，记录时自动添加 `arg_` 前缀，必要时重复添加，以保留所有原始字段。

过滤器支持默认值、仅位置参数、仅关键字参数、`*args`、`**kwargs`，
以及特殊参数 `func_name`。过滤器接收原始值，而非脱敏后的副本。
参数绑定或过滤器失败不会触发重复执行业务。

```python
@log_calls(filter=lambda amount, /: amount > 0)
def charge(amount=0):
    return amount

@log_calls(filter=lambda func_name, **kw: "payment" in func_name)
def payment(order_id, **kwargs):
    return order_id
```

### 隐私与敏感数据

建议按需采集，而非把所有输入和输出都写入日志。脱敏仅适用于指定的顶层参数，
也支持通过 `**kwargs` 传入的命名参数；不会递归检查任意对象、返回值或异常文本。

```python
@log_calls(include_args=False, include_result=False, include_error=False, include_duration=True)
def handle_request(payload):
    return payload

@log_calls(redact_fields=["token"], include_result=False, include_error=False)
def fetch(token, resource):
    return resource
```

如果只需要指标，可使用 `log_context("request", include_error=False, request_id="r-1")`，
只绑定明确选择的字段。外部 sink、采集器及主动的异常日志需要各自的隐私控制；
本工具不承诺深度脱敏或可靠送达。

### `log_class` 和 `no_log`

`@log_class` 对类自身定义的实例方法、静态方法、类方法应用同样的选项。
默认 `include_result=False`。当 `default=False` 时只包装 `include`；
`exclude` 优先。私有方法默认跳过，显式加入 `include` 或设置
`skip_private=False` 可启用；特殊方法不包装。已有 log_calls/no_log 标记会保留。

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

若实例/类已有 `_log` 则优先使用；定义了自身构造函数的类会尽力注入默认 logger。
不会再修改普通函数的任意首个参数。

### `log_context` 与绑定字段

```python
logger = get_logger("worker").bind(job_id="j-1")
with logger.context("load", include_error=False, size=10) as ctx:
    ctx.bind(done=10)

# async with log_context("load", include_error=False):
#     await work()
```

`log_context(event, logger=None, level="info", include_error=True, **fields)`
支持同步和异步上下文；`bind` 补充字段，后绑定的同名字段优先。
内置 logger 提供 debug、info、warning、error、bind 和 context。
直接调用 logger 遵循后端日志语义；装饰器和上下文的日志发送采用 best-effort 策略。

### 后端配置

```python
setup_logging(
    name="myapp", level="INFO", log_dir="logs", backend="stdlib",
    enable_console=True, enable_file=True,
)
# 可选:
# setup_logging(backend="loguru", level="INFO", rotation="1 day", retention=3)
```

环境变量默认值：`LOG_LEVEL` 为 INFO，`LOGCRAFT_LOG_DIR` 为 logs。
显式参数优先。仅调用 `get_logger()` 不再初始化全局 logging 或创建日志文件；
如需要 logcraft 管理输出，在应用入口显式 setup。重复 setup 会清理并重新设置
自己管理的 handler/sink，切换后端时也会关闭上一后端自有输出。

stdlib 显式 setup 会调整 root 日志级别，但默认保留外部 handlers；
仅在需要接管时传入 `replace_handlers=True`。Loguru 始终保留外部 sinks；
若只想使用 logcraft 输出，请由应用移除原有默认 sink。已绑定的 logger
仍然属于原后端。无效后端名和级别会明确报错。

| 后端 | 额外选项 |
|---|---|
| stdlib | `format`、`datefmt`、`replace_handlers` |
| Loguru | `rotation`、`retention`；自有 sink 默认关闭 diagnose/backtrace |
| 共用 | `enable_console`、`enable_file` |

### 范围和限制

- 支持普通函数、协程函数、实例方法及常用描述符；生成器的迭代阶段未自动包装，
  请在生成器内部使用上下文。
- 取消、KeyboardInterrupt 等进程控制异常正常传播。日志尽力发送，非可靠消息队列。
- 建议在启动工作线程前完成配置。后端配置序列化，但不保证正在发送的日志原子切换。
- 不包含业务重试机制。

## 竞品与技术定位

参见[实现对照与定位](https://github.com/loveychen/logcraft/blob/main/docs/comparison.md)：比较 logwrap、logdecorator、Autologging
与 structlog、Loguru、Eliot 的职责和设计取舍。

可直接运行的示例：

```bash
python -m examples.quickstart
python -m examples.structured
```

第二个示例展示只输出白名单字段的 stdlib Handler。性能测试方法与边界参见[本地基准](https://github.com/loveychen/logcraft/blob/main/docs/benchmark.md)。

## 开发

```bash
python -m pip install -e '.[loguru]' pytest pytest-asyncio ruff build twine
python -m pytest -q
ruff check logcraft tests benchmarks examples
ruff format --check logcraft tests benchmarks examples
python -m build
twine check dist/*
```

CI 覆盖声明支持的 Python 版本、有/无 Loguru 两种环境。
发布改为显式 tag 触发，参见 [RELEASE.md](https://github.com/loveychen/logcraft/blob/main/RELEASE.md)。
当前改动尚未发布，维护者确认后再更新版本号、打 tag。

## 许可证

[MIT](https://github.com/loveychen/logcraft/blob/main/LICENSE)。
