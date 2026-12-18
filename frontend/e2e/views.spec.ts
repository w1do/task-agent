import { expect, test } from '@playwright/test'

import { ensureDemoData, loginViaUi } from './helpers'

test.beforeAll(async () => {
  await ensureDemoData()
})

test('switches views, moves a kanban card and saves a view in the URL', async ({ page }) => {
  await loginViaUi(page)
  await page.goto('/c/deals')

  await page.getByRole('button', { name: 'Канбан' }).click()
  await expect(page.getByRole('heading', { name: 'Новый' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Готово' })).toBeVisible()

  const card = page.locator('article').filter({ hasText: 'Демо сделка 1' })
  await expect(card).toBeVisible()
  const moveRequest = page.waitForRequest(
    (request) => request.method() === 'PATCH' && request.url().includes('/api/collections/deals/records/'),
  )
  await card.focus()
  await page.keyboard.press('ArrowRight')
  await moveRequest
  await expect(
    page.getByRole('region', { name: 'Готово' }).getByText('Демо сделка 1', { exact: true }),
  ).toBeVisible()

  await page.getByRole('button', { name: 'Карточки' }).click()
  await expect(page.getByRole('button', { name: /Открыть запись/ }).first()).toBeVisible()
  await page.getByRole('button', { name: 'Таблица' }).click()
  await expect(page.getByRole('columnheader', { name: 'Обновлено' })).toBeVisible()

  await page.getByRole('button', { name: 'Канбан' }).click()
  await page.getByRole('button', { name: 'Создать представление' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Название представления').fill('E2E вид')
  await dialog.getByRole('button', { name: 'Создать представление' }).click()
  await expect(dialog).toBeHidden()
  await expect(
    page.getByRole('button', { name: 'Применить представление: E2E вид' }),
  ).toBeVisible()
  await expect.poll(() => new URL(page.url()).searchParams.get('kind')).toBe('kanban')
  await expect.poll(() => new URL(page.url()).searchParams.get('group_by')).toBe('status')
  expect(new URL(page.url()).searchParams.get('view')).toBeTruthy()

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Новый' })).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Применить представление: E2E вид' }),
  ).toBeVisible()
})
