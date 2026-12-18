import { apiRequest } from './client'
import type {
  AuditEntry,
  AuditQuery,
  BoardQuery,
  BoardResponse,
  Collection,
  CurrentActor,
  Draft,
  DraftOperation,
  DraftPreviewResponse,
  ListResponse,
  LoginResponse,
  Meta,
  ModulesResponse,
  Navigation,
  RecordItem,
  RecordList,
  RecordQuery,
  RescanResponse,
  RollbackResponse,
  SchemaGenerateResponse,
  SettingsPayload,
  User,
  View,
  ViewDeleteResponse,
  ViewListResponse,
  ViewPatchPayload,
  ViewPayload,
  VersionsResponse,
} from './types'

export interface DraftPayload {
  operations?: DraftOperation[]
  raw?: string
  base_version?: number
  idempotency_key?: string
  note?: string
  auto?: boolean
}

export interface DraftPatchPayload {
  operations?: DraftOperation[]
  raw?: string
  note?: string
}

export interface RecordPayload {
  [key: string]: unknown
}

export const authApi = {
  login(email: string, password: string): Promise<LoginResponse> {
    return apiRequest<LoginResponse>('/api/auth/login', {
      method: 'POST',
      body: { email, password },
    })
  },
  me(): Promise<CurrentActor> {
    return apiRequest<CurrentActor>('/api/auth/me')
  },
}

export const metaApi = {
  get(): Promise<Meta> {
    return apiRequest<Meta>('/api/meta')
  },
}

export const navigationApi = {
  get(): Promise<Navigation> {
    return apiRequest<Navigation>('/api/navigation')
  },
}

export const collectionsApi = {
  list(): Promise<ListResponse<Collection>> {
    return apiRequest<ListResponse<Collection>>('/api/collections')
  },
  get(slug: string): Promise<Collection> {
    return apiRequest<Collection>(`/api/collections/${encodeURIComponent(slug)}`)
  },
  versions(slug: string): Promise<VersionsResponse> {
    return apiRequest<VersionsResponse>(`/api/collections/${encodeURIComponent(slug)}/versions`)
  },
  rollback(slug: string, version: number): Promise<RollbackResponse> {
    return apiRequest<RollbackResponse>(`/api/collections/${encodeURIComponent(slug)}/rollback`, {
      method: 'POST',
      body: { version },
    })
  },
}

export const recordsApi = {
  list(slug: string, query: RecordQuery = {}): Promise<RecordList> {
    return apiRequest<RecordList>(`/api/collections/${encodeURIComponent(slug)}/records`, {
      query: {
        filter: query.filter,
        q: query.q,
        sort: query.sort,
        cursor: query.cursor,
        limit: query.limit,
        offset: query.offset,
        trash: query.trash,
        include: query.include,
        expand: query.expand,
      },
    })
  },
  board(slug: string, query: BoardQuery): Promise<BoardResponse> {
    return apiRequest<BoardResponse>(`/api/collections/${encodeURIComponent(slug)}/board`, {
      query: {
        group_by: query.group_by,
        filter: query.filter,
        q: query.q,
        sort: query.sort,
        column: query.column,
        cursor: query.cursor,
        limit: query.limit,
        include: query.include,
        expand: query.expand,
      },
    })
  },
  get(slug: string, recordId: number): Promise<RecordItem> {
    return apiRequest<RecordItem>(
      `/api/collections/${encodeURIComponent(slug)}/records/${recordId}`,
    )
  },
  create(slug: string, payload: RecordPayload): Promise<RecordItem> {
    return apiRequest<RecordItem>(`/api/collections/${encodeURIComponent(slug)}/records`, {
      method: 'POST',
      body: payload,
    })
  },
  update(slug: string, recordId: number, payload: RecordPayload): Promise<RecordItem> {
    return apiRequest<RecordItem>(
      `/api/collections/${encodeURIComponent(slug)}/records/${recordId}`,
      { method: 'PATCH', body: payload },
    )
  },
  remove(slug: string, recordId: number): Promise<void> {
    return apiRequest<void>(
      `/api/collections/${encodeURIComponent(slug)}/records/${recordId}`,
      { method: 'DELETE' },
    )
  },
}

