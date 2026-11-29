import { defineConfig, devices } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const frontend = fileURLToPath(new URL('.', import.meta.url));
const repository = resolve(frontend, '..');
const apiPort = Number(process.env.ARCHFORGE_TEST_API_PORT ?? 18012);
const webPort = Number(process.env.ARCHFORGE_TEST_WEB_PORT ?? 15174);
const api = `http://127.0.0.1:${apiPort}`;
const web = `http://127.0.0.1:${webPort}`;
const venvPython = process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';
const python = process.env.ARCHFORGE_TEST_PYTHON ??
  (existsSync(join(repository, venvPython)) ? venvPython : 'python');
const db = join(tmpdir(), `archforge-e2e-${randomUUID()}.sqlite`).replaceAll('\\', '/');

export default defineConfig({
  testDir: './tests',
  outputDir: process.env.ARCHFORGE_AUTH_MODE === 'accounts' ? './test-results/accounts' : './test-results/local',
  workers: 1,
  use: { baseURL: web, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `"${python}" -m uvicorn archforge.app:app --app-dir backend --host 127.0.0.1 --port ${apiPort}`,
      cwd: repository,
      url: `${api}/api/health`,
      env: {
        ARCHFORGE_DATABASE_URL: `sqlite:///${db}`,
        ARCHFORGE_LLM_BASE_URL: '', ARCHFORGE_LLM_MODEL: '', ARCHFORGE_LLM_API_KEY: '',
        ARCHFORGE_GITHUB_CLIENT_ID: '', ARCHFORGE_GITHUB_CLIENT_SECRET: '', ARCHFORGE_GITHUB_CALLBACK_URL: '',
      },
    },
    {
      command: `npm run dev -- --port ${webPort} --strictPort`,
      cwd: frontend,
      url: web,
      env: { ARCHFORGE_API_TARGET: api },
    },
  ],
});
