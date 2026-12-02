import { useEffect, useMemo, useState } from 'react'
import { Link } from '@tanstack/react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef } from '@tanstack/react-table'

import { recordsApi } from '@/api'
import type { Field, RecordItem, RecordQuery, ViewDefinition } from '@/api'
import { useCollection, useNavigation, useRecords } from '@/api/hooks'
import { useAuth } from '@/auth/AuthProvider'
import { Breadcrumbs } from '@/components/Breadcrumbs'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { FieldValue } from '@/components/records/FieldValue'
import { RecordForm } from '@/components/records/RecordForm'
import { Badge } from '@/components/ui/badge'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDateTime } from '@/lib/format'

const FILTER_OPERATORS = [
  { value: 'eq', label: 'равно' },
  { value: 'ne', label: 'не равно' },
  { value: 'contains', label: 'содержит' },
  { value: 'gt', label: 'больше' },
  { value: 'gte', label: 'больше или равно' },
  { value: 'lt', label: 'меньше' },
  { value: 'lte', label: 'меньше или равно' },
] as const

const OPERATOR_LABELS: Record<string, string> = Object.fromEntries(
  FILTER_OPERATORS.map((operator) => [operator.value, operator.label]),
)

interface FilterRow {
  key: string
  op: string
  value: string
}

interface QueryState {
  q: string
  filters: FilterRow[]
  sortKey: string
  sortDir: 'asc' | 'desc'
  limit: number
  offset: number
}

const INITIAL_QUERY: QueryState = {
  q: '',
  filters: [],
  sortKey: '',
  sortDir: 'asc',
  limit: 25,
  offset: 0,
}

type Editor =
  | { mode: 'create' }
  | { mode: 'edit'; record: RecordItem }
  | null

interface TableField {
  field: Field
  label: string
}

