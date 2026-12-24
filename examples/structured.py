"""A stdlib JSON handler that selects explicit fields, rather than parsing text."""

import json
import logging

from logcraft import log_calls


class JsonHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        fields = getattr(record, "logcraft_fields", {})
        # Select only known fields. In particular, do not serialize arbitrary
        # objects or raw exception text as a fallback.
        allowed = {key: fields[key] for key in ("duration_ms", "error_type") if key in fields}
        print(
            json.dumps({"event": getattr(record, "logcraft_event", record.name), "level": record.levelname, **allowed})
        )


@log_calls(include_args=False, include_result=False, include_error=False, include_duration=True)
def run(secret: str) -> str:
    return secret


def main() -> None:
    # The application owns its logging config. Logcraft does not reset it.
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = JsonHandler()
    logger.addHandler(handler)
    try:
        assert run("not-a-real-token") == "not-a-real-token"
    finally:
        logger.removeHandler(handler)
        handler.close()


if __name__ == "__main__":
    main()
