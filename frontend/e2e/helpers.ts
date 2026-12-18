import { request as playwrightRequest, type APIRequestContext } from '@playwright/test'

import { ADMIN_EMAIL, ADMIN_PASSWORD, API_URL } from './env'

export interface DemoRecord {
  id: number
  data: Record<string, unknown>
}

async function apiLogin(context: APIRequestContext): Promise<string> {
  const response = await context.post('/api/auth/login', {
    data: { email: ADMIN_EMAIL, password: ADMIN_PASSWORD },
  })
  if (!response.ok()) {
    throw new Error(`Login failed: ${response.status()} ${await response.text()}`)
  }
  const payload = (await response.json()) as { access_token: string }
  return payload.access_token
}

async function createCollection(context: APIRequestContext, token: string): Promise<void> {
  const operations = [
    {
      op: 'create_collection',
      slug: 'deals',
      name: 'Сделки',
      description: 'Демо-воронка для e2e',
      view: { kind: 'table' },
      fields: [
        { key: 'title', label: 'Название', type: 'text', required: true, config: {}, order: 0 },
        {
          key: 'status',
          label: 'Статус',
          type: 'status',
          required: false,
          config: {
            options: [
              { value: 'new', label: 'Новый', color: 'blue' },
              { value: 'done', label: 'Готово', color: 'green' },
            ],
          },
          order: 1,
        },
        { key: 'amount', label: 'Сумма', type: 'number', required: false, config: {}, order: 2 },
      ],
    },
    { op: 'upsert_menu_item', label: 'Сделки', collection: 'deals' },
  ]
  const draftResponse = await context.post('/api/drafts', {
    headers: { Authorization: `Bearer ${token}` },
    data: { operations },
  })
  if (!draftResponse.ok()) {
    throw new Error(`Draft failed: ${draftResponse.status()} ${await draftResponse.text()}`)
  }
  const draft = (await draftResponse.json()) as { id: number }
  const applyResponse = await context.post(`/api/drafts/${draft.id}/apply`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { confirm_destructive: false },
  })
  if (!applyResponse.ok()) {
    throw new Error(`Apply failed: ${applyResponse.status()} ${await applyResponse.text()}`)
  }
}

async function createDemoRecords(context: APIRequestContext, token: string): Promise<void> {
  const records = [
    { title: 'Демо сделка 1', status: 'new', amount: 1000 },
    { title: 'Демо сделка 2', status: 'new', amount: 2000 },
    { title: 'Демо сделка 3', status: 'done', amount: 3000 },
  ]
  for (const record of records) {
    const response = await context.post('/api/collections/deals/records', {
      headers: { Authorization: `Bearer ${token}` },
      data: record,
    })
    if (!response.ok()) {
      throw new Error(`Record failed: ${response.status()} ${await response.text()}`)
    }
  }
}

export async function ensureDemoData(): Promise<void> {
  const context = await playwrightRequest.newContext({ baseURL: API_URL })
  try {
    const token = await apiLogin(context)
    const headers = { Authorization: `Bearer ${token}` }
    const collectionsResponse = await context.get('/api/collections', { headers })
    const collections = (await collectionsResponse.json()) as {
      items: Array<{ slug: string }>
    }
    if (!collections.items.some((item) => item.slug === 'deals')) {
      await createCollection(context, token)
    }
    const recordsResponse = await context.get('/api/collections/deals/records?limit=100', {
      headers,
    })
    const records = (await recordsResponse.json()) as { total: number }
    if (records.total === 0) {
      await createDemoRecords(context, token)
    }
  } finally {
    await context.dispose()
  }
}

export async function loginViaUi(page: import('@playwright/test').Page): Promise<void> {
  await page.goto('/login')
  await page.getByLabel('Email').fill(ADMIN_EMAIL)
  await page.getByLabel('Пароль').fill(ADMIN_PASSWORD)
  await page.getByRole('button', { name: 'Войти' }).click()
  await page.waitForURL((url) => !url.pathname.startsWith('/login'))
  await page.getByRole('heading', { name: 'Рабочий стол' }).waitFor()
}
