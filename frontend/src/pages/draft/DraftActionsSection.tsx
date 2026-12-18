import type { Draft, Preview } from '@/api'
import { DraftActionBar } from '@/components/DraftActionBar'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { useI18n } from '@/i18n'
import { draftStatusLabel } from '@/lib/draftStatus'
import { formatDateTime } from '@/lib/format'

export interface DraftActionsSectionProps {
  draftId: number
  draft: Draft | undefined
  preview: Preview | undefined
  editable: boolean
  actionMessage: string | null
  actionDisabled: boolean
  onApply: (confirm: boolean) => Promise<void>
  onReject: (reason: string) => Promise<void>
}

export function DraftActionsSection({
  draftId,
  draft,
  preview,
  editable,
  actionMessage,
  actionDisabled,
  onApply,
  onReject,
}: DraftActionsSectionProps) {
  const { t, locale } = useI18n()
  return (
    <>
      {actionMessage ? (
        <Alert variant="success">
          <AlertTitle>{t.admin.draftDetail.ready}</AlertTitle>
          <AlertDescription role="status">{actionMessage}</AlertDescription>
        </Alert>
      ) : null}

      {draft && editable ? (
        <Card>
          <CardHeader>
            <CardTitle>{t.admin.draftDetail.applyTitle}</CardTitle>
          </CardHeader>
          <CardContent>
            <DraftActionBar
              draftId={draftId}
              classification={preview?.classification ?? 'invalid'}
              warnings={preview?.warnings ?? []}
              disabled={actionDisabled || preview?.classification === 'invalid'}
              apply={onApply}
              reject={onReject}
            />
          </CardContent>
        </Card>
      ) : null}

      {draft && !editable ? (
        <Alert>
          <AlertTitle>{t.admin.draftDetail.statusTitle(draftStatusLabel(draft.status, t))}</AlertTitle>
          <AlertDescription>
            {draft.applied_at
              ? t.admin.draftDetail.appliedAt(
                  formatDateTime(draft.applied_at, locale),
                  draft.applied_version ? String(draft.applied_version) : '',
                )
              : draft.rejected_at
                ? t.admin.draftDetail.rejectedAt(formatDateTime(draft.rejected_at, locale))
                : t.admin.draftDetail.notApplicable}
          </AlertDescription>
        </Alert>
      ) : null}

      {preview?.errors.length ? (
        <Alert variant="destructive">
          <AlertTitle>{t.admin.draftDetail.errorsTitle}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc space-y-1 pl-5">
              {preview.errors.map((error, index) => (
                <li key={`${error.code}-${index}`}>
                  <span className="font-mono text-xs">{error.code}</span>: {error.message}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}

      {preview && preview.warnings.length > 0 ? (
        <Alert variant="warning">
          <AlertTitle>{t.admin.draftDetail.warningsTitle}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc space-y-1 pl-5">
              {preview.warnings.map((warning, index) => (
                <li key={`${warning.code}-${index}`}>
                  {warning.message}
                  {typeof warning.records_with_values === 'number'
                    ? t.admin.draftDetail.warningsCount(warning.records_with_values)
                    : null}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}
    </>
  )
}
