"""Runnable example: python -m examples.quickstart (from repository root)."""

import asyncio

from logcraft import get_logger, log_calls, log_class, log_context, no_log, setup_logging


@log_calls(filter=lambda amount: amount > 0, include_duration=True)
def total(amount: int = 0) -> int:
    return amount * 2


@log_class(include_result=False, exclude=["helper"])
class Service:
    async def work(self, item: str) -> str:
        await asyncio.sleep(0)
        return item.upper()

    @staticmethod
    def normalize(value: str) -> str:
        return value.strip()

    @no_log
    def helper(self) -> str:
        return "helper"


@log_calls(include_args=False, include_result=False, include_error=False, include_duration=True)
def fail(token: str) -> None:
    raise ValueError("synthetic secret: " + token)


async def main() -> None:
    setup_logging(level="INFO", enable_file=False)
    logger = get_logger("example").bind(request_id="demo")
    assert total() == 0
    assert total(3) == 6
    worker = Service()
    assert worker.normalize(" ok ") == "ok"
    assert await worker.work("ok") == "OK"
    assert worker.helper() == "helper"
    async with logger.context("batch", include_error=False, size=1) as ctx:
        ctx.bind(processed=1)
    with log_context("summary", size=1):
        logger.info("ready", count=1)
    try:
        fail("not-a-real-token")
    except ValueError as exc:
        assert str(exc) == "synthetic secret: not-a-real-token"
    else:
        raise AssertionError("Business exception was swallowed")


if __name__ == "__main__":
    asyncio.run(main())
