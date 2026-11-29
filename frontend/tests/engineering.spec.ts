import { expect, test } from '@playwright/test';

test('runs a capacity sweep and compares an alternative using the same seed', async ({ page, request }, testInfo) => {
  const baseline = await (await request.get('/api/projects/commerce-demo')).json();
  const added = await request.post('/api/projects', {
    data: { ...baseline.architecture, name: 'Comparison challenger', nodes: baseline.architecture.nodes.map((node: { id: string; config: object }) =>
      node.id === 'postgres' ? { ...node, config: { ...node.config, replicas: 2, autoscale_max_replicas: 2 } } : node) },
  });
  expect(added.status()).toBe(201);

  await page.goto('/performance');
  await page.getByRole('button', { name: 'Find alternatives' }).click();
  await expect(page.getByRole('heading', { name: 'Experiment results' })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('cell', { name: '171.2', exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('capacity-sweep.png'), fullPage: true });
  await page.getByRole('link', { name: 'Architecture Comparison' }).click();
  await page.getByLabel('Challenger').selectOption((await added.json()).id);
  await page.getByRole('button', { name: 'Compare architectures' }).click();
  await expect(page.getByRole('heading', { name: 'Experiment results' })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('cell', { name: '171.2', exact: true })).toBeVisible();
});

test('generates a project from a brief and exports documentation and code', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Test your architecture before you ship.' })).toBeVisible();
  await page.getByRole('link', { name: 'Open Architecture Studio' }).click();
  await page.getByRole('link', { name: 'AI Architect' }).click();
  await page.getByLabel('Project name').fill('Message Relay');
  await page.getByLabel('Requirements').fill('Realtime chat and messaging, with independent fan-out workers.');
  await page.getByRole('button', { name: 'Propose architecture' }).click();
  await expect(page.getByText('Rules-based proposal · Realtime Messaging')).toBeVisible();
  await page.getByRole('button', { name: 'Create project', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Architecture Studio' })).toBeVisible();
  await expect(page.getByText('Revision 1 saved')).toBeVisible();

  await page.getByRole('link', { name: 'Documentation', exact: true }).click();
  const report = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Markdown', exact: true }).click();
  expect((await report).suggestedFilename()).toBe('message-relay.md');

  await page.getByRole('link', { name: 'Code Generation Studio' }).click();
  await page.getByLabel('Application runtime').selectOption('typescript');
  await expect(page.getByRole('heading', { name: 'Workload coverage' })).toBeVisible();
  const zip = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download bundle' }).click();
  expect((await zip).suggestedFilename()).toMatch(/message-relay.*\.zip$/);
  await page.getByRole('link', { name: 'Infrastructure Studio' }).click();
  await expect(page.getByRole('button', { name: 'Preview compose.json' })).toBeVisible();
});

test('injects a timed failure and displays its impact', async ({ page }) => {
  await page.goto('/chaos');
  await page.getByLabel('Target component').selectOption('postgres');
  await page.getByRole('button', { name: 'Run experiment' }).click();
  await expect(page.getByRole('button', { name: 'Results', exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('heading', { name: 'Failure window' })).toBeVisible();
  await expect(page.getByText('5–9 s injected')).toBeVisible();
  await expect(page.getByText('During failure', { exact: true })).toBeVisible();
});
