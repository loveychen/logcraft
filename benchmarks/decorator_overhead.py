"""Compare wrappers with a dummy sink; does not benchmark real sinks or I/O."""

from __future__ import annotations

import argparse
import json
import statistics
import timeit
from unittest.mock import patch

from logcraft import _core, log_calls


class Sink:
    def info(self, event_name, **fields):
        pass

    def error(self, event_name, **fields):
        pass


def plain(x, y=1):
    return x + y


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--calls", type=int, default=50_000)
    parser.add_argument("--repeats", type=int, default=7)
    args = parser.parse_args()
    cases = {
        "plain": plain,
        "logged": log_calls(plain),
        "filtered_skip": log_calls(plain, filter=lambda x: x < 0),
        "filtered_log": log_calls(plain, filter=lambda x: x > 0),
    }
    with patch.object(_core, "get_logger", lambda name: Sink()):
        for label, fn in cases.items():
            samples = timeit.repeat(lambda fn=fn: fn(3), number=args.calls, repeat=args.repeats)
            print(
                json.dumps(
                    {
                        "case": label,
                        "median_us": statistics.median(samples) * 1e6 / args.calls,
                        "samples_us": [round(x * 1e6 / args.calls, 3) for x in samples],
                    }
                )
            )


if __name__ == "__main__":
    main()
