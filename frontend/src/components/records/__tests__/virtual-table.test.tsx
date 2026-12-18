import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Field, RecordItem } from '@/api'
import { RecordsTable } from '@/pages/section/RecordsTable'
import type { TableField } from '@/pages/section/sectionQuery'

const titleField: Field = {
  id: 1,
  key: 'title',
  label: 'Название',
  type: 'text',
  required: true,
  config: {},
  order: 0,
  ui_schema: { widget: 'text', props: {}, list_cell: 'text', filter: 'text' },
}

const tableFields: TableField[] = [{ field: titleField, label: 'Название' }]

function makeRecords(count: number): RecordItem[] {
  return Array.from({ length: count }, (_, index) => ({
    id: index + 1,
    collection: 'deals',
    data: { title: `Запись ${index + 1}` },
    created_by: null,
    created_at: null,
    updated_at: null,
  }))
}

describe('virtualized records table', () => {
  afterEach(() => {
    cleanup()
  })

  it('renders only the window of rows for 10 000 records and keeps a sticky header', async () => {
    const records = makeRecords(10_000)
    render(
      <RecordsTable
        tableFields={tableFields}
        records={records}
        isLoading={false}
        canWrite={false}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )

    await waitFor(() => expect(screen.getByText('Запись 1')).toBeInTheDocument())
    const rowNodes = document.querySelectorAll('tbody tr[data-row-index]')
    expect(rowNodes.length).toBeGreaterThan(0)
    expect(rowNodes.length).toBeLessThan(100)
    expect(screen.queryByText('Запись 10000')).not.toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'Название' })).toBeInTheDocument()
    expect(document.querySelector('thead')?.className).toContain('sticky')
    expect(document.querySelectorAll('tr').length).toBeLessThan(120)
  })

  it('loads the next cursor page when the visible window reaches the end', async () => {
    const fetchNextPage = vi.fn()
    render(
      <RecordsTable
        tableFields={tableFields}
        records={makeRecords(8)}
        total={50}
        isLoading={false}
        canWrite={false}
        hasNextPage
        isFetchingNextPage={false}
        fetchNextPage={fetchNextPage}
        onEdit={vi.fn()}
        onDelete={vi.fn()}
      />,
    )

    await waitFor(() => expect(fetchNextPage).toHaveBeenCalled())
    expect(screen.getByRole('button', { name: 'Загрузить ещё' })).toBeInTheDocument()
    expect(screen.getByText('Показано 8 из 50')).toBeInTheDocument()
  })
})
