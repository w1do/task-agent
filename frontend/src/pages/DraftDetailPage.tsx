import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { draftsApi } from '@/api'
import type { DiffChange, DraftOperation, PreviewWarning } from '@/api'
import { useDraft, useDraftPreview } from '@/api/hooks'
import { DraftActionBar } from '@/components/DraftActionBar'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Textarea } from '@/components/ui/textarea'
import {
  CLASSIFICATION_VARIANTS,
  DRAFT_STATUS_VARIANTS,
  classificationLabel,
  draftStatusLabel,
} from '@/lib/draftStatus'
import { isApiError } from '@/lib/errors'
import { formatDateTime } from '@/lib/format'

export function DraftDetailPage({ draftId }: { draftId: number }) {
  const queryClient = useQueryClient()
  const draftQuery = useDraft(draftId)
  const previewQuery = useDraftPreview(draftId)
  const draft = draftQuery.data
  const preview = previewQuery.data?.preview

  const [editorText, setEditorText] = useState('')
  const [editorError, setEditorError] = useState<string | null>(null)
  const [actionMessage, setActionMessage] = useState<string | null>(null)

  useEffect(() => {
    if (draft) {
      setEditorText(JSON.stringify(draft.operations, null, 2))
    }
  }, [draft])

  const invalidate = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['drafts'] }),
      queryClient.invalidateQueries({ queryKey: ['navigation'] }),
      queryClient.invalidateQueries({ queryKey: ['collections'] }),
      queryClient.invalidateQueries({ queryKey: ['records'] }),
    ])
  }

  const save = useMutation({
    mutationFn: async (operations: DraftOperation[]) =>
      draftsApi.patch(draftId, { operations }),
    onSuccess: async () => {
      setEditorError(null)
      setActionMessage('Черновик сохранён')
      await queryClient.invalidateQueries({ queryKey: ['drafts', 'detail', draftId] })
      await queryClient.invalidateQueries({ queryKey: ['drafts', 'preview', draftId] })
    },
  })

  const apply = useMutation({
    mutationFn: (confirmDestructive: boolean) => draftsApi.apply(draftId, confirmDestructive),
    onSuccess: async (response) => {
      const result = response.result as { schema_version?: number | null } | undefined
      setActionMessage(
        result?.schema_version
          ? `Черновик применён, версия схемы: ${result.schema_version}`
          : 'Черновик применён',
      )
      await queryClient.invalidateQueries({ queryKey: ['drafts', 'detail', draftId] })
      await queryClient.invalidateQueries({ queryKey: ['drafts', 'preview', draftId] })
      await invalidate()
    },
    onError: async (error) => {
      if (
        isApiError(error) &&
        (error.code === 'VERSION_CONFLICT' || error.code === 'CONFIRMATION_REQUIRED')
      ) {
        await queryClient.invalidateQueries({ queryKey: ['drafts', 'preview', draftId] })
        await queryClient.invalidateQueries({ queryKey: ['drafts', 'detail', draftId] })
      }
    },
  })

  const reject = useMutation({
    mutationFn: (reason: string) => draftsApi.reject(draftId, reason),
    onSuccess: async () => {
      setActionMessage('Черновик отклонён')
      await queryClient.invalidateQueries({ queryKey: ['drafts', 'detail', draftId] })
      await queryClient.invalidateQueries({ queryKey: ['drafts', 'preview', draftId] })
    },
  })

  const status = draft?.status ?? ''
  const editable = status === 'pending' || status === 'invalid'
  const actionDisabled = !editable || apply.isPending || reject.isPending

  const diffRows = useMemo(() => preview?.diff ?? [], [preview])

  if (draftQuery.isLoading) {
    return <LoadingBlock label="Загрузка черновика…" />
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={`Черновик #${draftId}`}
        description={draft?.note ?? 'Изменения схемы, ожидающие применения'}
        actions={
          <>
            {draft ? (
              <Badge variant={DRAFT_STATUS_VARIANTS[draft.status] ?? 'secondary'}>
                {draftStatusLabel(draft.status)}
              </Badge>
            ) : null}
            {preview ? (
              <Badge variant={CLASSIFICATION_VARIANTS[preview.classification] ?? 'secondary'}>
                {classificationLabel(preview.classification)}
              </Badge>
            ) : null}
          </>
        }
      />

      {draftQuery.error ? <ErrorAlert error={draftQuery.error} title="Черновик не найден" /> : null}
      {previewQuery.error ? <ErrorAlert error={previewQuery.error} title="Не удалось построить превью" /> : null}
      {previewQuery.isFetching ? <p className="text-sm text-muted-foreground">Обновление превью…</p> : null}

      {actionMessage ? (
        <Alert variant="success">
          <AlertTitle>Готово</AlertTitle>
          <AlertDescription>{actionMessage}</AlertDescription>
        </Alert>
      ) : null}

      {draft && editable ? (
        <Card>
          <CardHeader>
            <CardTitle>Применение</CardTitle>
          </CardHeader>
          <CardContent>
            <DraftActionBar
              draftId={draftId}
              classification={preview?.classification ?? 'invalid'}
              warnings={preview?.warnings ?? []}
              disabled={actionDisabled || preview?.classification === 'invalid'}
              apply={async (confirm) => {
                setActionMessage(null)
                await apply.mutateAsync(confirm)
              }}
              reject={async (reason) => {
                setActionMessage(null)
                await reject.mutateAsync(reason)
              }}
            />
          </CardContent>
        </Card>
      ) : null}

      {draft && !editable ? (
        <Alert>
          <AlertTitle>Черновик в статусе «{draftStatusLabel(draft.status)}»</AlertTitle>
          <AlertDescription>
            {draft.applied_at
              ? `Применён ${formatDateTime(draft.applied_at)}${draft.applied_version ? `, версия ${draft.applied_version}` : ''}`
              : draft.rejected_at
                ? `Отклонён ${formatDateTime(draft.rejected_at)}`
                : 'Изменения применить нельзя.'}
          </AlertDescription>
        </Alert>
      ) : null}

      {preview?.errors.length ? (
        <Alert variant="destructive">
          <AlertTitle>Ошибки черновика</AlertTitle>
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
          <AlertTitle>Предупреждения о потере данных</AlertTitle>
          <AlertDescription>
            <ul className="list-disc space-y-1 pl-5">
              {preview.warnings.map((warning: PreviewWarning, index: number) => (
                <li key={`${warning.code}-${index}`}>
                  {warning.message}
                  {typeof warning.records_with_values === 'number'
                    ? ` (записей: ${warning.records_with_values})`
                    : null}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Дифф изменений</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {diffRows.length === 0 ? (
            <p className="p-4 text-sm text-muted-foreground">Изменений нет.</p>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Вид</TableHead>
                  <TableHead>Коллекция</TableHead>
                  <TableHead>Поле</TableHead>
                  <TableHead>Классификация</TableHead>
                  <TableHead>До / после</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {diffRows.map((change: DiffChange, index: number) => (
                  <TableRow key={`${change.kind}-${index}`}>
                    <TableCell className="font-mono text-xs">{change.kind}</TableCell>
                    <TableCell className="text-xs">{change.collection ?? change.menu ?? '—'}</TableCell>
                    <TableCell className="text-xs">{change.field ?? '—'}</TableCell>
                    <TableCell>
                      <Badge variant={change.destructive ? 'destructive' : 'secondary'}>
                        {change.destructive ? 'деструктивное' : 'аддитивное'}
                      </Badge>
                    </TableCell>
                    <TableCell className="max-w-[360px] text-xs">
                      <details>
                        <summary className="cursor-pointer">показать</summary>
                        <pre className="mt-1 whitespace-pre-wrap break-all text-[11px]">
                          {JSON.stringify({ before: change.before, after: change.after }, null, 2)}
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

      {preview && Object.keys(preview.proposed).length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Итоговая схема</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {Object.entries(preview.proposed).map(([slug, schema]) => (
              <details key={slug} className="rounded-md border p-3">
                <summary className="cursor-pointer text-sm font-medium">
                  {slug}
                  {schema === null ? ' (будет удалена)' : ''}
                </summary>
                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all text-xs">
                  {JSON.stringify(schema, null, 2)}
                </pre>
              </details>
            ))}
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Операции черновика</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Textarea
            aria-label="JSON операций"
            className="min-h-[220px] font-mono text-xs"
            value={editorText}
            readOnly={!editable}
            onChange={(event) => setEditorText(event.target.value)}
          />
          {editorError ? <p className="text-sm text-destructive">{editorError}</p> : null}
          {save.error ? <ErrorAlert error={save.error} title="Не удалось сохранить черновик" /> : null}
          {editable ? (
            <div className="flex gap-2">
              <Button
                variant="outline"
                disabled={save.isPending}
                onClick={() => {
                  let parsed: unknown
                  try {
                    parsed = JSON.parse(editorText)
                  } catch (parseError) {
                    setEditorError(
                      `Некорректный JSON: ${parseError instanceof Error ? parseError.message : String(parseError)}`,
                    )
                    return
                  }
                  if (!Array.isArray(parsed)) {
                    setEditorError('Ожидается JSON-массив операций')
                    return
                  }
                  setEditorError(null)
                  save.mutate(parsed as DraftOperation[])
                }}
              >
                {save.isPending ? 'Сохранение…' : 'Сохранить операции'}
              </Button>
              <Button variant="ghost" onClick={() => setEditorText(JSON.stringify(draft?.operations ?? [], null, 2))}>
                Вернуть исходные
              </Button>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {draft ? (
        <p className="text-xs text-muted-foreground">
          Автор: {draft.actor_type ?? '—'}
          {draft.actor_id ? `: ${draft.actor_id}` : ''} · базовая версия:{' '}
          {draft.base_version ?? '—'} · создан {formatDateTime(draft.created_at)}
        </p>
      ) : null}
      {apply.error ? <ErrorAlert error={apply.error} title="Применение не удалось" /> : null}
      {reject.error ? <ErrorAlert error={reject.error} title="Отклонение не удалось" /> : null}
    </div>
  )
}
