# ArchForge AI

[Türkçe README](../README.md)

ArchForge AI is a workspace for architecture modeling, seeded distributed-system simulation, and capacity experiments. It includes a bilingual editor, team workspaces, a local and provider-assisted architecture planner, GitHub App integration, and a versioned AWS, Azure, and Google Cloud cost catalog.

## Quick start

Use Python 3.12+ and Node.js 22.13+. From the repository root on Windows:

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r backend/requirements-dev.txt
.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
.venv/Scripts/python.exe -m uvicorn archforge.app:app --app-dir backend --host 127.0.0.1 --port 8010 --no-access-log
```

In a separate terminal, run `cd frontend`, `npm ci`, then `npm run dev`. Open [Architecture Studio](http://127.0.0.1:5173/studio) or the [OpenAPI reference](http://127.0.0.1:5173/api/docs). On macOS or Linux, use `.venv/bin/python`. The default local workspace uses SQLite.

For Compose, copy `.env.example` to `.env`, set `ARCHFORGE_POSTGRES_PASSWORD`, and run `docker compose up --build`. Compose migrates PostgreSQL and publishes the application to loopback. The example file documents the port overrides.

## Accounts and optional integrations

- Set `ARCHFORGE_AUTH_MODE=accounts` to enable signup, login, and workspaces. Use `ARCHFORGE_COOKIE_SECURE=0` for loopback HTTP only. Keep secure cookies enabled for HTTPS and set `ARCHFORGE_PUBLIC_ORIGIN` to the browser-visible origin. Existing local projects can be moved using JSON export and import.
- Configure `ARCHFORGE_LLM_BASE_URL`, `ARCHFORGE_LLM_MODEL`, and an optional `ARCHFORGE_LLM_API_KEY` for an OpenAI-compatible model. Provider calls require form consent. The server validates each proposal and falls back to the rules-based planner when needed.
- Set `ARCHFORGE_GITHUB_CLIENT_ID`, `ARCHFORGE_GITHUB_CLIENT_SECRET`, and `ARCHFORGE_GITHUB_CALLBACK_URL` for a GitHub App installed on selected repositories. Register the exact browser-visible `/api/github/callback` URL. Grant Metadata read, Contents read/write, and Pull requests read/write for PR export. An export preview requires explicit confirmation. [GitHub App authorization](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)
- Compare catalog-backed Virginia-region VM, object storage, and outbound transfer rates. The snapshot includes retrieval dates, listing units, and official sources. [Cloud catalog](../backend/archforge/data/cloud-us-2026-11-30.json)

Pass `--env-file .env` to Uvicorn when using a local environment file. Compose reads `.env` automatically. Use a single API worker for live jobs and GitHub sessions.

[Architecture](../ARCHITECTURE.md) · [Benchmark and test method](benchmark.md) · [Roadmap](../ROADMAP.md)
