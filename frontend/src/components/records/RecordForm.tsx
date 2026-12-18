import { useMemo, useState, type FormEvent } from 'react'

import type { Field } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Button } from '@/components/ui/button'
import { FieldInput } from '@/fields'
import { useI18n } from '@/i18n'
import { errorMessage, isApiError } from '@/lib/errors'
import { buildRecordPayload, initialInputValue, isReadonlyField } from './recordPayload'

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
    values[field.key] = initialInputValue(field, initial?.[field.key])
  }
  return values
}

export function RecordForm({
  fields,
  initial,
  submitLabel,
  pending = false,
  onSubmit,
  onCancel,
}: RecordFormProps) {
  const { t, locale } = useI18n()
  const orderedFields = useMemo(() => [...fields].sort((a, b) => a.order - b.order), [fields])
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
      const payload = buildRecordPayload(orderedFields, values, initial)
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
        <p className="text-sm text-muted-foreground">{t.fields.emptyCollection}</p>
      ) : null}
      <div className="grid gap-4">
        {orderedFields.map((field) => {
          const readonly = isReadonlyField(field)
          return (
            <FieldInput
              key={field.key}
              field={field}
              value={values[field.key]}
              error={fieldErrors[field.key]}
              disabled={readonly || pending || submitting}
              onChange={(next) => {
                setValues((current) => ({ ...current, [field.key]: next }))
              }}
            />
          )
        })}
      </div>
      {submitError && !hasFieldErrors ? (
        <ErrorAlert error={submitError} title={t.records.formErrorTitle} />
      ) : null}
      {submitError && hasFieldErrors ? (
        <p className="text-sm text-destructive">{errorMessage(submitError, locale)}</p>
      ) : null}
      <div className="flex justify-end gap-2">
        {onCancel ? (
          <Button variant="outline" onClick={onCancel} disabled={pending || submitting}>
            {t.common.cancel}
          </Button>
        ) : null}
        <Button type="submit" disabled={pending || submitting}>
          {submitting ? t.common.saving : (submitLabel ?? t.common.save)}
        </Button>
      </div>
    </form>
  )
}
