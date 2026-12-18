import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useSearch } from '@tanstack/react-router'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Field, View } from '@/api'
import { renderWithRouter } from '@/test/render'
import { useSectionView } from '@/views/useSectionView'
import { ViewEditorDialog, type ViewEditorPayload } from '@/views/ViewEditorDialog'
import { ViewsPanel } from '@/views/ViewsPanel'
import type { ViewState } from '@/views/viewConfig'

const fields: Field[] = [
  {
    id: 1,
    key: 'title',
    label: 'Название',
    type: 'text',
    required: true,
    config: {},
    order: 0,
    ui_schema: { widget: 'text', props: {}, list_cell: 'text', filter: 'text' },
  },
  {
    id: 2,
    key: 'status',
    label: 'Статус',
    type: 'status',
    required: false,
    config: {
      options: [
        { value: 'new', label: 'Новый', color: 'blue' },
        { value: 'done', label: 'Готово', color: 'green' },
      ],
    },
    order: 1,
    ui_schema: {
      widget: 'select',
      props: {
        options: [
          { value: 'new', label: 'Новый', color: 'blue' },
          { value: 'done', label: 'Готово', color: 'green' },
        ],
      },
      list_cell: 'status',
      filter: 'select',
    },
  },
  {
    id: 3,
    key: 'due',
    label: 'Срок',
    type: 'date',
    required: false,
    config: {},
    order: 2,
    ui_schema: { widget: 'date', props: {}, list_cell: 'text', filter: 'date' },
  },
  {
    id: 4,
    key: 'internal',
    label: 'Служебное',
    type: 'text',
    required: false,
    config: {},
    order: 3,
    ui_schema: { widget: 'text', props: {}, list_cell: 'text', filter: '' },
  },
]

const SAVED: View = {
  id: 7,
  collection: 'deals',
  collection_id: 1,
  name: 'Мои сделки',
  kind: 'kanban',
  config: {
    filters: ['status:eq:new'],
    sort: '-title',
    columns: ['title'],
    group_by: 'status',
    date_field: 'due',
    card_fields: ['title'],
  },
  owner: 'me@example.com',
  shared: false,
  is_default: false,
  created_at: null,
  updated_at: null,
}

const SHARED: View = {
  ...SAVED,
  id: 8,
  name: 'Общие сделки',
  kind: 'table',
  config: {},
  shared: true,
  is_default: true,
}

const state: ViewState = {
  viewId: 7,
  kind: 'kanban',
  filters: ['status:eq:new'],
  sort: '-title',
  columns: ['title'],
  groupBy: 'status',
  dateField: 'due',
  cardFields: ['title'],
  q: '',
  mode: 'month',
}

const mocks = vi.hoisted(() => ({
  listViews: vi.fn(),
  createView: vi.fn(),
  updateView: vi.fn(),
  deleteView: vi.fn(),
  setDefaultView: vi.fn(),
}))

vi.mock('@/views/data', () => ({
  listViews: mocks.listViews,
  createView: mocks.createView,
  updateView: mocks.updateView,
  deleteView: mocks.deleteView,
  setDefaultView: mocks.setDefaultView,
  fetchBoard: vi.fn(),
  moveRecord: vi.fn(),
  fetchCalendarRecords: vi.fn(),
}))

function wrap(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>)
}

function SearchProbe() {
  const search = useSearch({ strict: false })
  return <pre data-testid="search">{JSON.stringify(search)}</pre>
}

function Harness() {
  const { state: current, views, applyView } = useSectionView('deals', fields, 'table')
  return (
    <>
      <SearchProbe />
      <ViewsPanel
        slug="deals"
        views={views}
        activeViewId={current.viewId}
        state={current}
        fields={fields}
        onApply={applyView}
        onSaved={applyView}
      />
    </>
  )
}

describe('view editor', () => {
  afterEach(() => cleanup())

  it('builds filters, sorting, columns and view-specific fields and submits a config', () => {
    const onSubmit = vi.fn<(payload: ViewEditorPayload) => void>()
    render(
      <ViewEditorDialog
        open
        onOpenChange={() => undefined}
        fields={fields}
        initial={{
          kind: 'table',
          filters: [],
          sort: '',
          columns: [],
          groupBy: '',
          dateField: '',
          cardFields: ['title', 'status'],
        }}
        mode="create"
        onSubmit={onSubmit}
      />,
    )

    fireEvent.change(screen.getByLabelText('Название представления'), {
      target: { value: 'Воронка' },
    })
    fireEvent.change(screen.getByLabelText('Тип представления'), {
      target: { value: 'kanban' },
    })

    fireEvent.click(screen.getByRole('button', { name: 'Добавить условие' }))
    const filterField = screen.getByLabelText('Поле фильтра') as HTMLSelectElement
    expect(Array.from(filterField.options).map((option) => option.value)).toEqual([
      'title',
      'status',
      'due',
    ])
    expect(Array.from((screen.getByLabelText('Оператор фильтра') as HTMLSelectElement).options).map(
      (option) => option.value,
    )).toEqual(['eq', 'ne', 'contains'])
    fireEvent.change(screen.getByLabelText('Значение фильтра'), {
      target: { value: 'Сделка' },
    })

    fireEvent.change(screen.getByLabelText('Поле сортировки'), {
      target: { value: 'title' },
    })
    fireEvent.change(screen.getByLabelText('Сортировка'), {
      target: { value: 'desc' },
    })

    const columnsGroup = screen.getByRole('group', { name: 'Колонки таблицы' })
    fireEvent.click(within(columnsGroup).getByRole('checkbox', { name: 'Статус' }))
    expect(within(columnsGroup).getByRole('checkbox', { name: 'Статус' })).not.toBeChecked()
    fireEvent.click(within(columnsGroup).getByRole('button', { name: 'Назад Срок' }))

    fireEvent.change(screen.getByLabelText('Группировка kanban'), {
      target: { value: 'status' },
    })
    fireEvent.change(screen.getByLabelText('Поле даты календаря'), {
      target: { value: 'due' },
    })

    const cardsGroup = screen.getByRole('group', { name: 'Поля карточки' })
    fireEvent.click(within(cardsGroup).getByRole('checkbox', { name: 'Статус' }))

    fireEvent.click(screen.getByRole('checkbox', { name: 'общий' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'по умолчанию' }))
    fireEvent.click(screen.getByRole('button', { name: 'Создать представление' }))

    expect(onSubmit).toHaveBeenCalledWith({
      name: 'Воронка',
      kind: 'kanban',
      config: {
        filters: ['title:contains:Сделка'],
        sort: '-title',
        columns: ['due', 'title', 'internal'],
        card_fields: ['title'],
        group_by: 'status',
        date_field: 'due',
      },
      shared: true,
      is_default: true,
    })
  })
})

