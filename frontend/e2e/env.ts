export const API_PORT = Number(process.env.CRM_E2E_API_PORT ?? 18080)
export const WEB_PORT = Number(process.env.CRM_E2E_WEB_PORT ?? 4173)
export const API_URL = `http://127.0.0.1:${API_PORT}`
export const WEB_URL = `http://127.0.0.1:${WEB_PORT}`
export const ADMIN_EMAIL = process.env.CRM_E2E_EMAIL ?? 'admin@example.com'
export const ADMIN_PASSWORD = process.env.CRM_E2E_PASSWORD ?? 'admin12345'
