/** Types mirroring the FastAPI response schemas of `backend/crm_core/api`. */

export interface ApiErrorEnvelope {
  error: {
    code: string
    message: string
    details: unknown
  }
}

export type FieldModuleStatus = 'active' | 'rejected' | 'missing' | (string & {})

export interface FieldModuleInfo {
  name: string
  status: FieldModuleStatus
  title?: string | null
  version?: string | null
  input_component?: string | null
  error?: string | null
}

export type FieldWidget =
  | 'text'
  | 'textarea'
  | 'number'
  | 'money'
  | 'date'
  | 'datetime'
  | 'select'
  | 'multiselect'
  | 'checkbox'
  | 'phone'
  | 'email'
  | 'url'
  | 'status'
  | 'ref'
  | 'ref_many'
  | 'readonly'
  | 'color'
  | 'json'
  | (string & {})

export interface UiSchema {
  widget: FieldWidget
  props?: Record<string, unknown>
  list_cell?: string | Record<string, unknown> | null
  filter?: string | null
}

export interface Field {
  id: number
  key: string
  label: string
  type: string
  required: boolean
  config: Record<string, unknown>
  ui_schema?: UiSchema | null
  order: number
  module?: FieldModuleInfo | null
}

export interface ViewDefinition {
  kind?: string
  columns?: Array<string | { key: string; label?: string; width?: number }>
  [key: string]: unknown
}

export type ViewKind = 'table' | 'kanban' | 'calendar' | 'cards'

export interface ViewConfig {
  filters?: string[]
  sort?: string | string[]
  columns?: string[]
  group_by?: string | null
  date_field?: string | null
  card_fields?: string[]
  [key: string]: unknown
}

export interface View {
  id: number
  collection: string
  collection_id: number
  name: string
  kind: ViewKind | (string & {})
  config: ViewConfig
  owner: string
  shared: boolean
  is_default: boolean
  created_at: string | null
  updated_at: string | null
}

export interface ViewListResponse {
  items: View[]
  total: number
  limit: number
  offset: number
}

export interface ViewPayload {
  name: string
  kind?: ViewKind
  config?: ViewConfig
  shared?: boolean
  is_default?: boolean
}

export interface ViewPatchPayload {
  name?: string
  kind?: ViewKind
  config?: ViewConfig
  shared?: boolean
  is_default?: boolean
}

export interface ViewDeleteResponse {
  deleted: boolean
  id: number
  collection: string
  name: string
}

export interface Breadcrumb {
  label: string
  href: string
  collection_slug: string | null
}

export interface MenuNode {
  id: number
  label: string
  icon: string | null
  order: number
  collection_slug: string | null
  can_read: boolean
  can_write: boolean
  children: MenuNode[]
}

export interface NavigationWarning {
  code: string
  message: string
  [key: string]: unknown
}

export interface Section {
  id: number
  slug: string
  name: string
  description: string | null
  icon: string | null
  view: ViewDefinition
  schema_version: number
  can_read: boolean
  can_write: boolean
  fields: Field[]
  breadcrumbs: Breadcrumb[]
}

export interface Navigation {
  menu: MenuNode[]
  sections: Section[]
  warnings: NavigationWarning[]
}

export interface Collection {
  id: number
  slug: string
  name: string
  description: string | null
  icon: string | null
  view: ViewDefinition
  schema_version: number
  created_at: string | null
  updated_at: string | null
  fields: Field[]
}

export interface RecordItem {
  id: number
  collection: string
  data: Record<string, unknown>
  expanded?: Record<string, unknown>
  schema_version?: number
  created_by: string | null
  created_at: string | null
  updated_at: string | null
}

export interface RecordList {
  items: RecordItem[]
  total: number
  limit: number
  offset: number
  next_cursor?: string | null
}

export interface BoardColumn {
  value: unknown
  label: string | null
  color: string | null
  count: number
  items: RecordItem[]
  next_cursor: string | null
}

export interface BoardField {
  key: string
  label: string
  type: string
  config: Record<string, unknown>
  ui_schema?: UiSchema | null
}

export interface BoardResponse {
  collection: string
  group_by: string
  field: BoardField
  columns: BoardColumn[]
  total: number
  limit: number
}

export interface ListResponse<T> {
  items: T[]
  total: number
}

export interface Permission {
  slug: string | null
  collection_id: number
  can_read: boolean
  can_write: boolean
}