describe('views panel', () => {
  beforeEach(() => {
    mocks.listViews.mockResolvedValue({ items: [SAVED, SHARED], total: 2, limit: 2, offset: 0 })
    mocks.createView.mockReset()
    mocks.updateView.mockReset()
    mocks.deleteView.mockReset()
    mocks.setDefaultView.mockReset()
  })

  afterEach(() => cleanup())

  it('lists own and shared views, applies, renames, toggles sharing, sets default and deletes with confirmation', async () => {
    const onApply = vi.fn()
    const onSaved = vi.fn()
    wrap(
      <ViewsPanel
        slug="deals"
        views={[SAVED, SHARED]}
        activeViewId={7}
        state={state}
        fields={fields}
        onApply={onApply}
        onSaved={onSaved}
      />,
    )

    expect(screen.getByText('Мои сделки')).toBeInTheDocument()
    expect(screen.getByText('Общие сделки')).toBeInTheDocument()
    expect(screen.getAllByText('общий').length).toBeGreaterThan(0)
    expect(screen.getByText('по умолчанию')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Применить представление: Мои сделки' }))
    expect(onApply).toHaveBeenCalledWith(SAVED)

    fireEvent.click(screen.getAllByRole('button', { name: 'Переименовать' })[0])
    const renameDialog = screen.getByRole('dialog')
    fireEvent.change(within(renameDialog).getByLabelText('Новое название'), {
      target: { value: 'Воронка продаж' },
    })
    mocks.updateView.mockResolvedValue({ ...SAVED, name: 'Воронка продаж' })
    fireEvent.click(within(renameDialog).getByRole('button', { name: 'Сохранить' }))
    await waitFor(() =>
      expect(mocks.updateView).toHaveBeenCalledWith('deals', 7, { name: 'Воронка продаж' }),
    )
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    mocks.updateView.mockClear()
    fireEvent.click(screen.getAllByRole('button', { name: 'общий' })[0])
    await waitFor(() =>
      expect(mocks.updateView).toHaveBeenCalledWith('deals', 7, { shared: true }),
    )

    fireEvent.click(screen.getAllByRole('button', { name: 'Сделать по умолчанию' })[0])
    await waitFor(() => expect(mocks.setDefaultView).toHaveBeenCalledWith('deals', 7))

    fireEvent.click(screen.getAllByRole('button', { name: 'Удалить' })[0])
    const deleteDialog = screen.getByRole('dialog')
    expect(within(deleteDialog).getByText('Удалить представление?')).toBeInTheDocument()
    mocks.deleteView.mockResolvedValue({ deleted: true, id: 7, collection: 'deals', name: 'Мои сделки' })
    fireEvent.click(within(deleteDialog).getByRole('button', { name: 'Удалить' }))
    await waitFor(() => expect(mocks.deleteView).toHaveBeenCalledWith('deals', 7))
  })

  it('saves the current filters as a new view and applies it to the URL search params', async () => {
    mocks.listViews.mockResolvedValue({ items: [SAVED], total: 1, limit: 1, offset: 0 })
    const created = { ...SAVED, id: 9, name: 'Фильтр новых' }
    mocks.createView.mockResolvedValue(created)
    await renderWithRouter(<Harness />, '/c/deals')

    const applyButton = await screen.findByRole('button', {
      name: 'Применить представление: Мои сделки',
    })
    fireEvent.click(applyButton)
    await waitFor(() => {
      const search = JSON.parse(screen.getByTestId('search').textContent ?? '{}') as Record<
        string,
        unknown
      >
      expect(search.view).toBe(7)
      expect(search.kind).toBe('kanban')
      expect(search.filter).toEqual(['status:eq:new'])
      expect(search.sort).toBe('-title')
      expect(search.columns).toEqual(['title'])
      expect(search.group_by).toBe('status')
      expect(search.date_field).toBe('due')
      expect(search.card_fields).toEqual(['title'])
    })

    fireEvent.click(screen.getByRole('button', { name: 'Сохранить текущие фильтры как вид' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Название представления'), {
      target: { value: 'Фильтр новых' },
    })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Создать представление' }))
    await waitFor(() =>
      expect(mocks.createView).toHaveBeenCalledWith(
        'deals',
        expect.objectContaining({
          name: 'Фильтр новых',
          kind: 'kanban',
          config: expect.objectContaining({
            filters: ['status:eq:new'],
            group_by: 'status',
            date_field: 'due',
          }),
        }),
      ),
    )
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
  })
})
