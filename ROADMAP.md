# ArchForge AI Roadmap

| Phase | Current implementation | Remaining scope |
| --- | --- | --- |
| 1. Architecture Studio and persistence | Landing, Overview, Settings, local project workspace, typed graph editing, seven starter templates, light and dark themes, and revision history. | Authentication, guided onboarding, and isolated multi-user workspaces. |
| 2. Traffic simulation | Seeded SimPy workloads, live progress and run controls, latency percentiles, throughput, errors, utilization, queue measurements, and completed project run history. | Shared workers and recovery for interrupted jobs. |
| 3. Chaos, optimization, and comparison | Timed outage, latency, packet-loss, and capacity-loss scenarios, Performance Analyzer with bounded sizing and cache experiments, and seeded Comparison. | Persistent experiment catalog and multi-seed analysis. |
| 4. AI architecture, defensive security, and cost | Rules-based AI Architect, graph configuration review in Security Center, and a monthly model from configured replica rates and user-supplied costs. | Provider-backed language models and retrieval, cloud price catalogs, and broader policy checks. |
| 5. Generation and collaboration | Architecture JSON and diagram exports, Documentation reports, Code Generation for four service runtimes, and Infrastructure Studio for Docker Compose and Kubernetes starters. | GitHub Integration and OAuth, broader resource and application generation, and repository workflows. |
| 6. Verification and packaging | Local Compose stack with a PostgreSQL migration and persistence smoke check, backend tests, Chromium workflow tests, CI configuration, and reproducible benchmarks. | Hosted deployment, operational monitoring, and distributed infrastructure. |

The current milestone is the local architecture and simulation workflow. The product scope and phase exit criteria are in [PROJECT_PLAN.md](PROJECT_PLAN.md).
