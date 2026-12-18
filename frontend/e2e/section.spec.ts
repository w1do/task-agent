import { expect, test } from '@playwright/test'

import { ensureDemoData, loginViaUi } from './helpers'

test.beforeAll(async () => {
  await ensureDemoData()
})

test('lists records and creates a record from the section page', async ({ page }) => {
  await loginViaUi(page)
  await page.goto('/c/deals')
  await expect(page.getByRole('heading', { name: 'Сделки', exact: true })).toBeVisible()
  await expect(page.getByText('Демо сделка 1')).toBeVisible()

  const title = `E2E запись ${Date.now()}`
  await page.getByRole('button', { name: 'Создать запись' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Название').fill(title)
  await dialog.getByLabel('Статус').selectOption('new')
  await dialog.getByLabel('Сумма').fill('1500')
  await dialog.getByRole('button', { name: 'Создать' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('row').filter({ hasText: title })).toBeVisible()
})

test('edits one field with a partial PATCH payload', async ({ page }) => {
  await loginViaUi(page)
  await page.goto('/c/deals')
  const original = `E2E правка ${Date.now()}`
  const updated = `${original} изменено`

  await page.getByRole('button', { name: 'Создать запись' }).click()
  const createDialog = page.getByRole('dialog')
  await createDialog.getByLabel('Название').fill(original)
  await createDialog.getByLabel('Статус').selectOption('new')
  await createDialog.getByRole('button', { name: 'Создать' }).click()
  await expect(createDialog).toBeHidden()

  const row = page.getByRole('row').filter({ hasText: original })
  await expect(row).toBeVisible()
  await row.getByRole('button', { name: 'Изменить' }).click()
  const editDialog = page.getByRole('dialog')
  const titleInput = editDialog.getByLabel('Название')
  await titleInput.fill(updated)

  const requestPromise = page.waitForRequest(
    (request) =>
      request.method() === 'PATCH' && /\/api\/collections\/deals\/records\/\d+$/.test(new URL(request.url()).pathname),
  )
  await editDialog.getByRole('button', { name: 'Сохранить' }).click()
  const request = await requestPromise
  expect(request.postDataJSON()).toEqual({ title: updated })
  await expect(editDialog).toBeHidden()
  await expect(page.getByRole('row').filter({ hasText: updated })).toBeVisible()
})