export interface User {
  id: number
  email: string
  display_name: string | null
  locale?: string | null
  is_superadmin: boolean
  is_active: boolean
  created_at: string | null
  permissions: Permission[]
}

export interface CurrentActor {
  actor_type: string
  actor_id: string
  is_superadmin: boolean
  user_id: number | null
  email: string | null
  display_name: string | null
  locale?: string | null
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: User
}

export type DraftStatus = 'pending' | 'invalid' | 'applied' | 'rejected' | (string & {})

export type DraftOperation = Record<string, unknown> & { op: string; slug?: string }

export interface DraftErrorEntry {
  code: string
  message: string
  details?: unknown
}

export interface Draft {
  id: number
  status: DraftStatus
  operations: DraftOperation[]
  raw_text: string | null
  base_version: number | null
  base_versions?: Record<string, number> | null
  collection_id: number | null
  idempotency_key: string | null
  errors: DraftErrorEntry[]
  result: DraftResult | null
  note: string | null
  actor_type: string | null
  actor_id: string | null
  created_at: string | null
  updated_at: string | null
  applied_at: string | null
  applied_version: number | null
  rejected_at: string | null
}

export interface DraftResult {
  collections?: Array<{ slug: string; schema_version?: number; action: string }>
  changes?: number
  schema_version?: number | null
}

export interface DiffChange {
  kind: string
  collection?: string
  field?: string
  menu?: string
  permission?: {
    user_email?: string
    collection?: string
    can_read?: boolean
    can_write?: boolean
  }
  before?: unknown
  after?: unknown
  destructive: boolean
}

export interface PreviewWarning {
  code: string
  message: string
  collection?: string
  field?: string
  records_with_values?: number
  [key: string]: unknown
}

export type PreviewClassification = 'additive' | 'destructive' | 'invalid' | (string & {})

export interface CollectionFieldPayload {
  key: string
  label: string
  type: string
  required?: boolean
  config?: Record<string, unknown>
  order?: number
}

export interface CollectionPayload {
  slug: string
  name: string
  description?: string | null
  icon?: string | null
  view?: ViewDefinition
  schema_version?: number
  fields?: CollectionFieldPayload[]
}

export interface Preview {
  classification: PreviewClassification
  changes: number
  diff: DiffChange[]
  warnings: PreviewWarning[]
  errors: DraftErrorEntry[]
  proposed: Record<string, CollectionPayload | null>
}

export interface DraftPreviewResponse {
  draft: Draft
  preview: Preview
}

export interface SchemaGenerateResponse {
  draft: Draft
  preview: Preview
}

export interface ModuleInfo {
  name: string
  status: FieldModuleStatus
  error: string | null
  path?: string
  version?: string
  core_compat?: string
  title?: string
  description?: string
  input_component?: string
  config_schema?: Record<string, unknown>
  value_schema?: Record<string, unknown>
  migrations?: unknown[]
}

export interface ModulesResponse {
  core_version: string
  modules: ModuleInfo[]
  active: string[]
  rejected: Array<{ name: string; error: string | null }>
}

export interface RescanResponse {
  rescanned: number
  modules: ModuleInfo[]
}

export interface AuditEntry {
  id: number
  ts: string | null
  actor_type: string
  actor_id: string | null
  operation: string
  target: string | null
  result: string
  reason: string | null
  details: unknown
}

export interface SettingsPayload {
  auto_mode: boolean
  core_version: string
  api_version: string
}

export interface Meta {
  core_version: string
  api_version: string
  status: string
}

export interface CollectionVersion {
  id: number
  version: number
  operation: string | null
  actor_type: string | null
  actor_id: string | null
  created_at: string | null
  snapshot: CollectionPayload
}

export interface VersionsResponse {
  items: CollectionVersion[]
  total: number
  current_version: number
}

export interface RollbackResponse {
  draft: Draft
  preview: Preview
}

export interface RecordQuery {
  filter?: string[]
  q?: string
  sort?: string
  cursor?: string
  limit?: number
  offset?: number
  trash?: boolean
  include?: string[]
  expand?: string[]
}

export interface BoardQuery extends RecordQuery {
  group_by: string
  column?: string
}

export interface AuditQuery {
  actor_type?: string
  actor_id?: string
  operation?: string
  result?: string
  target?: string
  since?: string
  until?: string
  limit?: number
  offset?: number
}
