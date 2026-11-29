# ArchForge AI Roadmap

| Phase | Current implementation | Remaining scope |
| --- | --- | --- |
| 1. Architecture Studio and persistence | Landing, Overview, Settings, bilingual editor and reports, local demo, account authentication, isolated workspaces with membership roles, templates, themes, and revision history. | Guided onboarding, password recovery, and shared identity management. |
| 2. Traffic simulation | Seeded SimPy workloads, live progress and run controls, latency percentiles, throughput, errors, utilization, queue measurements, and completed project run history. | Shared workers and recovery for interrupted jobs. |
| 3. Chaos, optimization, and comparison | Timed outage, latency, packet-loss, and capacity-loss scenarios, Performance Analyzer with bounded sizing and cache experiments, and seeded Comparison. | Persistent experiment catalog and multi-seed analysis. |
| 4. AI architecture, defensive security, and cost | Optional OpenAI-compatible endpoint with retrieved patterns, validated output and deterministic fallback. Static graph checks and a versioned AWS, Azure, and Google Cloud cost catalog. | More regions and service types, automatic catalog refresh, and broader policy checks. |
| 5. Generation and collaboration | Architecture exports, reports, four starter runtimes, Compose and Kubernetes outputs, and GitHub App authorization with import, sync, and explicitly confirmed PR export. | Durable provider connections, broader application generation, and additional repository workflows. |
| 6. Verification and packaging | Local Compose stack with a PostgreSQL migration and persistence smoke check, backend tests, Chromium workflow tests, CI configuration, and reproducible benchmarks. | Hosted deployment, operational monitoring, and distributed infrastructure. |

The current milestone is the local architecture and simulation workflow. The product scope and phase exit criteria are in [PROJECT_PLAN.md](PROJECT_PLAN.md).
