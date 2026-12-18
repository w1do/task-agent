import { Link } from '@tanstack/react-router'

import type { Collection, Section } from '@/api'
import { Breadcrumbs } from '@/components/Breadcrumbs'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useT } from '@/i18n'

export interface SectionHeaderProps {
  slug: string
  section: Section | undefined
  collection: Collection | undefined
  canWrite: boolean
  isSuperadmin: boolean
  canCreate: boolean
  onCreate: () => void
}

export function SectionHeader({
  slug,
  section,
  collection,
  canWrite,
  isSuperadmin,
  canCreate,
  onCreate,
}: SectionHeaderProps) {
  const t = useT()
  const breadcrumbs = section?.breadcrumbs ?? [
    { label: t.section.breadcrumbHome, href: '/', collection_slug: null },
    {
      label: section?.name ?? collection?.name ?? slug,
      href: `/c/${slug}`,
      collection_slug: slug,
    },
  ]
  const schemaVersion = collection?.schema_version ?? section?.schema_version ?? t.common.none
  return (
    <>
      <Breadcrumbs items={breadcrumbs} />
      <PageHeader
        title={collection?.name ?? section?.name ?? slug}
        description={collection?.description ?? section?.description ?? undefined}
        actions={
          <>
            <Badge variant="outline">{t.section.schemaVersion(schemaVersion)}</Badge>
            {section && !canWrite ? (
              <Badge variant="outline">{t.section.readOnly}</Badge>
            ) : null}
            {isSuperadmin ? (
              <Link
                to="/admin/collections/$slug"
                params={{ slug }}
                className="text-sm text-primary underline-offset-4 hover:underline"
              >
                {t.section.fieldBuilder}
              </Link>
            ) : null}
            {canWrite ? (
              <Button onClick={onCreate} disabled={!canCreate}>
                {t.section.createRecord}
              </Button>
            ) : null}
          </>
        }
      />
    </>
  )
}
