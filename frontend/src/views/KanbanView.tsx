import { useState } from 'react'

import type { BoardColumn, BoardQuery, Field, RecordItem } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { useT } from '@/i18n'
import { fetchBoard } from './data'
import { useBoardQuery, useMoveRecord } from './hooks'
import { KanbanColumn } from './KanbanColumn'
import { escapeColumnValue, matchColumnValue, type ViewState } from './viewConfig'

export interface KanbanViewProps {
  slug: string
  fields: Field[]
  state: ViewState
  canWrite: boolean
  onEdit: (record: RecordItem) => void
}

interface ExtraColumn {
  items: RecordItem[]
  cursor: string | null
}

export function KanbanView({ slug, fields, state, canWrite, onEdit }: KanbanViewProps) {
  const t = useT()
  const groupBy = state.groupBy
  const query: BoardQuery = {
    group_by: groupBy,
    filter: state.filters.length > 0 ? state.filters : undefined,
    q: state.q || undefined,
    sort: state.sort || undefined,
    limit: 25,
  }
  const board = useBoardQuery(slug, query)
  const moveMutation = useMoveRecord(slug)
  const signature = `${board.dataUpdatedAt}|${groupBy}|${state.filters.join('|')}|${state.q}|${state.sort}`
  const [extraState, setExtraState] = useState<{
    signature: string
    more: Record<string, ExtraColumn>
  }>({ signature, more: {} })
  const more = extraState.signature === signature ? extraState.more : {}
  const [loadingKey, setLoadingKey] = useState<string | null>(null)
  const [errorState, setErrorState] = useState<{ signature: string; error: unknown } | null>(
    null,
  )
  const loadError = errorState?.signature === signature ? errorState.error : null

  if (!groupBy) {
    return <p className="text-sm text-muted-foreground">{t.views.noGroupField}</p>
  }
  if (board.isLoading) {
    return <LoadingBlock label={t.common.loading} />
  }
  if (board.error) {
    return <ErrorAlert error={board.error} title={t.views.boardError} />
  }
  const columns = board.data?.columns ?? []
  const itemsFor = (column: BoardColumn): RecordItem[] => {
    const key = escapeColumnValue(column.value)
    return [...column.items, ...(more[key]?.items ?? [])]
  }
  const cursorFor = (column: BoardColumn): string | null => {
    const key = escapeColumnValue(column.value)
    return key in more ? more[key].cursor : column.next_cursor
  }
  const loadMore = async (column: BoardColumn) => {
    const cursor = cursorFor(column)
    if (!cursor) {
      return
    }
    const key = escapeColumnValue(column.value)
    setLoadingKey(key)
    setErrorState(null)
    try {
      const response = await fetchBoard(slug, { ...query, column: key, cursor })
      const next = response.columns[0]
      setExtraState((current) => {
        const base = current.signature === signature ? current.more : {}
        return {
          signature,
          more: {
            ...base,
            [key]: {
              items: [...(base[key]?.items ?? []), ...(next?.items ?? [])],
              cursor: next?.next_cursor ?? null,
            },
          },
        }
      })
    } catch (error) {
      setErrorState({ signature, error })
    } finally {
      setLoadingKey(null)
    }
  }
  const move = (record: RecordItem, target: unknown) => {
    if (!canWrite || matchColumnValue(record.data[groupBy], target)) {
      return
    }
    moveMutation.mutate({ recordId: record.id, values: { [groupBy]: target } })
  }
  const moveCard = (columnIndex: number, record: RecordItem, direction: -1 | 1) => {
    const target = columns[columnIndex + direction]
    if (target) {
      move(record, target.value)
    }
  }

  return (
    <div className="space-y-2">
      {loadError ? <ErrorAlert error={loadError} title={t.views.loadColumnError} /> : null}
      {moveMutation.error ? (
        <ErrorAlert error={moveMutation.error} title={t.views.moveError} />
      ) : null}
      <div className="flex gap-2 overflow-x-auto pb-2" aria-label={t.views.kinds.kanban}>
        {columns.map((column, index) => {
          const key = escapeColumnValue(column.value)
          return (
            <KanbanColumn
              key={key || '__none__'}
              column={column}
              items={itemsFor(column)}
              fields={fields}
              canWrite={canWrite}
              nextCursor={cursorFor(column)}
              loadingMore={loadingKey === key}
              onLoadMore={() => {
                void loadMore(column)
              }}
              onDragOver={(event) => {
                if (canWrite) {
                  event.preventDefault()
                }
              }}
              onDrop={(event) => {
                event.preventDefault()
                const raw = event.dataTransfer.getData('text/plain')
                const recordId = Number(raw)
                const record = columns
                  .flatMap((item) => itemsFor(item))
                  .find((item) => item.id === recordId)
                if (record) {
                  move(record, column.value)
                }
              }}
              onEdit={onEdit}
              onMove={(record, direction) => moveCard(index, record, direction)}
            />
          )
        })}
      </div>
    </div>
  )
}
