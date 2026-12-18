import type { FormEvent } from 'react'

import type { ModuleInfo } from '@/api'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useT } from '@/i18n'
import type { FieldFormState } from './fieldFormModel'

export interface FieldFormProps {
  form: FieldFormState
  setForm: (form: FieldFormState) => void
  modules: ModuleInfo[]
  lockKey: boolean
  error: string | null
  pending: boolean
  submitLabel: string
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
  onCancel: () => void
}

export function FieldForm({
  form,
  setForm,
  modules,
  lockKey,
  error,
  pending,
  submitLabel,
  onSubmit,
  onCancel,
}: FieldFormProps) {
  const t = useT()
  return (
    <form className="grid gap-3" onSubmit={onSubmit}>
      <div className="grid gap-1.5">
        <Label htmlFor="field-key">{t.admin.builder.fieldKey}</Label>
        <Input
          id="field-key"
          required
          readOnly={lockKey}
          pattern="[a-z][a-z0-9_]*"
          value={form.key}
          onChange={(event) => setForm({ ...form, key: event.target.value })}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-label">{t.admin.builder.fieldLabel}</Label>
        <Input
          id="field-label"
          required
          value={form.label}
          onChange={(event) => setForm({ ...form, label: event.target.value })}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-type">{t.admin.builder.fieldType}</Label>
        <select
          id="field-type"
          required
          className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
          value={form.type}
          onChange={(event) => setForm({ ...form, type: event.target.value })}
        >
          {modules.map((module) => (
            <option key={module.name} value={module.name}>
              {module.title ?? module.name} ({module.name})
            </option>
          ))}
        </select>
        <p className="text-xs text-muted-foreground">{t.admin.builder.fieldTypeHint}</p>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-order">{t.admin.builder.fieldOrder}</Label>
        <Input
          id="field-order"
          type="number"
          value={form.order}
          onChange={(event) => setForm({ ...form, order: event.target.value })}
        />
      </div>
      <div className="flex items-center gap-2">
        <Checkbox
          id="field-required"
          checked={form.required}
          onChange={(event) => setForm({ ...form, required: event.target.checked })}
        />
        <Label htmlFor="field-required">{t.admin.builder.fieldRequired}</Label>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-config">{t.admin.builder.fieldConfig}</Label>
        <Textarea
          id="field-config"
          className="min-h-[120px] font-mono text-xs"
          value={form.config}
          onChange={(event) => setForm({ ...form, config: event.target.value })}
        />
      </div>
      {error ? <p className="text-sm text-destructive">{error}</p> : null}
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onCancel} disabled={pending}>
          {t.common.cancel}
        </Button>
        <Button type="submit" disabled={pending}>
          {pending ? t.admin.builder.creating : submitLabel}
        </Button>
      </div>
    </form>
  )
}
