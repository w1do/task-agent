import type { View } from '@/api'
import type { ViewEditorInitial } from './ViewEditorDialog'
import { isViewKind, type ViewState } from './viewConfig'

export function initialFromState(state: ViewState): ViewEditorInitial {
  return {
    name: '',
    kind: state.kind,
    filters: state.filters,
    sort: state.sort,
    columns: state.columns,
    groupBy: state.groupBy,
    dateField: state.dateField,
    cardFields: state.cardFields,
  }
}

export function initialFromView(view: View): ViewEditorInitial {
  const config = view.config ?? {}
  return {
    name: view.name,
    kind: isViewKind(view.kind) ? view.kind : 'table',
    filters: Array.isArray(config.filters) ? config.filters : [],
    sort: typeof config.sort === 'string' ? config.sort : Array.isArray(config.sort) ? config.sort.join(',') : '',
    columns: Array.isArray(config.columns) ? config.columns.filter((item): item is string => typeof item === 'string') : [],
    groupBy: typeof config.group_by === 'string' ? config.group_by : '',
    dateField: typeof config.date_field === 'string' ? config.date_field : '',
    cardFields: Array.isArray(config.card_fields)
      ? config.card_fields.filter((item): item is string => typeof item === 'string')
      : [],
    shared: view.shared,
    isDefault: view.is_default,
  }
}
