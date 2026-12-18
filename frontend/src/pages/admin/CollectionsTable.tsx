import { Link } from '@tanstack/react-router'

import type { Collection } from '@/api'
import { Badge } from '@/components/ui/badge'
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

export function CollectionsTable({ collections }: { collections: Collection[] }) {
  const { t, locale } = useI18n()
  return (
    <Card>
      <CardContent className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t.admin.collections.tableSection}</TableHead>
              <TableHead>{t.admin.collections.tableSlug}</TableHead>
              <TableHead>{t.admin.collections.tableFields}</TableHead>
              <TableHead>{t.admin.collections.tableVersion}</TableHead>
              <TableHead>{t.admin.collections.tableUpdated}</TableHead>
              <TableHead>{t.common.actions}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {collections.length === 0 ? (
              <TableRow>
                <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">
                  {t.admin.collections.empty}
                </TableCell>
              </TableRow>
            ) : (
              collections.map((collection) => (
                <TableRow key={collection.id}>
                  <TableCell className="font-medium">{collection.name}</TableCell>
                  <TableCell className="font-mono text-xs">{collection.slug}</TableCell>
                  <TableCell>{collection.fields.length}</TableCell>
                  <TableCell>
                    <Badge variant="outline">v{collection.schema_version}</Badge>
                  </TableCell>
                  <TableCell className="text-xs">
                    {formatDateTime(collection.updated_at, locale)}
                  </TableCell>
                  <TableCell className="text-right">
                    <Link
                      to="/admin/collections/$slug"
                      params={{ slug: collection.slug }}
                      className="text-sm text-primary hover:underline"
                    >
                      {t.admin.collections.builderLink}
                    </Link>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
