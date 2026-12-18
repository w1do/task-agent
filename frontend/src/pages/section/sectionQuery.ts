import type { Field, RecordQuery, ViewDefinition } from '@/api'

export interface FilterRow {
  key: string
  op: string
  value: string
}

export interface QueryState {
  q: string
  filters: FilterRow[]
  sortKey: string
  sortDir: 'asc' | 'desc'
  limit: number
  offset: number
}

export const INITIAL_QUERY: QueryState = {
  q: '',
  filters: [],
  sortKey: '',
  sortDir: 'asc',
  limit: 25,
  offset: 0,
}

export const FILTER_OPERATORS = ['eq', 'ne', 'contains', 'gt', 'gte', 'lt', 'lte'] as const

export interface TableField {
  field: Field
  label: string
}

export function resolveTableFields(fields: Field[], view?: ViewDefinition): TableField[] {
  const fallback = fields.map((field) => ({ field, label: field.label }))
  const columns = view?.columns
  if (!Array.isArray(columns) || columns.length === 0) {
    return fallback
  }
  const byKey = new Map(fields.map((field) => [field.key, field]))
  const resolved = columns.flatMap((column) => {
    if (typeof column === 'string') {
      const field = byKey.get(column)
      return field ? [{ field, label: field.label }] : []
    }
    if (column && typeof column === 'object' && typeof column.key === 'string') {
      const field = byKey.get(column.key)
      return field ? [{ field, label: column.label ?? field.label }] : []
    }
    return []
  })
  return resolved.length > 0 ? resolved : fallback
}

export function buildRecordQuery(state: QueryState): RecordQuery {
  return {
    q: state.q || undefined,
    filter: state.filters.length
      ? state.filters.map((filter) => `${filter.key}:${filter.op}:${filter.value}`)
      : undefined,
    sort: state.sortKey
      ? `${state.sortDir === 'desc' ? '-' : ''}${state.sortKey}`
      : undefined,
    limit: state.limit,
    offset: state.offset,
  }
}
