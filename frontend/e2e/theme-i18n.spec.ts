import { expect, test } from '@playwright/test'

import { ensureDemoData, loginViaUi } from './helpers'

test.beforeAll(async () => {
  await ensureDemoData()
})

test('uses the dark theme and switches the interface language', async ({ page }) => {
  await loginViaUi(page)
  await page.goto('/c/deals')

  const background = await page.evaluate(() => getComputedStyle(document.body).backgroundColor)
  expect(background).toBe('rgb(11, 12, 10)')
  const shellBackground = await page
    .locator('.rounded-window')
    .evaluate((node) => getComputedStyle(node).backgroundColor)
  expect(shellBackground).not.toBe('rgb(255, 255, 255)')
  const rail = page.locator('aside')
  const box = await rail.boundingBox()
  expect(box?.width).toBe(56)

  const header = page.getByRole('banner')
  await header.getByRole('button', { name: 'Переключить язык на English' }).click()
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  await expect(page.getByRole('navigation', { name: 'Sections' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Create record' })).toBeVisible()
  expect(await page.evaluate(() => window.localStorage.getItem('crm.locale'))).toBe('en')

  await page.reload()
  await expect(page.getByRole('navigation', { name: 'Sections' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Create record' })).toBeVisible()
  await header.getByRole('button', { name: 'Switch language to Russian' }).click()
  await expect(page.getByRole('navigation', { name: 'Разделы' })).toBeVisible()
})
