import { useState } from 'react'

import type { AuditQuery } from '@/api'
import { useAudit } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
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

const PAGE_SIZE = 50

interface AuditFilters {
  operation: string
  actor_type: string
  actor_id: string
  result: string
  target: string
}

const EMPTY_FILTERS: AuditFilters = {
  operation: '',
  actor_type: '',
  actor_id: '',
  result: '',
  target: '',
}

export function AuditPage() {
  const [draft, setDraft] = useState<AuditFilters>(EMPTY_FILTERS)
  const [filters, setFilters] = useState<AuditFilters>(EMPTY_FILTERS)
  const [offset, setOffset] = useState(0)

  const query: AuditQuery = {
    operation: filters.operation || undefined,
    actor_type: filters.actor_type || undefined,
    actor_id: filters.actor_id || undefined,
    result: filters.result || undefined,
    target: filters.target || undefined,
    limit: PAGE_SIZE,
    offset,
  }
  const audit = useAudit(query)
  const total = audit.data?.total ?? 0

  const applyFilters = () => {
    setFilters(draft)
    setOffset(0)
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Аудит" description="Неизменяемый журнал действий пользователей и агента" />
      <Card>
        <CardContent className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
          <div className="grid gap-1">
            <Label htmlFor="audit-operation">Операция</Label>
            <Input
              id="audit-operation"
              value={draft.operation}
              placeholder="draft.apply"
              onChange={(event) => setDraft((current) => ({ ...current, operation: event.target.value }))}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="audit-actor-type">Тип актора</Label>
            <Select
              id="audit-actor-type"
              value={draft.actor_type}
              onChange={(event) => setDraft((current) => ({ ...current, actor_type: event.target.value }))}
            >
              <option value="">Все</option>
              <option value="user">user</option>
              <option value="agent">agent</option>
              <option value="system">system</option>
            </Select>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="audit-actor-id">Актор</Label>
            <Input
              id="audit-actor-id"
              value={draft.actor_id}
              placeholder="admin@example.com"
              onChange={(event) => setDraft((current) => ({ ...current, actor_id: event.target.value }))}
            />
          </div>
          <div className="grid gap-1">
            <Label htmlFor="audit-result">Результат</Label>
            <Select
              id="audit-result"
              value={draft.result}
              onChange={(event) => setDraft((current) => ({ ...current, result: event.target.value }))}
            >
              <option value="">Все</option>
              <option value="success">success</option>
              <option value="failure">failure</option>
            </Select>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="audit-target">Объект</Label>
            <Input
              id="audit-target"
              value={draft.target}
              placeholder="collection:deals"
              onChange={(event) => setDraft((current) => ({ ...current, target: event.target.value }))}
            />
          </div>
          <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-5">
            <Button onClick={applyFilters}>Применить</Button>
            <Button
              variant="ghost"
              onClick={() => {
                setDraft(EMPTY_FILTERS)
                setFilters(EMPTY_FILTERS)
                setOffset(0)
              }}
            >
              Сбросить
            </Button>
          </div>
        </CardContent>
      </Card>

      {audit.error ? <ErrorAlert error={audit.error} title="Не удалось загрузить журнал" /> : null}
      {audit.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Время</TableHead>
                  <TableHead>Актор</TableHead>
                  <TableHead>Операция</TableHead>
                  <TableHead>Объект</TableHead>
                  <TableHead>Результат</TableHead>
                  <TableHead>Причина</TableHead>
                  <TableHead>Детали</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {audit.data?.items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                      Записей нет
                    </TableCell>
                  </TableRow>
                ) : (
                  audit.data?.items.map((entry) => (
                    <TableRow key={entry.id}>
                      <TableCell className="whitespace-nowrap text-xs">
                        {formatDateTime(entry.ts)}
                      </TableCell>
                      <TableCell className="text-xs">
                        {entry.actor_type}
                        {entry.actor_id ? `: ${entry.actor_id}` : ''}
                      </TableCell>
                      <TableCell className="font-mono text-xs">{entry.operation}</TableCell>
                      <TableCell className="text-xs">{entry.target ?? '—'}</TableCell>
                      <TableCell>
                        <Badge variant={entry.result === 'success' ? 'success' : 'destructive'}>
                          {entry.result}
                        </Badge>
                      </TableCell>
                      <TableCell className="max-w-[220px] text-xs">{entry.reason ?? '—'}</TableCell>
                      <TableCell className="max-w-[260px] text-xs">
                        {entry.details ? (
                          <details>
                            <summary className="cursor-pointer">показать</summary>
                            <pre className="mt-1 whitespace-pre-wrap break-all text-[11px]">
                              {JSON.stringify(entry.details, null, 2)}
                            </pre>
                          </details>
                        ) : (
                          '—'
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <div className="flex items-center justify-between text-sm">
        <span className="text-muted-foreground">
          {total === 0
            ? 'Нет записей'
            : `Записи ${offset + 1}–${Math.min(offset + PAGE_SIZE, total)} из ${total}`}
        </span>
        <div className="flex gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={offset === 0}
            onClick={() => setOffset((current) => Math.max(current - PAGE_SIZE, 0))}
          >
            Назад
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset((current) => current + PAGE_SIZE)}
          >
            Вперёд
          </Button>
        </div>
      </div>
    </div>
  )
}
