import type { Dispatch, SetStateAction } from 'react'

import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'

export interface AuditFilterValues {
  operation: string
  actor_type: string
  actor_id: string
  result: string
  target: string
}

export const EMPTY_AUDIT_FILTERS: AuditFilterValues = {
  operation: '',
  actor_type: '',
  actor_id: '',
  result: '',
  target: '',
}

export interface AuditFiltersProps {
  draft: AuditFilterValues
  setDraft: Dispatch<SetStateAction<AuditFilterValues>>
  onApply: () => void
  onReset: () => void
}

export function AuditFilters({ draft, setDraft, onApply, onReset }: AuditFiltersProps) {
  const t = useT()
  return (
    <Card>
      <CardContent className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="grid gap-1">
          <Label htmlFor="audit-operation">{t.admin.audit.operation}</Label>
          <Input
            id="audit-operation"
            value={draft.operation}
            placeholder={t.admin.audit.operationPlaceholder}
            onChange={(event) =>
              setDraft((current) => ({ ...current, operation: event.target.value }))
            }
          />
        </div>
        <div className="grid gap-1">
          <Label htmlFor="audit-actor-type">{t.admin.audit.actorType}</Label>
          <Select
            id="audit-actor-type"
            value={draft.actor_type}
            onChange={(event) =>
              setDraft((current) => ({ ...current, actor_type: event.target.value }))
            }
          >
            <option value="">{t.common.all}</option>
            <option value="user">user</option>
            <option value="agent">agent</option>
            <option value="system">system</option>
          </Select>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="audit-actor-id">{t.admin.audit.actor}</Label>
          <Input
            id="audit-actor-id"
            value={draft.actor_id}
            placeholder={t.admin.audit.actorPlaceholder}
            onChange={(event) =>
              setDraft((current) => ({ ...current, actor_id: event.target.value }))
            }
          />
        </div>
        <div className="grid gap-1">
          <Label htmlFor="audit-result">{t.admin.audit.result}</Label>
          <Select
            id="audit-result"
            value={draft.result}
            onChange={(event) =>
              setDraft((current) => ({ ...current, result: event.target.value }))
            }
          >
            <option value="">{t.common.all}</option>
            <option value="success">success</option>
            <option value="failure">failure</option>
          </Select>
        </div>
        <div className="grid gap-1">
          <Label htmlFor="audit-target">{t.admin.audit.target}</Label>
          <Input
            id="audit-target"
            value={draft.target}
            placeholder={t.admin.audit.targetPlaceholder}
            onChange={(event) =>
              setDraft((current) => ({ ...current, target: event.target.value }))
            }
          />
        </div>
        <div className="flex items-end gap-2 sm:col-span-2 lg:col-span-5">
          <Button onClick={onApply}>{t.admin.audit.apply}</Button>
          <Button variant="ghost" onClick={onReset}>
            {t.admin.audit.reset}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
