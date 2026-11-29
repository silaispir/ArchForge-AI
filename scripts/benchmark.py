"""Measure the shipped analysis and simulation fixtures from the repository root."""

import argparse
import hashlib
import importlib.metadata
import os
import platform
import statistics
import time
import tracemalloc
from pathlib import Path

from backend.archforge.analysis import analyze
from backend.archforge.optimization import optimize
from backend.archforge.simulation import SimulationConfig, run_simulation
from backend.archforge.templates import list_templates


def source_fingerprint() -> str:
    backend = Path(__file__).resolve().parents[1] / "backend" / "archforge"
    digest = hashlib.sha256()
    for name in ("analysis.py", "optimization.py", "schema.py", "simulation.py", "templates.py"):
        digest.update(name.encode())
        digest.update((backend / name).read_text(encoding="utf-8").encode())
    return digest.hexdigest()


def benchmark(template: dict, repeat: int) -> dict:
    architecture = template["architecture"]
    config = SimulationConfig(**template["workload"])
    analysis_times = []
    simulation_times = []
    summary = None
    for _ in range(repeat):
        start = time.perf_counter()
        analyze(architecture)
        analysis_times.append(time.perf_counter() - start)

        start = time.perf_counter()
        current_summary = run_simulation(architecture, config)["summary"]
        simulation_times.append(time.perf_counter() - start)
        if summary is not None and summary != current_summary:
            raise RuntimeError(f"Seeded results differed for {template['id']}")
        summary = current_summary

    tracemalloc.start()
    try:
        run_simulation(architecture, config)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    return dict(name=template["name"], nodes=len(architecture.nodes), edges=len(architecture.edges),
                seconds=config.duration_s, rate=config.arrival_rps, seed=config.seed,
                analysis_ms=1000 * statistics.median(analysis_times),
                simulation_ms=1000 * statistics.median(simulation_times), peak_mib=peak / 1024**2,
                requests=summary["requests"], throughput=summary["throughput_rps"],
                p95_ms=summary["p95_latency_ms"], error_rate=summary["error_rate"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=3, help="untraced timing runs per template")
    parser.add_argument("--optimize", action="store_true", help="also run the Commerce what-if experiment")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be at least one")

    print(f"Python {platform.python_version()} on {platform.system()} {platform.release()} ({platform.machine()})")
    print(f"Logical CPUs visible to Python: {os.cpu_count()}")
    print(", ".join(f"{name} {importlib.metadata.version(name)}" for name in ("networkx", "pydantic", "simpy")))
    print(f"Source SHA-256: {source_fingerprint()}")
    print(f"Median of {args.repeat} wall-time runs per scenario, plus a separate tracemalloc run per scenario.\n")
    print("| Scenario | Nodes / edges | Workload | Graph analysis (ms) | Simulation (ms) | Peak Python MiB | Arrivals | Successes/s | Simulated p95 (ms) | Errors |")
    print("| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    templates = list_templates()
    for template in templates:
        result = benchmark(template, args.repeat)
        print(
            "| {name} | {nodes}/{edges} | {seconds:g}s × {rate:g}/s, seed {seed} | {analysis_ms:.3f} | "
            "{simulation_ms:.1f} | {peak_mib:.2f} | {requests:,} | {throughput:.2f} | {p95_ms:.2f} | {error_rate:.2%} |"
            .format(**result), flush=True,
        )

    if args.optimize:
        commerce = next(template for template in templates if template["id"] == "commerce")
        start = time.perf_counter()
        experiment = optimize(commerce["architecture"], commerce["workload"])
        print(f"\nCommerce what-if experiment wall time: {time.perf_counter() - start:.2f}s.")
        print("| Candidate | Successes/s | Simulated p95 (ms) | Availability | Configured cost/hour | Pareto frontier |")
        print("| --- | ---: | ---: | ---: | ---: | --- |")
        for row in [experiment["baseline"], *experiment["candidates"]]:
            metrics = row["metrics"]
            print(f"| {row['label']} | {metrics['throughput_rps']:.2f} | {metrics['p95_latency_ms']:.2f} | "
                  f"{metrics['availability']:.2%} | ${metrics['hourly_cost']:.3f} | {'Yes' if row['pareto'] else 'No'} |")


if __name__ == "__main__":
    main()
