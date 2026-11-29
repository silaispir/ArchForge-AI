# ArchForge AI Project Plan

ArchForge AI is a browser workspace for designing system architectures, running model-based scenarios, and comparing the results. The first release emphasizes a complete local workflow from editing a design through inspecting a run.

## Delivery phases

| Phase | Work | Exit criteria |
| --- | --- | --- |
| 1. Architecture Studio and persistence | Establish the local stack and project workspace with a typed node-and-edge editor. | A user can create, save, and reopen a project, and persisted records survive a service restart. |
| 2. Traffic simulation | Run a workload against the graph and report latency, throughput, utilization, and failures. | A user can define a workload, track the run, and inspect metrics calculated by the model. |
| 3. Chaos, optimization, and comparison | Apply failure scenarios and compare baseline and modified designs. | Given the same workload and seed, a user can attribute changes in results to the modified graph or scenario. |
| 4. AI architecture, defensive security, and cost | Analyze design requirements, configuration risks, and modeled operating costs. | Recommendations identify their inputs, reasoning, and assumptions so a user can review changes before applying them. |
| 5. Generation and collaboration | Generate selected code, infrastructure, and documentation deliverables, then integrate with GitHub. | The application validates generated assets where tools are available, and any GitHub write requires a configured connection and explicit user action. |
| 6. Verification and packaging | Test and benchmark the local workflow, and prepare deployment packaging. | Automated checks cover project persistence and simulations, benchmark inputs are reproducible, and deployment instructions describe the supported configuration. |

## Product areas

The intended product begins with landing, authentication, and onboarding. The Overview and Project Workspace lead to Architecture Studio and the analysis areas. Those include AI Architect, Traffic Simulation, Chaos Lab, Performance Analyzer, Security Center, Cost Optimizer, and Comparison. Code Generation, Infrastructure Studio, GitHub Integration, and Documentation support delivery. Settings holds workspace preferences and connection configuration.

## Verification

- Run the backend suite against an isolated database.
- Install frontend dependencies from the lockfile and build the production bundle.
- Exercise the workspace in a browser and verify that a saved architecture can run a simulation.
- Validate the Compose configuration and exercise PostgreSQL-backed persistence when a Docker engine is available.
- Run the [local benchmark](docs/benchmark.md) to measure graph analysis, simulated workloads, and a paired what-if experiment.

See [ROADMAP.md](ROADMAP.md) for delivery status, [ARCHITECTURE.md](ARCHITECTURE.md) for system boundaries, and [DECISIONS.md](DECISIONS.md) for design choices.
