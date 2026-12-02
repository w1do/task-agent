import { useMemo, useState, type FormEvent } from 'react'

import type { Field } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Button } from '@/components/ui/button'
import { FieldInput } from '@/fields'
import { isApiError, errorMessage } from '@/lib/errors'

export interface RecordFormProps {
  fields: Field[]
  initial?: Record<string, unknown>
  submitLabel?: string
  pending?: boolean
  onSubmit: (values: Record<string, unknown>) => Promise<void> | void
  onCancel?: () => void
}

function initialValues(fields: Field[], initial?: Record<string, unknown>): Record<string, unknown> {
  const values: Record<string, unknown> = {}
  for (const field of fields) {
    const value = initial?.[field.key]
    values[field.key] = value === undefined || value === null ? '' : value
  }
  return values
}

/**
 * Record form rendered from collection fields. Each control comes from the field
 * module registry; 422 `details.fields` errors are shown next to their inputs.
 */
export function RecordForm({
  fields,
  initial,
  submitLabel = 'Сохранить',
  pending = false,
  onSubmit,
  onCancel,
}: RecordFormProps) {
  const orderedFields = useMemo(
    () => [...fields].sort((a, b) => a.order - b.order),
    [fields],
  )
  const [values, setValues] = useState<Record<string, unknown>>(() =>
    initialValues(orderedFields, initial),
  )
  const [submitError, setSubmitError] = useState<unknown>(null)
  const [submitting, setSubmitting] = useState(false)

  const fieldErrors = isApiError(submitError) ? submitError.fieldErrors : {}
  const hasFieldErrors = Object.keys(fieldErrors).length > 0

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setSubmitError(null)
    setSubmitting(true)
    try {
      const payload: Record<string, unknown> = {}
      for (const field of orderedFields) {
        payload[field.key] = values[field.key] ?? ''
      }
      await onSubmit(payload)
    } catch (error) {
      setSubmitError(error)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form className="grid gap-4" onSubmit={handleSubmit} noValidate>
      {orderedFields.length === 0 ? (
        <p className="text-sm text-muted-foreground">В коллекции ещё нет полей.</p>
      ) : null}
      <div className="grid gap-4">
        {orderedFields.map((field) => (
          <FieldInput
            key={field.key}
            field={field}
            value={values[field.key]}
            error={fieldErrors[field.key]}
            disabled={pending || submitting}
            onChange={(next) => {
              setValues((current) => ({ ...current, [field.key]: next }))
            }}
          />
        ))}
      </div>
      {submitError && !hasFieldErrors ? <ErrorAlert error={submitError} title="Запись не сохранена" /> : null}
      {submitError && hasFieldErrors ? (
        <p className="text-sm text-destructive">{errorMessage(submitError)}</p>
      ) : null}
      <div className="flex justify-end gap-2">
        {onCancel ? (
          <Button variant="outline" onClick={onCancel} disabled={pending || submitting}>
            Отмена
          </Button>
        ) : null}
        <Button type="submit" disabled={pending || submitting}>
          {submitting ? 'Сохранение…' : submitLabel}
        </Button>
      </div>
    </form>
  )
}
