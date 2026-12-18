import { expect, test } from '@playwright/test'

import { ensureDemoData, loginViaUi } from './helpers'

test.beforeAll(async () => {
  await ensureDemoData()
})

test('redirects guests to login and signs in and out', async ({ page }) => {
  await page.goto('/c/deals')
  await expect(page).toHaveURL(/\/login$/)

  await loginViaUi(page)
  await expect(page.getByRole('heading', { name: 'Рабочий стол' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Разделы' }).getByRole('link', { name: 'Сделки' })).toBeVisible()

  await page.getByRole('button', { name: 'Выйти' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/admin/users')
  await expect(page).toHaveURL(/\/login$/)
})
