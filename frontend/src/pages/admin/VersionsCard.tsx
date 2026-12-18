import type { CollectionVersion } from '@/api'
import { LoadingBlock } from '@/components/LoadingBlock'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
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

export interface VersionsCardProps {
  versions: CollectionVersion[]
  currentVersion: number | undefined
  isLoading: boolean
  rollbackPending: boolean
  onRollback: (version: number) => void
}

export function VersionsCard({
  versions,
  currentVersion,
  isLoading,
  rollbackPending,
  onRollback,
}: VersionsCardProps) {
  const { t, locale } = useI18n()
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t.admin.builder.versionsTitle}</CardTitle>
        <CardDescription>{t.admin.builder.versionsDescription}</CardDescription>
      </CardHeader>
      <CardContent className="p-0">
        {isLoading ? (
          <LoadingBlock />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.admin.builder.version}</TableHead>
                <TableHead>{t.admin.builder.operation}</TableHead>
                <TableHead>{t.admin.builder.author}</TableHead>
                <TableHead>{t.admin.builder.created}</TableHead>
                <TableHead>{t.common.actions}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {versions.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={5} className="py-8 text-center text-muted-foreground">
                    {t.admin.builder.emptyVersions}
                  </TableCell>
                </TableRow>
              ) : (
                versions.map((version) => (
                  <TableRow key={version.id}>
                    <TableCell>
                      <Badge variant="outline">v{version.version}</Badge>
                      {version.version === currentVersion ? (
                        <span className="ml-2 text-xs text-muted-foreground">
                          {t.admin.builder.current}
                        </span>
                      ) : null}
                    </TableCell>
                    <TableCell className="text-xs">
                      {version.operation ?? t.common.none}
                    </TableCell>
                    <TableCell className="text-xs">
                      {version.actor_type ?? t.common.none}
                      {version.actor_id ? `: ${version.actor_id}` : ''}
                    </TableCell>
                    <TableCell className="text-xs">
                      {formatDateTime(version.created_at, locale)}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={rollbackPending || version.version === currentVersion}
                        onClick={() => onRollback(version.version)}
                      >
                        {t.admin.builder.rollback}
                      </Button>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}
