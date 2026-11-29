import { expect, test } from '@playwright/test';

test('keeps the Turkish interface across navigation and prices the reference graph', async ({ page }) => {
  await page.goto('/studio');
  await page.getByLabel('Interface language').selectOption('tr');
  await expect(page.getByRole('heading', { name: 'Mimari Stüdyo', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Bileşen kitaplığı', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Bulut Maliyet Analizi' }).click();
  await page.getByLabel('Depolama (GiB)').fill('80');
  await page.getByLabel('İnternete veri çıkışı (GiB)').fill('200');
  await page.getByRole('button', { name: 'Bulut maliyetlerini karşılaştır' }).click();
  await expect(page.getByRole('columnheader', { name: 'Aylık toplam' })).toBeVisible();
  await expect(page.getByRole('rowheader', { name: 'AWS us-east-1' })).toBeVisible();
  await expect(page.getByRole('rowheader', { name: 'Microsoft Azure eastus' })).toBeVisible();
  await expect(page.getByRole('rowheader', { name: 'Google Cloud us-east4' })).toBeVisible();
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', 'tr');
  await page.getByRole('link', { name: 'Trafik Simülasyonu' }).click();
  await page.getByRole('button', { name: 'Simülasyonu çalıştır' }).click();
  await expect(page.getByRole('button', { name: 'Sonuçlar', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Bileşen performansı' })).toBeVisible();
  await page.getByRole('link', { name: 'Dokümantasyon', exact: true }).click();
  await expect(page.locator('.report-preview')).toContainText('## Simüle edilen performans');
});

test('sends model consent only when selected and displays a provider fallback in Turkish', async ({ page }) => {
  await page.route('**/api/architect/provider', route => route.fulfill({ json: {
    configured: true, model: 'test-model', host: 'fixture.local',
  } }));
  await page.goto('/architect');
  await page.getByLabel('Interface language').selectOption('tr');
  await page.getByLabel('Proje adı').fill('Sohbet Servisi');
  await page.getByLabel('Gereksinimler').fill('Gerçek zamanlı sohbet ve mesajlaşma için arka plan işleyicileri.');
  const consent = page.getByLabel('Yapılandırılmış LLM sağlayıcısını kullan');
  await expect(consent).toBeEnabled();
  await consent.check();
  const submission = page.waitForRequest(request => request.url().endsWith('/api/architect/propose'));
  await page.getByRole('button', { name: 'Mimari öner' }).click();
  expect((await submission).postDataJSON()).toMatchObject({ use_provider: true, language: 'tr' });
  await expect(page.getByText('Yerel planlayıcıya geçildi', { exact: false })).toBeVisible();
  await expect(consent).not.toBeChecked();
});
