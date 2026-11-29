import { expect, test } from '@playwright/test';

test('edits and reloads a persisted architecture, then runs the model', async ({ page }, testInfo) => {
  await page.goto('/studio');
  await expect(page.getByRole('heading', { name: 'Architecture Studio' })).toBeVisible();
  await expect(page.getByText('Revision 1 saved')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('studio-dark.png') });

  await page.getByRole('link', { name: 'Projects' }).click();
  const commerce = page.getByRole('button', { name: /^Commerce Platform Route storefront/ });
  await commerce.click();
  await expect(page.getByRole('heading', { name: 'Architecture Studio' })).toBeVisible();
  await expect(page.getByText('Revision 1 saved')).toBeVisible();

  const newLabel = 'Order Database';
  await page.getByLabel('Topology editor').getByText('PostgreSQL', { exact: true }).click();
  const name = page.getByRole('textbox', { name: 'Component name' });
  await name.fill(newLabel);
  await name.press('Tab');
  await expect(page.getByText('Revision 2 saved')).toBeVisible();
  await page.reload();
  await expect(page.getByText(newLabel, { exact: true })).toBeVisible();

  await page.getByRole('button', { name: 'Light theme' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.screenshot({ path: testInfo.outputPath('studio-light.png') });

  await page.getByRole('link', { name: 'Traffic Simulation' }).click();
  await page.getByRole('button', { name: 'Run simulation' }).click();
  await expect(page.getByRole('button', { name: 'Results', exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole('heading', { name: 'Run timeline' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Component performance' })).toBeVisible();
  await expect(page.getByRole('progressbar', { name: 'Simulated time completed' })).toHaveAttribute('value', '1');

  const savedRuns = page.getByRole('combobox', { name: 'Saved runs' });
  await expect(savedRuns).toBeVisible();
  const runId = await savedRuns.inputValue();
  expect(runId).toHaveLength(32);
  await page.reload();
  await savedRuns.selectOption(runId);
  await expect(page.getByRole('heading', { name: 'Component performance' })).toBeVisible();
});

test('fits a mobile viewport and opens workspace navigation', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/studio');
  await expect(page.getByRole('heading', { name: 'Architecture Studio' })).toBeVisible();
  await expect(page.getByText('Revision 1 saved')).toBeVisible();
  const viewportWidths = await page.evaluate(() => ({
    viewport: window.innerWidth,
    content: document.documentElement.scrollWidth,
  }));
  expect(viewportWidths.content).toBeLessThanOrEqual(viewportWidths.viewport);
  await page.screenshot({ path: testInfo.outputPath('studio-mobile.png') });

  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('link', { name: 'Projects' }).click();
  await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible();
});
