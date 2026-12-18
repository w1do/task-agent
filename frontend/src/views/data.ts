import { recordsApi, viewsApi } from '@/api'
import type {
  BoardQuery,
  BoardResponse,
  RecordItem,
  RecordList,
  View,
  ViewDeleteResponse,
  ViewListResponse,
  ViewPatchPayload,
  ViewPayload,
} from '@/api'

export function listViews(slug: string): Promise<ViewListResponse> {
  return viewsApi.list(slug)
}

export function createView(slug: string, payload: ViewPayload): Promise<View> {
  return viewsApi.create(slug, payload)
}

export function updateView(slug: string, viewId: number, payload: ViewPatchPayload): Promise<View> {
  return viewsApi.update(slug, viewId, payload)
}

export function deleteView(slug: string, viewId: number): Promise<ViewDeleteResponse> {
  return viewsApi.remove(slug, viewId)
}

export function setDefaultView(slug: string, viewId: number): Promise<View> {
  return viewsApi.setDefault(slug, viewId)
}

export function fetchBoard(slug: string, query: BoardQuery): Promise<BoardResponse> {
  return recordsApi.board(slug, query)
}

export function moveRecord(
  slug: string,
  recordId: number,
  values: Record<string, unknown>,
): Promise<RecordItem> {
  return recordsApi.update(slug, recordId, values)
}

export function fetchCalendarRecords(
  slug: string,
  dateField: string,
  from: string,
  to: string,
): Promise<RecordList> {
  return recordsApi.list(slug, {
    filter: [`${dateField}:gte:${from}`, `${dateField}:lte:${to}T23:59:59.999`],
    sort: dateField,
    limit: 200,
  })
}
