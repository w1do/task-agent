import { defineConfig, devices } from '@playwright/test'

import { API_PORT, API_URL, WEB_PORT, WEB_URL } from './e2e/env'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: WEB_URL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command: 'bash e2e/start-backend.sh',
      url: `${API_URL}/health`,
      env: {
        ...process.env,
        CRM_E2E_API_PORT: String(API_PORT),
        CRM_E2E_EMAIL: 'admin@example.com',
        CRM_E2E_PASSWORD: 'admin12345',
      },
      timeout: 180_000,
      reuseExistingServer: false,
    },
    {
      command: `pnpm dev --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      url: WEB_URL,
      env: {
        ...process.env,
        CRM_API_TARGET: API_URL,
      },
      timeout: 120_000,
      reuseExistingServer: false,
    },
  ],
})
