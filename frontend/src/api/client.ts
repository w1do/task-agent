import type { ApiErrorEnvelope } from './types'

const TOKEN_STORAGE_KEY = 'crm.access_token'

export const tokenStore = {
  get(): string | null {
    try {
      return window.localStorage.getItem(TOKEN_STORAGE_KEY)
    } catch {
      return null
    }
  },
  set(token: string): void {
    try {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token)
    } catch {
      // Storage may be unavailable (private mode); the in-memory token still works.
    }
  },
  clear(): void {
    try {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY)
    } catch {
      // Ignore storage errors on logout.
    }
  },
}

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

type QueryValue = string | number | boolean | null | undefined
export type QueryParams = Record<string, QueryValue | QueryValue[]>

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(status: number, code: string, message: string, details: unknown = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }

  /** Field-level messages from `details.fields` or FastAPI `details.errors`. */
  get fieldErrors(): Record<string, string> {
    const result: Record<string, string> = {}
    const details = this.details
    if (!details || typeof details !== 'object') {
      return result
    }
    const record = details as Record<string, unknown>
    const fields = record.fields
    if (fields && typeof fields === 'object') {
      for (const [key, value] of Object.entries(fields as Record<string, unknown>)) {
        if (typeof value === 'string') {
          result[key] = value
        }
      }
    }
    const errors = record.errors
    if (Array.isArray(errors)) {
      for (const error of errors) {
        if (!error || typeof error !== 'object') continue
        const entry = error as { loc?: unknown; msg?: unknown }
        const loc = Array.isArray(entry.loc) ? entry.loc : []
        const parts = loc.filter((part) => part !== 'body')
        const key = parts.length > 0 ? String(parts[parts.length - 1]) : ''
        if (key && typeof entry.msg === 'string') {
          result[key] = entry.msg
        }
      }
    }
    return result
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: QueryParams
  signal?: AbortSignal
}

function isErrorEnvelope(value: unknown): value is ApiErrorEnvelope {
  if (!value || typeof value !== 'object' || !('error' in value)) {
    return false
  }
  const payload = (value as { error?: unknown }).error
  return Boolean(payload) && typeof payload === 'object' && 'message' in (payload as object)
}

function buildUrl(path: string, query?: QueryParams): string {
  if (!query) {
    return path
  }
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) continue
    const values = Array.isArray(value) ? value : [value]
    for (const item of values) {
      if (item === undefined || item === null) continue
      search.append(key, String(item))
    }
  }
  const queryString = search.toString()
  return queryString ? `${path}?${queryString}` : path
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = tokenStore.get()
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  let body: BodyInit | undefined
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }

  let response: Response
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? 'GET',
      headers,
      body,
      signal: options.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiError(0, 'NETWORK_ERROR', 'Не удалось связаться с сервером', {
      cause: error instanceof Error ? error.message : String(error),
    })
  }

  if (response.status === 204) {
    return undefined as T
  }

  const text = await response.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = null
    }
  }

  if (response.status === 401) {
    tokenStore.clear()
    unauthorizedHandler?.()
  }

  if (!response.ok) {
    if (isErrorEnvelope(payload)) {
      throw new ApiError(
        response.status,
        payload.error.code,
        payload.error.message,
        payload.error.details,
      )
    }
    throw new ApiError(
      response.status,
      response.status === 401 ? 'UNAUTHORIZED' : 'HTTP_ERROR',
      response.status === 403
        ? 'Недостаточно прав для выполнения операции'
        : `Ошибка запроса (${response.status})`,
      {},
    )
  }

  return payload as T
}