/** Column set comes from `view.columns` when the collection defines it, otherwise all fields. */
function resolveTableFields(fields: Field[], view?: ViewDefinition): TableField[] {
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

export function SectionPage({ slug }: { slug: string }) {
  const queryClient = useQueryClient()
  const { isSuperadmin } = useAuth()
  const collectionQuery = useCollection(slug)
  const navigationQuery = useNavigation()
  const section = navigationQuery.data?.sections.find((item) => item.slug === slug)
  const canWrite = section?.can_write === true
  const collection = collectionQuery.data
  const fields = useMemo<Field[]>(() => {
    const source = collection?.fields ?? section?.fields ?? []
    return [...source].sort((a, b) => a.order - b.order)
  }, [collection, section])
  const tableFields = useMemo(
    () => resolveTableFields(fields, collection?.view ?? section?.view),
    [fields, collection?.view, section?.view],
  )

  const [state, setState] = useState<QueryState>(INITIAL_QUERY)
  const [searchInput, setSearchInput] = useState('')
  const [filterDraft, setFilterDraft] = useState<FilterRow>({
    key: fields[0]?.key ?? '',
    op: 'eq',
    value: '',
  })
  const [editor, setEditor] = useState<Editor>(null)
  const [deleting, setDeleting] = useState<RecordItem | null>(null)

  useEffect(() => {
    if (!filterDraft.key && fields.length > 0) {
      setFilterDraft((current) => ({ ...current, key: fields[0].key }))
    }
  }, [fields, filterDraft.key])

  const query = useMemo<RecordQuery>(
    () => ({
      q: state.q || undefined,
      filter: state.filters.length
        ? state.filters.map((filter) => `${filter.key}:${filter.op}:${filter.value}`)
        : undefined,
      sort: state.sortKey
        ? `${state.sortDir === 'desc' ? '-' : ''}${state.sortKey}`
        : undefined,
      limit: state.limit,
      offset: state.offset,
    }),
    [state],
  )

  const recordsQuery = useRecords(slug, query)
  const records = recordsQuery.data?.items ?? []
  const total = recordsQuery.data?.total ?? 0

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ['records', slug] })
  }

  const createMutation = useMutation({
    mutationFn: (values: Record<string, unknown>) => recordsApi.create(slug, values),
    onSuccess: async () => {
      await invalidate()
      setEditor(null)
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ recordId, values }: { recordId: number; values: Record<string, unknown> }) =>
      recordsApi.update(slug, recordId, values),
    onSuccess: async () => {
      await invalidate()
      setEditor(null)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (recordId: number) => recordsApi.remove(slug, recordId),
    onSuccess: async () => {
      await invalidate()
      setDeleting(null)
    },
  })

  const columns = useMemo<ColumnDef<RecordItem>[]>(() => {
    const result: ColumnDef<RecordItem>[] = [
      {
        id: 'id',
        header: 'ID',
        accessorFn: (row) => row.id,
        cell: (info) => <span className="font-mono text-xs">{String(info.getValue())}</span>,
      },
    ]
    for (const { field, label } of tableFields) {
      result.push(
        {
          id: `field:${field.key}`,
          header: label,
          accessorFn: (row) => row.data[field.key],
          cell: (info) => <FieldValue field={field} value={info.getValue()} />,
        },
      )
    }
    result.push(
      {
        id: 'updated_at',
        header: 'Обновлено',
        accessorFn: (row) => row.updated_at,
        cell: (info) => (
          <span className="whitespace-nowrap text-xs text-muted-foreground">
            {formatDateTime(info.getValue<string | null>())}
          </span>
        ),
      },
    )
    if (canWrite) {
      result.push({
        id: 'actions',
        header: '',
        cell: ({ row }) => (
          <div className="flex justify-end gap-1">
            <Button variant="ghost" size="sm" onClick={() => setEditor({ mode: 'edit', record: row.original })}>
              Изменить
            </Button>
            <Button
              variant="ghost"
              size="sm"
              className="text-destructive"
              onClick={() => setDeleting(row.original)}
            >
              Удалить
            </Button>
          </div>
        ),
      })
    }
    return result
  }, [tableFields, canWrite])

  const table = useReactTable({
    data: records,
    columns,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
  })

  const resetFilters = () => {
    setState((current) => ({ ...current, q: '', filters: [], offset: 0 }))
    setSearchInput('')
  }

  const sortableKeys = ['id', 'created_at', 'updated_at', ...fields.map((field) => field.key)]
  const breadcrumbs = section?.breadcrumbs ?? [
    { label: 'Главная', href: '/', collection_slug: null },
    { label: section?.name ?? collection?.name ?? slug, href: `/c/${slug}`, collection_slug: slug },
  ]

  return (
    <div className="space-y-4">
      <Breadcrumbs items={breadcrumbs} />
      <PageHeader
        title={collection?.name ?? section?.name ?? slug}
        description={collection?.description ?? section?.description ?? undefined}
        actions={
          <>
            <Badge variant="outline">схема v{collection?.schema_version ?? section?.schema_version ?? '—'}</Badge>
            {section && !canWrite ? <Badge variant="outline">только чтение</Badge> : null}
            {isSuperadmin ? (
              <Link
                to="/admin/collections/$slug"
                params={{ slug }}
                className="text-sm text-primary underline-offset-4 hover:underline"
              >
                Конструктор полей
              </Link>
            ) : null}
            {canWrite ? (
              <Button onClick={() => setEditor({ mode: 'create' })} disabled={fields.length === 0}>
                Создать запись
              </Button>
            ) : null}
          </>
        }
      />

      {collectionQuery.error ? <ErrorAlert error={collectionQuery.error} title="Раздел недоступен" /> : null}
      {navigationQuery.data?.warnings.length ? (
        <Alert variant="warning">
          <AlertTitle>Предупреждения навигации</AlertTitle>
          <AlertDescription>
            {navigationQuery.data.warnings.map((warning) => warning.message).join('; ')}
          </AlertDescription>
        </Alert>
      ) : null}

      <Card>
        <CardContent className="space-y-4 p-4">
          <div className="flex flex-wrap items-end gap-2">
            <div className="grid gap-1">
              <Label htmlFor="search">Поиск</Label>
              <Input
                id="search"
                value={searchInput}
                placeholder="Поиск по записям"
                onChange={(event) => setSearchInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') {
                    setState((current) => ({ ...current, q: searchInput.trim(), offset: 0 }))
                  }
                }}
                className="w-64"
              />
            </div>
            <Button
              variant="secondary"
              onClick={() => setState((current) => ({ ...current, q: searchInput.trim(), offset: 0 }))}
            >
              Найти
            </Button>
            <Button variant="ghost" onClick={resetFilters}>
              Сбросить
            </Button>
            <div className="ml-auto flex items-end gap-2">
              <div className="grid gap-1">
                <Label htmlFor="sort-key">Сортировка</Label>
                <Select
                  id="sort-key"
                  value={state.sortKey}
                  onChange={(event) =>
                    setState((current) => ({ ...current, sortKey: event.target.value, offset: 0 }))
                  }
                  className="w-44"
                >
                  <option value="">По умолчанию</option>
                  {sortableKeys.map((key) => (
                    <option key={key} value={key}>
                      {fields.find((field) => field.key === key)?.label ?? key}
                    </option>
                  ))}
                </Select>
              </div>
              <Button
                variant="outline"
                onClick={() =>
                  setState((current) => ({
                    ...current,
                    sortDir: current.sortDir === 'asc' ? 'desc' : 'asc',
                    offset: 0,
                  }))
                }
                disabled={!state.sortKey}
              >
                {state.sortDir === 'asc' ? '↑ по возрастанию' : '↓ по убыванию'}
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap items-end gap-2">
            <div className="grid gap-1">
              <Label htmlFor="filter-field">Поле</Label>
              <Select
                id="filter-field"
                value={filterDraft.key}
                onChange={(event) => setFilterDraft((current) => ({ ...current, key: event.target.value }))}
                className="w-44"
              >
                {fields.map((field) => (
                  <option key={field.key} value={field.key}>
                    {field.label}
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid gap-1">
              <Label htmlFor="filter-op">Оператор</Label>
              <Select
                id="filter-op"
                value={filterDraft.op}
                onChange={(event) => setFilterDraft((current) => ({ ...current, op: event.target.value }))}
                className="w-40"
              >
                {FILTER_OPERATORS.map((operator) => (
                  <option key={operator.value} value={operator.value}>
                    {operator.label}
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid gap-1">
              <Label htmlFor="filter-value">Значение</Label>
              <Input
                id="filter-value"
                value={filterDraft.value}
                onChange={(event) =>
                  setFilterDraft((current) => ({ ...current, value: event.target.value }))
                }
                className="w-48"
              />
            </div>
            <Button
              variant="outline"
              disabled={!filterDraft.key || filterDraft.value === ''}
              onClick={() => {
                setState((current) => ({
                  ...current,
                  filters: [...current.filters, filterDraft],
                  offset: 0,
                }))
                setFilterDraft((current) => ({ ...current, value: '' }))
              }}
            >
              Добавить фильтр
            </Button>
          </div>

          {state.filters.length > 0 ? (
            <ul className="flex flex-wrap gap-2" aria-label="Активные фильтры">
              {state.filters.map((filter, index) => (
                <li
                  key={`${filter.key}-${filter.op}-${filter.value}-${index}`}
                  className="flex items-center gap-1 rounded-full border bg-slate-50 px-3 py-1 text-xs"
                >
                  <span>
                    {fields.find((field) => field.key === filter.key)?.label ?? filter.key}{' '}
                    {OPERATOR_LABELS[filter.op] ?? filter.op} «{filter.value}»
                  </span>
                  <button
                    type="button"
                    aria-label="Удалить фильтр"
                    className="text-muted-foreground hover:text-foreground"
                    onClick={() =>
                      setState((current) => ({
                        ...current,
                        filters: current.filters.filter((_, itemIndex) => itemIndex !== index),
                        offset: 0,
                      }))
                    }
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </CardContent>
      </Card>

      {recordsQuery.error ? <ErrorAlert error={recordsQuery.error} title="Не удалось загрузить записи" /> : null}
      {deleteMutation.error ? <ErrorAlert error={deleteMutation.error} title="Не удалось удалить запись" /> : null}

      {recordsQuery.isLoading ? (
        <LoadingBlock label="Загрузка записей…" />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                {table.getHeaderGroups().map((headerGroup) => (
                  <TableRow key={headerGroup.id}>
                    {headerGroup.headers.map((header) => (
                      <TableHead key={header.id}>
                        {header.isPlaceholder
                          ? null
                          : flexRender(header.column.columnDef.header, header.getContext())}
                      </TableHead>
                    ))}
                  </TableRow>
                ))}
              </TableHeader>
              <TableBody>
                {table.getRowModel().rows.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={columns.length} className="py-10 text-center text-muted-foreground">
                      Записей нет
                    </TableCell>
                  </TableRow>
                ) : (
                  table.getRowModel().rows.map((row) => (
                    <TableRow key={row.id}>
                      {row.getVisibleCells().map((cell) => (
                        <TableCell key={cell.id}>
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <div className="text-muted-foreground">
          {total === 0
            ? 'Нет записей'
            : `Записи ${state.offset + 1}–${Math.min(state.offset + state.limit, total)} из ${total}`}
        </div>
        <div className="flex items-center gap-2">
          <Label htmlFor="page-size">На странице</Label>
          <Select
            id="page-size"
            value={String(state.limit)}
            onChange={(event) =>
              setState((current) => ({ ...current, limit: Number(event.target.value), offset: 0 }))
            }
            className="w-20"
          >
            {[10, 25, 50, 100].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </Select>
          <Button
            variant="outline"
            size="sm"
            disabled={state.offset === 0}
            onClick={() =>
              setState((current) => ({
                ...current,
                offset: Math.max(current.offset - current.limit, 0),
              }))
            }
          >
            Назад
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={state.offset + state.limit >= total}
            onClick={() =>
              setState((current) => ({ ...current, offset: current.offset + current.limit }))
            }
          >
            Вперёд
          </Button>
        </div>
      </div>

      <Dialog
        open={editor !== null}
        onOpenChange={(open) => {
          if (!open) setEditor(null)
        }}
        title={editor?.mode === 'edit' ? `Запись #${editor.record.id}` : 'Новая запись'}
      >
        {editor ? (
          <RecordForm
            key={editor.mode === 'edit' ? `record-${editor.record.id}` : 'new'}
            fields={fields}
            initial={editor.mode === 'edit' ? editor.record.data : undefined}
            submitLabel={editor.mode === 'edit' ? 'Сохранить' : 'Создать'}
            pending={createMutation.isPending || updateMutation.isPending}
            onCancel={() => setEditor(null)}
            onSubmit={async (values) => {
              if (editor.mode === 'edit') {
                await updateMutation.mutateAsync({ recordId: editor.record.id, values })
              } else {
                await createMutation.mutateAsync(values)
              }
            }}
          />
        ) : null}
      </Dialog>

      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) setDeleting(null)
        }}
        title={`Удалить запись #${deleting?.id ?? ''}?`}
        description="Действие необратимо."
        confirmLabel="Удалить"
        destructive
        pending={deleteMutation.isPending}
        onConfirm={() => {
          if (deleting) {
            void deleteMutation.mutateAsync(deleting.id).catch(() => undefined)
          }
        }}
      />
    </div>
  )
}
