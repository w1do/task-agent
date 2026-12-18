import type { AuditEntry } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { Badge } from '@/components/ui/badge'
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
import { formatDateTime } from '@/lib/format'

export interface AuditTableProps {
  entries: AuditEntry[]
  total: number
  offset: number
  pageSize: number
  isLoading: boolean
  error: unknown
  onPrev: () => void
  onNext: () => void
}

export function AuditTable({
  entries,
  total,
  offset,
  pageSize,
  isLoading,
  error,
  onPrev,
  onNext,
}: AuditTableProps) {
  const { t, locale } = useI18n()
  return (
    <>
      {error ? <ErrorAlert error={error} title={t.admin.audit.loadError} /> : null}
      {isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t.admin.audit.time}</TableHead>
                  <TableHead>{t.admin.audit.actor}</TableHead>
                  <TableHead>{t.admin.audit.operation}</TableHead>
                  <TableHead>{t.admin.audit.target}</TableHead>
                  <TableHead>{t.admin.audit.result}</TableHead>
                  <TableHead>{t.admin.audit.reason}</TableHead>
                  <TableHead>{t.admin.audit.details}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {entries.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                      {t.admin.audit.empty}
                    </TableCell>
                  </TableRow>
                ) : (
                  entries.map((entry) => (
                    <TableRow key={entry.id}>
                      <TableCell className="whitespace-nowrap text-xs">
                        {formatDateTime(entry.ts, locale)}
                      </TableCell>
                      <TableCell className="text-xs">
                        {entry.actor_type}
                        {entry.actor_id ? `: ${entry.actor_id}` : ''}
                      </TableCell>
                      <TableCell className="font-mono text-xs">{entry.operation}</TableCell>
                      <TableCell className="text-xs">{entry.target ?? t.common.none}</TableCell>
                      <TableCell>
                        <Badge variant={entry.result === 'success' ? 'success' : 'destructive'}>
                          {entry.result}
                        </Badge>
                      </TableCell>
                      <TableCell className="max-w-[220px] text-xs">
                        {entry.reason ?? t.common.none}
                      </TableCell>
                      <TableCell className="max-w-[260px] text-xs">
                        {entry.details ? (
                          <details>
                            <summary className="cursor-pointer">{t.common.show}</summary>
                            <pre className="mt-1 whitespace-pre-wrap break-all text-[11px]">
                              {JSON.stringify(entry.details, null, 2)}
                            </pre>
                          </details>
                        ) : (
                          t.common.none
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
            ? t.admin.audit.none
            : t.admin.audit.recordsRange(offset + 1, Math.min(offset + pageSize, total), total)}
        </span>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" disabled={offset === 0} onClick={onPrev}>
            {t.admin.audit.prev}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={offset + pageSize >= total}
            onClick={onNext}
          >
            {t.admin.audit.next}
          </Button>
        </div>
      </div>
    </>
  )
}
