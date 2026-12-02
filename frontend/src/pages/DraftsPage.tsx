import { useState } from 'react'
import { Link } from '@tanstack/react-router'

import { useDrafts } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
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
import { DRAFT_STATUS_VARIANTS, draftStatusLabel } from '@/lib/draftStatus'

export function DraftsPage() {
  const [status, setStatus] = useState('')
  const drafts = useDrafts(status || undefined)

  return (
    <div className="space-y-4">
      <PageHeader
        title="Черновики"
        description="Все изменения схемы проходят конвейер черновик → превью → применение"
      />
      <div className="flex items-end gap-2">
        <div className="grid gap-1">
          <label htmlFor="draft-status" className="text-sm font-medium">
            Статус
          </label>
          <Select
            id="draft-status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="w-48"
          >
            <option value="">Все</option>
            <option value="pending">Ожидает</option>
            <option value="invalid">Невалидный</option>
            <option value="applied">Применён</option>
            <option value="rejected">Отклонён</option>
          </Select>
        </div>
      </div>

      {drafts.error ? <ErrorAlert error={drafts.error} title="Не удалось загрузить черновики" /> : null}
      {drafts.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>#</TableHead>
                  <TableHead>Статус</TableHead>
                  <TableHead>Операций</TableHead>
                  <TableHead>База</TableHead>
                  <TableHead>Автор</TableHead>
                  <TableHead>Создан</TableHead>
                  <TableHead>Примечание</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {drafts.data?.items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                      Черновиков нет
                    </TableCell>
                  </TableRow>
                ) : (
                  drafts.data?.items.map((draft) => (
                    <TableRow key={draft.id}>
                      <TableCell>
                        <Link
                          to="/admin/drafts/$draftId"
                          params={{ draftId: String(draft.id) }}
                          className="font-medium text-primary hover:underline"
                        >
                          #{draft.id}
                        </Link>
                      </TableCell>
                      <TableCell>
                        <Badge variant={DRAFT_STATUS_VARIANTS[draft.status] ?? 'secondary'}>
                          {draftStatusLabel(draft.status)}
                        </Badge>
                      </TableCell>
                      <TableCell>{draft.operations.length}</TableCell>
                      <TableCell>{draft.base_version ?? '—'}</TableCell>
                      <TableCell className="text-xs">
                        {draft.actor_type ?? '—'}
                        {draft.actor_id ? `: ${draft.actor_id}` : ''}
                      </TableCell>
                      <TableCell className="text-xs">{formatDateTime(draft.created_at)}</TableCell>
                      <TableCell className="max-w-[240px] truncate text-xs" title={draft.note ?? ''}>
                        {draft.note ?? '—'}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
