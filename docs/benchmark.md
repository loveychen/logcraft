# Local decorator overhead check

This is a microbenchmark of a tiny function using a dummy sink, not file,
network, concurrency or business-application throughput. The base revision is
f7bc4cf3a791240aa601b52379e95c6301dfddb2. Both arms used the same Python 3.12
cloud runner, 50,000 invocations x 7 repetitions per case; median wall-clock
microseconds per invocation. The baseline and refactor were run consecutively
on the same runner, not interleaved; numbers are illustrative only.

| Case | Baseline (us) | Refactor (us) | Reduction |
|---|---:|---:|---:|
| Plain function | 0.10 | 0.09 | noise control |
| Logged | 16.72 | 7.98 | 52% |
| Filtered skip | 12.93 | 9.06 | 30% |
| Filtered log | 27.78 | 14.13 | 49% |

For your environment, place the same benchmark script outside both checkouts
and select each source directory via PYTHONPATH using the same interpreter.
Run `python benchmarks/decorator_overhead.py` from the current checkout with
`PYTHONPATH=.` or install the current package first. Compare medians and raw
samples. Keep the sink and arguments fixed. Profile real workloads separately.

A second run using the final checked-in benchmark script (20,000 calls x 5)
gave medians of 15.87 → 9.15 us (logged), 13.30 → 10.47 us (filtered skip),
and 33.78 → 13.63 us (filtered log), respectively. The plain-control median
also changed from 0.05 to 0.11 us, illustrating runner noise. Avoid presenting
either run as a guaranteed production speedup.
