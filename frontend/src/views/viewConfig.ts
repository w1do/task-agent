import type { Field, View, ViewConfig } from '@/api'

export const VIEW_KINDS = ['table', 'kanban', 'calendar', 'cards'] as const
export type ViewKind = (typeof VIEW_KINDS)[number]

export interface ViewState {
  viewId: number | null
  kind: ViewKind
  filters: string[]
  sort: string
  columns: string[]
  groupBy: string
  dateField: string
  cardFields: string[]
  q: string
  mode: 'month' | 'week'
}

export interface FilterCondition {
  key: string
  op: string
  value: string
}

export const FILTER_OPERATORS = [
  'eq',
  'ne',
  'contains',
  'gt',
  'gte',
  'lt',
  'lte',
] as const

export function isViewKind(value: unknown): value is ViewKind {
  return typeof value === 'string' && (VIEW_KINDS as readonly string[]).includes(value)
}

function readText(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function readTextList(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.filter((item): item is string => typeof item === 'string')
  }
  if (typeof value === 'string' && value.length > 0) {
    return value.split(',').filter((item) => item.length > 0)
  }
  return []
}

function hasKey(search: Record<string, unknown>, key: string): boolean {
  return Object.prototype.hasOwnProperty.call(search, key)
}

export function sortToText(sort: unknown): string {
  if (typeof sort === 'string') {
    return sort.trim()
  }
  if (Array.isArray(sort)) {
    return sort
      .filter((item): item is string => typeof item === 'string')
      .join(',')
      .trim()
  }
  return ''
}

function sortFromConfig(sort: unknown): string {
  const text = sortToText(sort)
  return text.split(',')[0]?.trim() ?? ''
}

export function parseSort(sort: string): { key: string; dir: 'asc' | 'desc' } {
  const first = sort.split(',')[0]?.trim() ?? ''
  if (first.startsWith('-')) {
    return { key: first.slice(1), dir: 'desc' }
  }
  return { key: first.replace(/^\+/, ''), dir: 'asc' }
}

export function formatSort(key: string, dir: 'asc' | 'desc'): string {
  if (!key) {
    return ''
  }
  return dir === 'desc' ? `-${key}` : key
}

export function parseFilter(text: string): FilterCondition | null {
  const parts = text.split(':')
  if (parts.length < 3) {
    return null
  }
  const key = parts[0]
  const op = parts[1]
  const value = parts.slice(2).join(':')
  if (!key || !op) {
    return null
  }
  return { key, op, value }
}

export function formatFilter(condition: FilterCondition): string {
  return `${condition.key}:${condition.op}:${condition.value}`
}

export function filterKind(field: Field): string {
  const declared = field.ui_schema?.filter
  if (typeof declared === 'string' && declared.length > 0) {
    return declared
  }
  const widget = field.ui_schema?.widget
  if (widget === 'number' || widget === 'money' || field.type === 'number' || field.type === 'money') {
    return 'number'
  }
  if (widget === 'select' || widget === 'status' || field.type === 'status' || field.type === 'select') {
    return 'select'
  }
  if (widget === 'ref' || widget === 'ref_many' || field.type === 'ref' || field.type === 'ref_many') {
    return 'ref'
  }
  if (widget === 'date' || widget === 'datetime' || field.type === 'date' || field.type === 'datetime') {
    return 'date'
  }
  return 'text'
}

export function operatorsForFilter(kind: string): readonly string[] {
  if (kind === 'number' || kind === 'date') {
    return ['eq', 'ne', 'gt', 'gte', 'lt', 'lte']
  }
  if (kind === 'select') {
    return ['eq', 'ne']
  }
  if (kind === 'ref' || kind === 'ref_many') {
    return ['eq', 'ne', 'contains']
  }
  return ['contains', 'eq', 'ne']
}

export function filterableFields(fields: Field[]): Field[] {
  const declared = fields.filter(
    (field) => typeof field.ui_schema?.filter === 'string' && field.ui_schema.filter.length > 0,
  )
  return declared.length > 0 ? declared : fields
}

export function groupableFields(fields: Field[]): Field[] {
  return fields.filter((field) => {
    const widget = field.ui_schema?.widget
    const kind = field.ui_schema?.filter
    return (
      field.type === 'status' ||
      field.type === 'select' ||
      field.type === 'ref' ||
      widget === 'select' ||
      widget === 'status' ||
      widget === 'ref' ||
      kind === 'select' ||
      kind === 'ref'
    )
  })
}

export function dateableFields(fields: Field[]): Field[] {
  return fields.filter((field) => {
    const widget = field.ui_schema?.widget
    return (
      field.type === 'date' ||
      field.type === 'datetime' ||
      widget === 'date' ||
      widget === 'datetime'
    )
  })
}

export function sortableFields(fields: Field[]): Field[] {
  return fields
}

export function defaultGroupField(fields: Field[]): string {
  return groupableFields(fields)[0]?.key ?? ''
}

