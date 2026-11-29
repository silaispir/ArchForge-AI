# ArchForge AI

Architecture modeling, distributed-system simulation, and capacity experiments in a local engineering workspace. Draw a topology, configure service capacity, run a seeded workload, and compare alternatives using the same input stream.

## Run locally

Use Python 3.12+ and Node.js 22.13+. Start the API from the repository root.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
.venv/Scripts/python.exe -m uvicorn archforge.app:app --app-dir backend --host 127.0.0.1 --port 8010
```

Start the frontend in a second terminal.

```powershell
cd frontend
npm ci
npm run dev
```

Open [the workspace](http://127.0.0.1:5173/studio), [the landing page](http://127.0.0.1:5173/), or [the API reference](http://127.0.0.1:8010/api/docs). If port 5173 is occupied, run `npm run dev -- --port 5186 --strictPort`. On macOS or Linux, replace `.venv/Scripts/python.exe` with `.venv/bin/python`. Local development defaults to SQLite at `.archforge/workspace.db`.

### Docker Compose

Copy `.env.example` to `.env`, set `ARCHFORGE_POSTGRES_PASSWORD`, and run `docker compose up --build`. Compose starts PostgreSQL, applies migrations, and serves the frontend and API on loopback. Set `ARCHFORGE_WEB_PORT` or `ARCHFORGE_API_PORT` for port conflicts. PostgreSQL is available inside the Compose network. This local workspace has no authentication.

## Workflows

- **Architecture Studio** supports 21 component types, typed links, a configuration inspector, layout, undo/redo, graph selection, auto-save, revision restore, and JSON, SVG, and PNG exports. Seven templates include seeded workloads.
- **Traffic Simulation** runs Poisson, burst, or custom arrivals in SimPy. The model includes bounded queues, replicas, cache hit assumptions, load balancing, timeouts, and retries. Run progress arrives over WebSocket. Completed runs linked to a project retain their inputs and results across restarts.
- **Chaos Lab** models temporary component outages, increased latency, packet loss, and reduced capacity. Its timeline and interval metrics show the degradation and observed recovery.
- **Performance Analyzer and Comparison** rerun the same workload for candidate configurations, report trade-offs, and identify Pareto-efficient alternatives. Save an alternative as its own project.
- **AI Architect, Security, Cost, and Documentation** offer a rules-based planner, static configuration checks, configurable cost estimates, and Markdown or printable HTML reports.
- **Code and Infrastructure Studio** export deterministic FastAPI, Node TypeScript, Go, and Java starters with health and topology endpoints, tests, Docker Compose, and Kubernetes manifests for generated workloads.

## Reproduce the Commerce experiment

Open the **Commerce Platform** project and select **Performance Analyzer**. Use 175 req/s, 20 simulated seconds, and seed 42. The benchmark recorded these results under the same workload.

| Configuration | Successful req/s | P95 latency | Modelled USD/h |
| --- | ---: | ---: | ---: |
| Reference topology | 115.45 | 525.71 ms | 0.85 |
| One additional PostgreSQL replica | 171.20 | 87.11 ms | 1.09 |

These are model observations. The additional PostgreSQL replica represents another capacity pool. The simulator abstracts database write placement, replication lag, and failover consistency. See [the benchmark environment and commands](docs/benchmark.md) and [the model and persistence design](ARCHITECTURE.md).

## Verify

```powershell
$env:PYTHONPATH = 'backend'
.venv/Scripts/python.exe -m pytest backend/tests
.venv/Scripts/python.exe -m scripts.benchmark --optimize
cd frontend
npm run build
npx playwright install chromium
npm run test:e2e
```

The browser tests start their own frontend and API with a fresh SQLite database. Generated Go and Java runtime checks require the corresponding toolchains in `PATH`.

Implementation scope and pending work are tracked in [ROADMAP.md](ROADMAP.md). Engineering choices are recorded in [DECISIONS.md](DECISIONS.md).
