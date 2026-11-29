# ArchForge AI Architecture

```mermaid
flowchart LR
    Browser[Architecture workspace] --> Proxy[Vite dev proxy or Nginx]
    Proxy -->|HTTP and WebSocket| API[FastAPI]
    API --> Jobs[In-process job registry]
    Jobs --> Simulation[SimPy discrete-event model]
    API --> Analysis[NetworkX graph analysis]
    API --> Experiments[Bounded what-if experiments]
    Experiments --> Simulation
    API --> Planner[Local requirements planner]
    API --> Generator[Starter bundle generator]
    API --> Database[(SQLite or PostgreSQL)]
```

## Application boundaries

| Area | Responsibility |
| --- | --- |
| Frontend | Architecture editing, scenario setup, run tracking, and result presentation. |
| API | Pydantic validation, project and revision operations, simulation controls, and WebSocket status delivery. |
| Simulation | Execute seeded arrivals and service events, model contention and failures, and calculate aggregate and per-component metrics. |
| Analysis | Inspect graph topology, dependency impact, security configuration, and configured cost using the architecture alone. |
| Optimization | Use observed resource pressure to propose configuration changes and replay candidate designs under the same workload and seed. |
| Planning | Match a project brief to starter patterns and return an editable graph with decisions, assumptions, and risks. |
| Generation | Convert supported application nodes to starter service configuration, source, and local or Kubernetes packaging. |
| Database | Preserve project metadata, immutable graph revisions, and completed project simulation runs across service restarts. |

## Project revisions

Each project points to its latest architecture revision. Saves include the revision that the editor read. The API updates the project pointer and writes the new snapshot in one transaction. Stale edits receive a conflict response, and identical graphs reuse the current revision. Templates provide typed, editable graphs and starting workloads.

## Run lifecycle

1. The browser sends the selected architecture and scenario configuration to the API.
2. The API validates the request and starts an in-process job. The client can use the returned job ID to poll, pause, resume, or cancel.
3. The SimPy engine advances events under the supplied workload and seed. It models arrivals, dependencies, resource contention, and failure windows.
4. The API publishes snapshots over the job WebSocket. The result includes observed latency percentiles, throughput, error rate, and per-component metrics.

The job registry permits four active jobs and retains up to 32 job entries. Job state is scoped to one API process and its lifetime. Modeled elapsed time comes from the event clock. The wall-clock runtime depends on event volume and available compute.

Completed project runs store the graph snapshot, workload, summary, component metrics, and samples in the database. The history list loads summary fields. Opening a saved run retrieves the full result and its original input graph, preserving the context if the architecture changed after the run.

## Comparison and optimization

Paired experiments evaluate a baseline and alternative graphs with identical workload settings and observation windows. The optimizer proposes bounded changes to replicas, CPU, connection pools, or cache hit rate when the baseline measurements meet candidate criteria. The report includes evidence, metric deltas, and Pareto membership for configured cost, latency, availability, and throughput. Candidate graphs are returned for review and can be saved as project revisions through the normal project API.

## Requirements and delivery

The rules-based planner ranks the seven starter patterns against terms in a project brief. It adjusts sizing, ingress settings, and supported read-routing or caching assumptions using the form inputs. It returns the graph for review before the user creates a project.

The generator renders runnable service starter bundles for FastAPI, TypeScript, Go, and Java. It maps application workloads to per-service configuration, a shared image, Compose services, and Kubernetes Deployments and Services. External graph components appear as references for implementation. The workspace can also export architecture JSON, diagrams, Markdown reports, and printable HTML reports.

## Local runtime

During direct development, Vite serves the workspace and proxies API traffic to FastAPI on port `8010`. With Compose, Nginx serves the compiled frontend and forwards `/api/` traffic and WebSocket upgrades to FastAPI. PostgreSQL runs on the internal Compose network.
