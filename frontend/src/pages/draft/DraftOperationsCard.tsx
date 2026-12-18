import { useState } from 'react'

import type { DraftOperation } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { useT } from '@/i18n'

export interface DraftOperationsCardProps {
  operations: DraftOperation[]
  editable: boolean
  savePending: boolean
  saveError: unknown
  onSave: (operations: DraftOperation[]) => void
}

export function DraftOperationsCard({
  operations,
  editable,
  savePending,
  saveError,
  onSave,
}: DraftOperationsCardProps) {
  const t = useT()
  const [draftText, setDraftText] = useState<string | null>(null)
  const [parseError, setParseError] = useState<string | null>(null)
  const text = draftText ?? JSON.stringify(operations, null, 2)

  const save = () => {
    let parsed: unknown
    try {
      parsed = JSON.parse(text)
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error)
      setParseError(t.admin.draftDetail.invalidJson(message))
      return
    }
    if (!Array.isArray(parsed)) {
      setParseError(t.admin.draftDetail.expectedArray)
      return
    }
    setParseError(null)
    onSave(parsed as DraftOperation[])
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t.admin.draftDetail.operationsTitle}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <Textarea
          aria-label={t.admin.draftDetail.operationsAria}
          className="min-h-[220px] font-mono text-xs"
          value={text}
          readOnly={!editable}
          onChange={(event) => setDraftText(event.target.value)}
        />
        {parseError ? <p className="text-sm text-destructive">{parseError}</p> : null}
        {saveError ? (
          <ErrorAlert error={saveError} title={t.admin.draftDetail.saveFailed} />
        ) : null}
        {editable ? (
          <div className="flex gap-2">
            <Button variant="outline" disabled={savePending} onClick={save}>
              {savePending ? t.admin.draftDetail.saving : t.admin.draftDetail.saveOperations}
            </Button>
            <Button variant="ghost" onClick={() => setDraftText(null)}>
              {t.admin.draftDetail.restoreOriginal}
            </Button>
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}
