import { useMemo, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { draftsApi } from '@/api'
import type { DraftOperation } from '@/api'
import { useDraft, useDraftPreview } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { useI18n } from '@/i18n'
import {
  CLASSIFICATION_VARIANTS,
  DRAFT_STATUS_VARIANTS,
  classificationLabel,
  draftStatusLabel,
} from '@/lib/draftStatus'
import { isApiError } from '@/lib/errors'
import { formatDateTime } from '@/lib/format'
import { DraftActionsSection } from './draft/DraftActionsSection'
import { DraftDiffCard } from './draft/DraftDiffCard'
import { DraftOperationsCard } from './draft/DraftOperationsCard'

export function DraftDetailPage({ draftId }: { draftId: number }) {
  const { t, locale } = useI18n()
  const queryClient = useQueryClient()
  const draftQuery = useDraft(draftId)
  const previewQuery = useDraftPreview(draftId)
  const draft = draftQuery.data
  const preview = previewQuery.data?.preview
  const [actionMessage, setActionMessage] = useState<string | null>(null)

  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['drafts'] }),
      queryClient.invalidateQueries({ queryKey: ['navigation'] }),
      queryClient.invalidateQueries({ queryKey: ['collections'] }),
      queryClient.invalidateQueries({ queryKey: ['records'] }),
    ])
  }

  const refreshDraft = async () => {
    await queryClient.invalidateQueries({ queryKey: ['drafts', 'detail', draftId] })
    await queryClient.invalidateQueries({ queryKey: ['drafts', 'preview', draftId] })
  }

  const save = useMutation({
    mutationFn: (operations: DraftOperation[]) => draftsApi.patch(draftId, { operations }),
    onSuccess: async () => {
      setActionMessage(t.admin.draftDetail.saved)
      await refreshDraft()
    },
  })

  const apply = useMutation({
    mutationFn: (confirmDestructive: boolean) => draftsApi.apply(draftId, confirmDestructive),
    onSuccess: async (response) => {
      const result = response.result as { schema_version?: number | null } | undefined
      setActionMessage(
        result?.schema_version
          ? t.admin.draftDetail.appliedWithVersion(result.schema_version)
          : t.admin.draftDetail.applied,
      )
      await refreshDraft()
      await invalidate()
    },
    onError: async (error) => {
      if (
        isApiError(error) &&
        (error.code === 'VERSION_CONFLICT' || error.code === 'CONFIRMATION_REQUIRED')
      ) {
        await refreshDraft()
      }
    },
  })

  const reject = useMutation({
    mutationFn: (reason: string) => draftsApi.reject(draftId, reason),
    onSuccess: async () => {
      setActionMessage(t.admin.draftDetail.rejected)
      await refreshDraft()
    },
  })

  const status = draft?.status ?? ''
  const editable = status === 'pending' || status === 'invalid'
  const actionDisabled = !editable || apply.isPending || reject.isPending
  const diffRows = useMemo(() => preview?.diff ?? [], [preview])

  if (draftQuery.isLoading) {
    return <LoadingBlock label={t.admin.draftDetail.loading} />
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.admin.draftDetail.title(draftId)}
        description={draft?.note ?? t.admin.draftDetail.descriptionDefault}
        actions={
          <>
            {draft ? (
              <Badge variant={DRAFT_STATUS_VARIANTS[draft.status] ?? 'secondary'}>
                {draftStatusLabel(draft.status, t)}
              </Badge>
            ) : null}
            {preview ? (
              <Badge variant={CLASSIFICATION_VARIANTS[preview.classification] ?? 'secondary'}>
                {classificationLabel(preview.classification, t)}
              </Badge>
            ) : null}
          </>
        }
      />

      {draftQuery.error ? (
        <ErrorAlert error={draftQuery.error} title={t.admin.draftDetail.notFound} />
      ) : null}
      {previewQuery.error ? (
        <ErrorAlert error={previewQuery.error} title={t.admin.draftDetail.previewError} />
      ) : null}
      {previewQuery.isFetching ? (
        <p className="text-sm text-muted-foreground">{t.admin.draftDetail.previewLoading}</p>
      ) : null}
      <DraftActionsSection
        draftId={draftId}
        draft={draft}
        preview={preview}
        editable={editable}
        actionMessage={actionMessage}
        actionDisabled={actionDisabled}
        onApply={async (confirm) => {
          setActionMessage(null)
          await apply.mutateAsync(confirm)
        }}
        onReject={async (reason) => {
          setActionMessage(null)
          await reject.mutateAsync(reason)
        }}
      />

      {preview ? <DraftDiffCard diffRows={diffRows} proposed={preview.proposed} /> : null}

      {draft ? (
        <DraftOperationsCard
          key={`${draft.id}-${draft.updated_at ?? ''}`}
          operations={draft.operations}
          editable={editable}
          savePending={save.isPending}
          saveError={save.error}
          onSave={(operations) => {
            setActionMessage(null)
            save.mutate(operations)
          }}
        />
      ) : null}

      {draft ? (
        <p className="text-xs text-muted-foreground">
          {t.admin.draftDetail.author}: {draft.actor_type ?? t.common.none}
          {draft.actor_id ? `: ${draft.actor_id}` : ''} ·{' '}
          {t.admin.draftDetail.baseVersion}: {draft.base_version ?? t.common.none} ·{' '}
          {t.admin.draftDetail.created} {formatDateTime(draft.created_at, locale)}
        </p>
      ) : null}
      {apply.error ? (
        <ErrorAlert error={apply.error} title={t.admin.draftDetail.applyFailed} />
      ) : null}
      {reject.error ? (
        <ErrorAlert error={reject.error} title={t.admin.draftDetail.rejectFailed} />
      ) : null}
    </div>
  )
}
