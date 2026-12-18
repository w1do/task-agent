import type { Field, RecordItem } from '@/api'
import { CalendarView } from '@/views/CalendarView'
import { CardsView } from '@/views/CardsView'
import { KanbanView } from '@/views/KanbanView'
import type { ViewState } from '@/views/viewConfig'
import { RecordsTable } from './section/RecordsTable'
import type { TableField } from './section/sectionQuery'

export interface SectionViewBodyProps {
  slug: string
  fields: Field[]
  state: ViewState
  tableFields: TableField[]
  records: RecordItem[]
  total: number
  isLoading: boolean
  canWrite: boolean
  hasNextPage: boolean
  isFetchingNextPage: boolean
  fetchNextPage: () => void
  onModeChange: (mode: 'month' | 'week') => void
  onEdit: (record: RecordItem) => void
  onDelete: (record: RecordItem) => void
  onCreate: () => void
}

export function SectionViewBody({
  slug,
  fields,
  state,
  tableFields,
  records,
  total,
  isLoading,
  canWrite,
  hasNextPage,
  isFetchingNextPage,
  fetchNextPage,
  onModeChange,
  onEdit,
  onDelete,
  onCreate,
}: SectionViewBodyProps) {
  if (state.kind === 'table') {
    return (
      <RecordsTable
        tableFields={tableFields}
        records={records}
        total={total}
        isLoading={isLoading}
        canWrite={canWrite}
        hasNextPage={hasNextPage}
        isFetchingNextPage={isFetchingNextPage}
        fetchNextPage={fetchNextPage}
        onEdit={onEdit}
        onDelete={onDelete}
      />
    )
  }
  if (state.kind === 'kanban') {
    return (
      <KanbanView slug={slug} fields={fields} state={state} canWrite={canWrite} onEdit={onEdit} />
    )
  }
  if (state.kind === 'calendar') {
    return (
      <CalendarView
        slug={slug}
        fields={fields}
        state={state}
        canWrite={canWrite}
        onModeChange={onModeChange}
        onEdit={onEdit}
        onCreate={onCreate}
      />
    )
  }
  return (
    <CardsView
      fields={fields}
      records={records}
      cardFields={state.cardFields}
      isLoading={isLoading}
      onEdit={onEdit}
    />
  )
}
