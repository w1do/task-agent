import { useEffect, useRef } from 'react'
import { useVirtualizer } from '@tanstack/react-virtual'
import { useTable } from '@tanstack/react-table'

import type { RecordItem } from '@/api'
import { LoadingBlock } from '@/components/LoadingBlock'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useI18n } from '@/i18n'
import type { TableField } from './sectionQuery'
import { features, useRecordColumns } from './recordsTableColumns'

const ROW_HEIGHT = 44

export interface RecordsTableProps {
  tableFields: TableField[]
  records: RecordItem[]
  isLoading: boolean
  canWrite: boolean
  onEdit: (record: RecordItem) => void
  onDelete: (record: RecordItem) => void
  total?: number
  hasNextPage?: boolean
  isFetchingNextPage?: boolean
  fetchNextPage?: () => void
}

export function RecordsTable({
  tableFields,
  records,
  isLoading,
  canWrite,
  onEdit,
  onDelete,
  total,
  hasNextPage = false,
  isFetchingNextPage = false,
  fetchNextPage,
}: RecordsTableProps) {
  const { t, locale } = useI18n()
  const scrollRef = useRef<HTMLDivElement>(null)
  const columns = useRecordColumns({ tableFields, canWrite, onEdit, onDelete, t, locale })

  const table = useTable({ features, columns, data: records })
  const rowModel = table.getRowModel().rows
  const virtualizer = useVirtualizer({
    count: rowModel.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 6,
  })
  const virtualItems = virtualizer.getVirtualItems()
  const firstItem = virtualItems[0]
  const lastItem = virtualItems[virtualItems.length - 1]
  const lastIndex = lastItem?.index ?? -1

  useEffect(() => {
    if (!fetchNextPage || !hasNextPage || isFetchingNextPage || records.length === 0) {
      return
    }
    if (lastIndex >= records.length - 1 - 6) {
      fetchNextPage()
    }
  }, [lastIndex, records.length, hasNextPage, isFetchingNextPage, fetchNextPage])

  const focusRow = (index: number) => {
    if (index < 0 || index >= records.length) {
      return
    }
    virtualizer.scrollToIndex(index, { align: 'auto' })
    window.setTimeout(() => {
      const node = scrollRef.current?.querySelector<HTMLElement>(`[data-row-index="${index}"]`)
      node?.focus()
    }, 0)
  }

  if (isLoading) {
    return <LoadingBlock label={t.records.loading} />
  }

  return (
    <Card>
      <CardContent className="p-0">
        <Table
          containerRef={scrollRef}
          containerClassName="max-h-[70vh]"
          aria-label={t.records.tableLabel}
        >
          <TableHeader className="sticky top-0 z-10 bg-card">
            {table.getHeaderGroups().map((headerGroup) => (
              <TableRow key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <TableHead key={header.id}>
                    {header.isPlaceholder ? null : <table.FlexRender header={header} />}
                  </TableHead>
                ))}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {rowModel.length === 0 ? (
              <TableRow>
                <TableCell
                  colSpan={columns.length}
                  className="py-10 text-center text-muted-foreground"
                >
                  {t.section.emptyTable}
                </TableCell>
              </TableRow>
            ) : (
              <>
                {firstItem && firstItem.start > 0 ? (
                  <TableRow aria-hidden="true">
                    <TableCell colSpan={columns.length} className="p-0" style={{ height: firstItem.start }} />
                  </TableRow>
                ) : null}
                {virtualItems.map((virtualItem) => {
                  const row = rowModel[virtualItem.index]
                  return (
                    <TableRow
                      key={row.id}
                      data-row-index={virtualItem.index}
                      tabIndex={0}
                      className="focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                      onKeyDown={(event) => {
                        if (event.key === 'ArrowDown') {
                          event.preventDefault()
                          focusRow(virtualItem.index + 1)
                        }
                        if (event.key === 'ArrowUp') {
                          event.preventDefault()
                          focusRow(virtualItem.index - 1)
                        }
                        if (event.key === 'Home') {
                          event.preventDefault()
                          focusRow(0)
                        }
                        if (event.key === 'End') {
                          event.preventDefault()
                          focusRow(records.length - 1)
                        }
                      }}
                    >
                      {row.getAllCells().map((cell) => (
                        <TableCell key={cell.id}>
                          <table.FlexRender cell={cell} />
                        </TableCell>
                      ))}
                    </TableRow>
                  )
                })}
                {lastItem && virtualizer.getTotalSize() - lastItem.end > 0 ? (
                  <TableRow aria-hidden="true">
                    <TableCell
                      colSpan={columns.length}
                      className="p-0"
                      style={{ height: virtualizer.getTotalSize() - lastItem.end }}
                    />
                  </TableRow>
                ) : null}
              </>
            )}
          </TableBody>
        </Table>
        <div className="flex items-center justify-between gap-2 border-t border-border px-3 py-2 text-xs text-muted-foreground">
          <span>
            {records.length === 0
              ? t.section.noRecords
              : t.records.loadedRange(records.length, total ?? records.length)}
          </span>
          {hasNextPage ? (
            <Button
              variant="outline"
              size="sm"
              disabled={isFetchingNextPage}
              onClick={() => fetchNextPage?.()}
            >
              {isFetchingNextPage ? t.records.loadingMore : t.records.loadMore}
            </Button>
          ) : null}
        </div>
      </CardContent>
    </Card>
  )
}