export function defaultDateField(fields: Field[]): string {
  return dateableFields(fields)[0]?.key ?? ''
}

export function defaultCardFields(fields: Field[]): string[] {
  return fields.slice(0, 4).map((field) => field.key)
}

export function configToState(view: View | null): Partial<ViewState> {
  if (!view) {
    return {}
  }
  const config: ViewConfig = view.config ?? {}
  return {
    kind: isViewKind(view.kind) ? view.kind : undefined,
    filters: Array.isArray(config.filters) ? config.filters : undefined,
    sort: config.sort !== undefined ? sortFromConfig(config.sort) : undefined,
    columns: Array.isArray(config.columns) ? readTextList(config.columns) : undefined,
    groupBy: typeof config.group_by === 'string' ? config.group_by : undefined,
    dateField: typeof config.date_field === 'string' ? config.date_field : undefined,
    cardFields: Array.isArray(config.card_fields) ? readTextList(config.card_fields) : undefined,
  }
}

export function viewConfigFromState(state: ViewState): ViewConfig {
  const config: ViewConfig = {
    filters: state.filters,
    sort: state.sort || undefined,
    columns: state.columns,
    card_fields: state.cardFields,
  }
  if (state.groupBy) {
    config.group_by = state.groupBy
  }
  if (state.dateField) {
    config.date_field = state.dateField
  }
  return config
}

export function searchFromState(state: ViewState): Record<string, unknown> {
  const search: Record<string, unknown> = {
    kind: state.kind,
    filter: state.filters,
    sort: state.sort,
    columns: state.columns,
    group_by: state.groupBy,
    date_field: state.dateField,
    card_fields: state.cardFields,
    mode: state.mode,
  }
  if (state.viewId !== null) {
    search.view = state.viewId
  }
  if (state.q) {
    search.q = state.q
  }
  return search
}

export function searchFromView(view: View): Record<string, unknown> {
  const config = view.config ?? {}
  return {
    view: view.id,
    kind: isViewKind(view.kind) ? view.kind : 'table',
    filter: Array.isArray(config.filters) ? config.filters : [],
    sort: sortFromConfig(config.sort),
    columns: Array.isArray(config.columns) ? readTextList(config.columns) : [],
    group_by: typeof config.group_by === 'string' ? config.group_by : '',
    date_field: typeof config.date_field === 'string' ? config.date_field : '',
    card_fields: Array.isArray(config.card_fields) ? readTextList(config.card_fields) : [],
  }
}

export function activeView(
  views: View[] | undefined,
  viewId: number | null,
): View | null {
  if (!views || views.length === 0) {
    return null
  }
  if (viewId !== null) {
    const selected = views.find((view) => view.id === viewId)
    if (selected) {
      return selected
    }
  }
  return views.find((view) => view.is_default) ?? null
}

export function resolveViewState(
  search: Record<string, unknown>,
  views: View[] | undefined,
  fields: Field[],
  fallbackKind: string | undefined,
): ViewState {
  const selectedView = activeView(views, typeof search.view === 'number' ? search.view : null)
  const fromView = configToState(selectedView)
  const kind = isViewKind(search.kind)
    ? search.kind
    : fromView.kind ?? (isViewKind(fallbackKind) ? fallbackKind : 'table')
  const filters = hasKey(search, 'filter') ? readTextList(search.filter) : (fromView.filters ?? [])
  const sort = hasKey(search, 'sort') ? readText(search.sort) : (fromView.sort ?? '')
  const columns = hasKey(search, 'columns') ? readTextList(search.columns) : (fromView.columns ?? [])
  const groupBy = hasKey(search, 'group_by')
    ? readText(search.group_by)
    : fromView.groupBy || defaultGroupField(fields)
  const dateField = hasKey(search, 'date_field')
    ? readText(search.date_field)
    : fromView.dateField || defaultDateField(fields)
  const cardFields = hasKey(search, 'card_fields')
    ? readTextList(search.card_fields)
    : (fromView.cardFields ?? defaultCardFields(fields))
  return {
    viewId: selectedView?.id ?? null,
    kind,
    filters,
    sort,
    columns,
    groupBy,
    dateField,
    cardFields,
    q: readText(search.q),
    mode: search.mode === 'week' ? 'week' : 'month',
  }
}

export function escapeColumnValue(value: unknown): string {
  if (value === null || value === undefined) {
    return ''
  }
  return String(value)
}

export function matchColumnValue(columnValue: unknown, candidate: unknown): boolean {
  return escapeColumnValue(columnValue) === escapeColumnValue(candidate)
}

export function recordTitle(record: { id: number; data: Record<string, unknown> }, fields: Field[]): string {
  for (const field of fields) {
    const value = record.data[field.key]
    if (typeof value === 'string' && value.trim().length > 0) {
      return value
    }
    if (typeof value === 'number') {
      return String(value)
    }
  }
  return `#${record.id}`
}
