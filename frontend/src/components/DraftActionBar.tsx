import { useState } from 'react'

import type { PreviewWarning } from '@/api'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { errorMessage } from '@/lib/errors'

export interface DraftActionBarProps {
  draftId: number
  classification: string
  warnings: PreviewWarning[]
  apply: (confirmDestructive: boolean) => Promise<unknown>
  reject: (reason: string) => Promise<unknown>
  disabled?: boolean
}

/**
 * Apply/reject controls of a draft. Destructive drafts are applied only after an
 * explicit confirmation dialog that sends `confirm_destructive: true`.
 */
export function DraftActionBar({
  draftId,
  classification,
  warnings,
  apply,
  reject,
  disabled = false,
}: DraftActionBarProps) {
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [rejectOpen, setRejectOpen] = useState(false)
  const [reason, setReason] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>(null)

  const destructive = classification === 'destructive'

  const runApply = async (confirmDestructive: boolean) => {
    setPending(true)
    setError(null)
    try {
      await apply(confirmDestructive)
      setConfirmOpen(false)
    } catch (applyError) {
      setError(applyError)
    } finally {
      setPending(false)
    }
  }

  const runReject = async () => {
    setPending(true)
    setError(null)
    try {
      await reject(reason)
      setRejectOpen(false)
    } catch (rejectError) {
      setError(rejectError)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <Button
          variant={destructive ? 'destructive' : 'default'}
          disabled={disabled || pending}
          onClick={() => {
            if (destructive) {
              setConfirmOpen(true)
            } else {
              void runApply(false)
            }
          }}
        >
          {destructive ? 'Применить с подтверждением' : 'Применить'}
        </Button>
        <Button variant="outline" disabled={disabled || pending} onClick={() => setRejectOpen(true)}>
          Отклонить
        </Button>
      </div>
      {error ? <ErrorAlert error={error} title="Не удалось выполнить действие" /> : null}

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={`Применить деструктивный черновик #${draftId}?`}
        description="Изменения удалят поля, коллекции или типы полей. Данные могут быть потеряны безвозвратно."
        confirmLabel="Подтвердить и применить"
        destructive
        pending={pending}
        onConfirm={() => {
          void runApply(true)
        }}
      >
        {warnings.length > 0 ? (
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {warnings.map((warning, index) => (
              <li key={`${warning.code}-${index}`}>
                {warning.message}
                {typeof warning.records_with_values === 'number'
                  ? ` (записей: ${warning.records_with_values})`
                  : null}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">Предупреждений о потере данных нет.</p>
        )}
      </ConfirmDialog>

      <ConfirmDialog
        open={rejectOpen}
        onOpenChange={setRejectOpen}
        title={`Отклонить черновик #${draftId}?`}
        confirmLabel="Отклонить"
        pending={pending}
        onConfirm={() => {
          void runReject()
        }}
      >
        <div className="grid gap-1.5">
          <Label htmlFor="reject-reason">Причина (необязательно)</Label>
          <Textarea
            id="reject-reason"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            placeholder="Например: неверные поля"
          />
        </div>
        {error ? <p className="text-sm text-destructive">{errorMessage(error)}</p> : null}
      </ConfirmDialog>
    </div>
  )
}
