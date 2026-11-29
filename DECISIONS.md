# ArchForge AI Design Decisions

## Browser application with a separate API

The Vite client owns editing and results presentation. FastAPI owns validation, persistence, and simulation execution. Development and Compose both expose the API through the frontend origin, so the client can use relative API URLs.

## SQLite for direct startup and PostgreSQL for Compose

SQLite keeps direct development independent of a database service. The Compose stack starts PostgreSQL, waits for readiness, and runs Alembic before starting FastAPI. A named volume preserves local PostgreSQL records when the containers are recreated.

## Server-side simulation

SimPy advances a discrete-event model on the backend. The inputs are a validated architecture snapshot and a workload with a seed. Repeat runs with the same inputs support controlled comparisons. The results describe the supplied model and its assumptions, and can be used to prioritize measurements on an implementation.

## Single-process run control

An in-memory registry lets a single API process publish and control local simulation jobs through HTTP and WebSockets. The process owns the active run lifecycle. Completed project runs persist their original graph and results for later inspection. A shared worker queue and recovery for interrupted runs are candidates for a multi-user deployment.

## Versioned graph saves

A save advances the project revision and stores the submitted graph in one transaction. The client supplies its expected revision so concurrent edits cannot silently replace a newer graph. The history stores full snapshots to keep version reads and exports straightforward.

## Graph-based defensive review and cost estimation

Defensive findings come from modeled properties such as public data stores, authentication boundaries, TLS, and rate limits. Estimated hourly cost is the sum of configured non-client replica costs. Both calculations can run locally without credentials for an external service.

## Shared scenario inputs for what-if experiments

The optimizer and comparison flow replay the workload on each graph with the same seed and failure schedule. Cost, p95 latency, availability, and successful throughput form a Pareto comparison. Assumptions and observed component pressure accompany the report so the user can inspect the tradeoffs and decide which changes to apply.

## Local requirements planner

Term matching across the starter patterns gives the architect a reproducible starting point. The proposal exposes matched terms, a suggested alternative, and assumptions for sizing and cost. Creating a project from a proposal uses the same validation and persistence path as other projects.

## Downloadable starter bundles

Generation uses the validated graph and a selected runtime. The bundle maps workloads to source and deployment definitions and retains the full graph as a reference for downstream implementation. Users preview and download artifacts locally before connecting them to a deployment workflow.

## Local Compose scope

The Compose stack contains the static web server, API, and database. Published ports bind to localhost, and the database communicates with the API over the Compose network. Compose requires a user-supplied PostgreSQL password and passes it to the database and API through their environment.
