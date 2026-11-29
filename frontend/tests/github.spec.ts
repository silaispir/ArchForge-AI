import { expect, test } from '@playwright/test';

test('GitHub import and export stay in review until confirmed', async ({ page }) => {
  let published = 0;
  const path = '/api/github/installations/1/repositories/2';
  const remote = { schema_version: 1, name: 'Remote order processor', nodes: [], edges: [] };
  await page.route('**/api/github/**', async route => {
    const url = new URL(route.request().url());
    let data: object;
    switch (url.pathname) {
      case '/api/github/status':
        data = { configured: true, authenticated: true, connected: true, can_export: true, login: 'engineer', install_url: null };
        break;
      case '/api/github/installations':
        data = { items: [{ id: 1, name: 'example' }], has_more: false };
        break;
      case '/api/github/installations/1/repositories':
        data = { items: [{ id: 2, name: 'example/services', branch: 'main', private: true }], has_more: false };
        break;
      case path + '/commits':
        data = [{ sha: 'a'.repeat(40), subject: 'Model order processing', author: 'Ada', date: '2026-01-05T12:00:00Z' }];
        break;
      case path + '/architecture':
        data = remote;
        break;
      case path + '/preview': {
        const graph = route.request().postDataJSON();
        data = { id: 'token', repository: 'example/services', branch: 'archforge/architecture-sample', base: 'main', base_sha: 'a'.repeat(40),
          path: 'archforge/architecture.json', before: null, after: { name: graph.name, nodes: graph.nodes.length, edges: graph.edges.length }, architecture: graph };
        break;
      }
      case '/api/github/publish':
        expect(route.request().postDataJSON()).toEqual({ preview_id: 'token', confirm: true });
        published++;
        data = { number: 4, url: 'https://github.com/example/services/pull/4' };
        break;
      default:
        throw new Error('Unexpected integration request ' + url.pathname);
    }
    await route.fulfill({ json: data });
  });
  await page.goto('/github');
  await expect(page.getByRole('link', { name: 'Model order processing' })).toBeVisible();
  await page.getByRole('button', { name: 'Preview import' }).click();
  await expect(page.getByRole('heading', { name: remote.name })).toBeVisible();
  await page.getByRole('button', { name: 'Review export' }).click();
  await expect(page.getByRole('heading', { name: 'Review pull request' })).toBeVisible();
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  expect(published).toBe(0);
  await page.getByRole('button', { name: 'Review export' }).click();
  await page.getByRole('button', { name: 'Confirm and open pull request' }).click();
  await expect(page.getByRole('link', { name: 'View pull request #4' })).toHaveAttribute('href', 'https://github.com/example/services/pull/4');
  expect(published).toBe(1);

  await page.getByRole('button', { name: 'Preview import' }).click();
  const creation = page.waitForResponse(response => response.url().endsWith('/api/projects') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Import as new project' }).click();
  const project = await (await creation).json();
  expect(project.name).toBe(remote.name);
  await expect(page).toHaveURL(/\/studio$/);
  remote.name = 'Updated remote processor';
  await page.goto('/github');
  await page.getByRole('button', { name: 'Preview import' }).click();
  await page.getByRole('button', { name: 'Sync current project' }).click();
  const save = page.waitForResponse(response => response.url().endsWith('/api/projects/' + project.id) && response.request().method() === 'PUT');
  await page.getByRole('button', { name: 'Confirm sync' }).click();
  expect(await (await save).json()).toMatchObject({ id: project.id, name: remote.name, revision: 2 });
  await expect(page).toHaveURL(/\/studio$/);
});
