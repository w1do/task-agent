import type { CollectionPayload, DiffChange } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useT } from '@/i18n'

export interface DraftDiffCardProps {
  diffRows: DiffChange[]
  proposed: Record<string, CollectionPayload | null>
}

export function DraftDiffCard({ diffRows, proposed }: DraftDiffCardProps) {
  const t = useT()
  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>{t.admin.draftDetail.diffTitle}</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {diffRows.length === 0 ? (
            <p className="p-4 text-sm text-muted-foreground">
              {t.admin.draftDetail.diffEmpty}
            </p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t.admin.draftDetail.diffKind}</TableHead>
                  <TableHead>{t.admin.draftDetail.diffCollection}</TableHead>
                  <TableHead>{t.admin.draftDetail.diffField}</TableHead>
                  <TableHead>{t.admin.draftDetail.diffClassification}</TableHead>
                  <TableHead>{t.admin.draftDetail.diffBeforeAfter}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {diffRows.map((change, index) => (
                  <TableRow key={`${change.kind}-${index}`}>
                    <TableCell className="font-mono text-xs">{change.kind}</TableCell>
                    <TableCell className="text-xs">
                      {change.collection ?? change.menu ?? t.common.none}
                    </TableCell>
                    <TableCell className="text-xs">{change.field ?? t.common.none}</TableCell>
                    <TableCell>
                      <Badge variant={change.destructive ? 'destructive' : 'secondary'}>
                        {change.destructive
                          ? t.admin.draftDetail.diffDestructive
                          : t.admin.draftDetail.diffAdditive}
                      </Badge>
                    </TableCell>
                    <TableCell className="max-w-[360px] text-xs">
                      <details>
                        <summary className="cursor-pointer">{t.common.show}</summary>
                        <pre className="mt-1 whitespace-pre-wrap break-all text-[11px]">
                          {JSON.stringify(
                            { before: change.before, after: change.after },
                            null,
                            2,
                          )}
                        </pre>
                      </details>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {Object.keys(proposed).length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>{t.admin.draftDetail.schemaTitle}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {Object.entries(proposed).map(([slug, schema]) => (
              <details key={slug} className="rounded-md border p-3">
                <summary className="cursor-pointer text-sm font-medium">
                  {slug}
                  {schema === null ? t.admin.draftDetail.schemaDeleted : ''}
                </summary>
                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all text-xs">
                  {JSON.stringify(schema, null, 2)}
                </pre>
              </details>
            ))}
          </CardContent>
        </Card>
      ) : null}
    </>
  )
}
