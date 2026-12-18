import type { Field } from '@/api/types'
import { Label } from '@/components/ui/label'
import { useT } from '@/i18n'
import { cn } from '@/lib/utils'
import { resolveFieldComponent } from './registry'
import type { FieldInputProps } from './types'

export interface FieldInputViewProps extends FieldInputProps {
  field: Field
}

export function FieldInput({ field, value, onChange, error, disabled }: FieldInputViewProps) {
  const t = useT()
  const resolved = resolveFieldComponent(field)
  const inputId = `field-${field.key}`
  const errorId = `${inputId}-error`
  const Component = resolved.Component

  return (
    <div className="grid gap-1.5">
      <Label htmlFor={inputId}>
        {field.label}
        {field.required ? (
          <span className="ml-0.5 text-destructive">{t.fields.requiredMark}</span>
        ) : null}
      </Label>
      <Component
        field={field}
        value={value}
        onChange={onChange}
        disabled={disabled}
        id={inputId}
        error={error}
      />
      {!resolved.known ? (
        <p role="status" className="text-xs text-amber-300">
          {t.fields.unknownWidget(resolved.requested ?? t.common.none)}
        </p>
      ) : null}
      {field.module?.error && field.module.status !== 'active' ? (
        <p className="text-xs text-amber-300">
          {t.fields.moduleUnavailable(field.module.name, field.module.error)}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className={cn('text-xs font-medium text-destructive')}>
          {error}
        </p>
      ) : null}
    </div>
  )
}
