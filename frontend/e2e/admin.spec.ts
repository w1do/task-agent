import { expect, test } from '@playwright/test'

import { ensureDemoData, loginViaUi } from './helpers'

test.beforeAll(async () => {
  await ensureDemoData()
})

test('opens collections, drafts and creates a user in the admin area', async ({ page }) => {
  await loginViaUi(page)

  await page.goto('/admin/collections')
  await expect(page.getByRole('heading', { name: 'Коллекции' })).toBeVisible()
  const collectionRow = page.getByRole('row').filter({ hasText: 'deals' })
  await expect(collectionRow).toBeVisible()
  await collectionRow.getByRole('link', { name: 'Конструктор и версии' }).click()
  await expect(page.getByRole('heading', { name: 'Конструктор: Сделки' })).toBeVisible()
  await expect(page.getByText('Название', { exact: true }).first()).toBeVisible()

  await page.goto('/admin/drafts')
  await expect(page.getByRole('heading', { name: 'Черновики' })).toBeVisible()
  const draftLink = page.getByRole('link', { name: /^#\d+$/ }).first()
  await expect(draftLink).toBeVisible()
  await draftLink.click()
  await expect(page.getByRole('heading', { name: /Черновик #\d+/ })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Операции черновика' })).toBeVisible()

  await page.goto('/admin/users')
  await expect(page.getByRole('heading', { name: 'Пользователи' })).toBeVisible()
  const email = `e2e-user-${Date.now()}@example.com`
  await page.getByLabel('Email').last().fill(email)
  await page.getByLabel('Пароль').last().fill('password123')
  await page.getByLabel('Имя').fill('E2E пользователь')
  await page.getByRole('button', { name: 'Создать' }).click()
  await expect(page.getByText(email)).toBeVisible()
})
