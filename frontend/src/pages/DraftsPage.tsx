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
import { useI18n } from '@/i18n'
import { formatDateTime } from '@/lib/format'
import { DRAFT_STATUS_VARIANTS, draftStatusLabel } from '@/lib/draftStatus'

export function DraftsPage() {
  const { t, locale } = useI18n()
  const [status, setStatus] = useState('')
  const drafts = useDrafts(status || undefined)

  return (
    <div className="space-y-4">
      <PageHeader title={t.admin.drafts.title} description={t.admin.drafts.description} />
      <div className="flex items-end gap-2">
        <div className="grid gap-1">
          <label htmlFor="draft-status" className="text-sm font-medium">
            {t.admin.drafts.status}
          </label>
          <Select
            id="draft-status"
            value={status}
            onChange={(event) => setStatus(event.target.value)}
            className="w-48"
          >
            <option value="">{t.admin.drafts.all}</option>
            <option value="pending">{t.admin.drafts.statusPending}</option>
            <option value="invalid">{t.admin.drafts.statusInvalid}</option>
            <option value="applied">{t.admin.drafts.statusApplied}</option>
            <option value="rejected">{t.admin.drafts.statusRejected}</option>
          </Select>
        </div>
      </div>

      {drafts.error ? <ErrorAlert error={drafts.error} title={t.admin.drafts.loadError} /> : null}
      {drafts.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t.admin.drafts.tableId}</TableHead>
                  <TableHead>{t.admin.drafts.tableStatus}</TableHead>
                  <TableHead>{t.admin.drafts.tableOperations}</TableHead>
                  <TableHead>{t.admin.drafts.tableBase}</TableHead>
                  <TableHead>{t.admin.drafts.tableAuthor}</TableHead>
                  <TableHead>{t.admin.drafts.tableCreated}</TableHead>
                  <TableHead>{t.admin.drafts.tableNote}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {drafts.data?.items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                      {t.admin.drafts.empty}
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
                          {draftStatusLabel(draft.status, t)}
                        </Badge>
                      </TableCell>
                      <TableCell>{draft.operations.length}</TableCell>
                      <TableCell>{draft.base_version ?? t.common.none}</TableCell>
                      <TableCell className="text-xs">
                        {draft.actor_type ?? t.common.none}
                        {draft.actor_id ? `: ${draft.actor_id}` : ''}
                      </TableCell>
                      <TableCell className="text-xs">
                        {formatDateTime(draft.created_at, locale)}
                      </TableCell>
                      <TableCell
                        className="max-w-[240px] truncate text-xs"
                        title={draft.note ?? ''}
                      >
                        {draft.note ?? t.common.none}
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