export const viewsApi = {
  list(slug: string): Promise<ViewListResponse> {
    return apiRequest<ViewListResponse>(`/api/collections/${encodeURIComponent(slug)}/views`)
  },
  get(slug: string, viewId: number): Promise<View> {
    return apiRequest<View>(
      `/api/collections/${encodeURIComponent(slug)}/views/${viewId}`,
    )
  },
  create(slug: string, payload: ViewPayload): Promise<View> {
    return apiRequest<View>(`/api/collections/${encodeURIComponent(slug)}/views`, {
      method: 'POST',
      body: payload,
    })
  },
  update(slug: string, viewId: number, payload: ViewPatchPayload): Promise<View> {
    return apiRequest<View>(
      `/api/collections/${encodeURIComponent(slug)}/views/${viewId}`,
      { method: 'PATCH', body: payload },
    )
  },
  remove(slug: string, viewId: number): Promise<ViewDeleteResponse> {
    return apiRequest<ViewDeleteResponse>(
      `/api/collections/${encodeURIComponent(slug)}/views/${viewId}`,
      { method: 'DELETE' },
    )
  },
  setDefault(slug: string, viewId: number): Promise<View> {
    return apiRequest<View>(
      `/api/collections/${encodeURIComponent(slug)}/views/${viewId}/default`,
      { method: 'PUT' },
    )
  },
}

export const draftsApi = {
  list(status?: string): Promise<ListResponse<Draft>> {
    return apiRequest<ListResponse<Draft>>('/api/drafts', { query: { status } })
  },
  get(draftId: number): Promise<Draft> {
    return apiRequest<Draft>(`/api/drafts/${draftId}`)
  },
  create(payload: DraftPayload): Promise<Draft> {
    return apiRequest<Draft>('/api/drafts', { method: 'POST', body: payload })
  },
  preview(draftId: number): Promise<DraftPreviewResponse> {
    return apiRequest<DraftPreviewResponse>(`/api/drafts/${draftId}/preview`)
  },
  patch(draftId: number, payload: DraftPatchPayload): Promise<Draft> {
    return apiRequest<Draft>(`/api/drafts/${draftId}`, { method: 'PATCH', body: payload })
  },
  apply(draftId: number, confirmDestructive: boolean): Promise<{ draft: Draft; result: unknown }> {
    return apiRequest<{ draft: Draft; result: unknown }>(`/api/drafts/${draftId}/apply`, {
      method: 'POST',
      body: { confirm_destructive: confirmDestructive },
    })
  },
  reject(draftId: number, reason?: string): Promise<Draft> {
    return apiRequest<Draft>(`/api/drafts/${draftId}/reject`, {
      method: 'POST',
      body: { reason: reason ?? null },
    })
  },
}

export const schemaApi = {
  generate(prompt: string, idempotencyKey?: string): Promise<SchemaGenerateResponse> {
    return apiRequest<SchemaGenerateResponse>('/api/schema/generate', {
      method: 'POST',
      body: { prompt, idempotency_key: idempotencyKey ?? null },
    })
  },
}

export const modulesApi = {
  list(): Promise<ModulesResponse> {
    return apiRequest<ModulesResponse>('/api/modules')
  },
  rescan(): Promise<RescanResponse> {
    return apiRequest<RescanResponse>('/api/modules/rescan', { method: 'POST' })
  },
  register(name: string): Promise<unknown> {
    return apiRequest<unknown>(`/api/modules/${encodeURIComponent(name)}/register`, {
      method: 'POST',
    })
  },
}

export interface CreateUserPayload {
  email: string
  password: string
  display_name?: string | null
  is_superadmin?: boolean
}

export const usersApi = {
  list(): Promise<ListResponse<User>> {
    return apiRequest<ListResponse<User>>('/api/users')
  },
  create(payload: CreateUserPayload): Promise<User> {
    return apiRequest<User>('/api/users', { method: 'POST', body: payload })
  },
  setPermission(userId: number, collection: string, canRead: boolean, canWrite: boolean): Promise<User> {
    return apiRequest<User>(`/api/users/${userId}/permissions`, {
      method: 'PUT',
      body: { collection, can_read: canRead, can_write: canWrite },
    })
  },
  revokePermission(userId: number, collection: string): Promise<void> {
    return apiRequest<void>(
      `/api/users/${userId}/permissions/${encodeURIComponent(collection)}`,
      { method: 'DELETE' },
    )
  },
  setLocale(userId: number, locale: string | null): Promise<User> {
    return apiRequest<User>(`/api/users/${userId}/locale`, {
      method: 'PUT',
      body: { locale },
    })
  },
}

export const auditApi = {
  list(query: AuditQuery = {}): Promise<ListResponse<AuditEntry>> {
    return apiRequest<ListResponse<AuditEntry>>('/api/audit', { query: { ...query } })
  },
}

export const settingsApi = {
  get(): Promise<SettingsPayload> {
    return apiRequest<SettingsPayload>('/api/settings')
  },
  update(autoMode: boolean): Promise<SettingsPayload> {
    return apiRequest<SettingsPayload>('/api/settings', {
      method: 'PUT',
      body: { auto_mode: autoMode },
    })
  },
}

export { ApiError, setUnauthorizedHandler, tokenStore } from './client'
export type * from './types'
