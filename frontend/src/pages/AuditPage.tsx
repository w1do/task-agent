import { useState } from 'react'

import type { AuditQuery } from '@/api'
import { useAudit } from '@/api/hooks'
import { PageHeader } from '@/components/PageHeader'
import { useT } from '@/i18n'
import {
  AuditFilters,
  EMPTY_AUDIT_FILTERS,
  type AuditFilterValues,
} from './audit/AuditFilters'
import { AuditTable } from './audit/AuditTable'

const PAGE_SIZE = 50

export function AuditPage() {
  const t = useT()
  const [draft, setDraft] = useState<AuditFilterValues>(EMPTY_AUDIT_FILTERS)
  const [filters, setFilters] = useState<AuditFilterValues>(EMPTY_AUDIT_FILTERS)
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

  return (
    <div className="space-y-4">
      <PageHeader title={t.admin.audit.title} description={t.admin.audit.description} />
      <AuditFilters
        draft={draft}
        setDraft={setDraft}
        onApply={() => {
          setFilters(draft)
          setOffset(0)
        }}
        onReset={() => {
          setDraft(EMPTY_AUDIT_FILTERS)
          setFilters(EMPTY_AUDIT_FILTERS)
          setOffset(0)
        }}
      />
      <AuditTable
        entries={audit.data?.items ?? []}
        total={total}
        offset={offset}
        pageSize={PAGE_SIZE}
        isLoading={audit.isLoading}
        error={audit.error}
        onPrev={() => setOffset((current) => Math.max(current - PAGE_SIZE, 0))}
        onNext={() => setOffset((current) => current + PAGE_SIZE)}
      />
    </div>
  )
}
