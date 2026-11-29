# Local benchmark

Run from the repository root after installing the backend requirements.

```sh
python -m scripts.benchmark --optimize
```

The benchmark uses all seven shipped architecture and workload fixtures directly in Python. It reports the median wall time of three graph analyses and three simulations per fixture, with a separate `tracemalloc` pass for peak Python allocations. Each timing run checks that its seeded summary matches the preceding run. The optional Commerce experiment records one timed optimization call. All fixture workloads use Poisson arrivals and seed 42.

Recorded on Windows 11 (AMD64), Intel Core i7-11800H with 8 cores and 16 logical CPUs, Python 3.13.1, NetworkX 3.7, Pydantic 2.14.4, and SimPy 4.1.2. The worktree predated its first Git commit during measurement. The SHA-256 of the benchmarked analysis, optimization, schema, simulation, and template sources was `7bd3273c02e8a514f82674b233b10bc765771207db83feabde47a57cce0ab0de`.

| Scenario | Nodes / edges | Workload | Graph analysis (ms) | Simulation (ms) | Peak Python MiB | Arrivals | Successes/s | Simulated p95 (ms) | Errors |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Commerce Platform | 8/8 | 20s × 175/s | 0.296 | 256.0 | 0.38 | 3,430 | 115.45 | 525.71 | 31.99% |
| Banking Transactions | 8/7 | 20s × 75/s | 0.327 | 205.3 | 0.19 | 1,484 | 73.90 | 181.12 | 0.00% |
| Realtime Messaging | 7/6 | 20s × 260/s | 0.279 | 670.3 | 0.81 | 5,153 | 257.30 | 27.41 | 0.00% |
| Video Streaming | 4/3 | 20s × 550/s | 0.275 | 397.3 | 0.55 | 10,899 | 544.45 | 71.13 | 0.00% |
| News API | 6/6 | 20s × 320/s | 0.263 | 456.3 | 0.41 | 6,417 | 320.20 | 43.98 | 0.00% |
| ML Inference | 6/5 | 20s × 90/s | 0.308 | 175.5 | 0.19 | 1,747 | 86.75 | 295.65 | 0.00% |
| Trading Platform | 7/6 | 20s × 420/s | 0.269 | 1,098.2 | 1.06 | 8,388 | 399.55 | 357.77 | 3.46% |

The wall times measure the local analysis and engine calls. Peak memory tracks Python allocations during the traced simulation. Throughput divides successful requests by simulated time. Error rates and p95 use completed foreground requests. Failures and remaining in-flight requests account for the difference between arrivals and successes.

## Commerce what-if experiment

The optimizer replayed the same 20-second, 175-requests-per-second workload and seed for the baseline and each candidate. It completed in 1.24 seconds on the measured machine.

| Candidate | Successes/s | Simulated p95 (ms) | Availability | Configured cost/hour | Pareto frontier |
| --- | ---: | ---: | ---: | ---: | --- |
| Baseline | 115.45 | 525.71 | 68.01% | $0.850 | Yes |
| Add a replica to PostgreSQL | 171.20 | 87.11 | 100.00% | $1.090 | Yes |
| Raise the hit rate at Redis Cache | 128.35 | 525.81 | 75.54% | $0.850 | Yes |
| Reduce replicas at Catalog Service | 117.10 | 525.73 | 69.07% | $0.822 | Yes |

Under this workload, the baseline PostgreSQL node reached 99.8% saturation. The extra replica candidate lowered simulated p95 by 438.60 ms and raised successful throughput by 55.75 req/s at $0.240 more per hour in configured compute cost. The table reflects a single seed, its observation horizon, and the supplied prices.
