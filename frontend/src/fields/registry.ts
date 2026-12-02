import type { Field, FieldModuleInfo } from '@/api/types'
import type { FieldComponent } from './types'
import { NumberField } from './components/NumberField'
import { PhoneField } from './components/PhoneField'
import { RequisitesField } from './components/RequisitesField'
import { StatusSelect } from './components/StatusSelect'
import { TextField } from './components/TextField'

/**
 * Registry of input components keyed by the manifest `input_component` name.
 * Module names are registered as aliases so a manifest without `input_component`
 * still resolves to the right control.
 */
export const fieldRegistry: Record<string, FieldComponent> = {
  TextField,
  NumberField,
  StatusSelect,
  PhoneField,
  RequisitesField,
  // module-name aliases
  text: TextField,
  first_name: TextField,
  last_name: TextField,
  number: NumberField,
  status: StatusSelect,
  phone: PhoneField,
  requisites: RequisitesField,
}

/** Canonical component names for module-name aliases. */
const canonicalNames: Record<string, string> = {
  text: 'TextField',
  first_name: 'TextField',
  last_name: 'TextField',
  number: 'NumberField',
  status: 'StatusSelect',
  phone: 'PhoneField',
  requisites: 'RequisitesField',
}

export interface ResolvedFieldComponent {
  Component: FieldComponent
  /** Registry key that matched, or the requested component name when falling back. */
  name: string
  /** False when no registered component matched and `TextField` is used instead. */
  known: boolean
  /** Human-readable manifest component name for the fallback warning. */
  requested: string | null
}

export function resolveFieldComponent(
  field: Pick<Field, 'type'> & { module?: FieldModuleInfo | null },
): ResolvedFieldComponent {
  const candidates: Array<{ name: string; requested: string | null }> = []
  const inputComponent = field.module?.input_component
  if (typeof inputComponent === 'string' && inputComponent.length > 0) {
    candidates.push({ name: inputComponent, requested: inputComponent })
  }
  if (field.module?.name) {
    candidates.push({ name: field.module.name, requested: inputComponent ?? field.module.name })
  }
  candidates.push({ name: field.type, requested: inputComponent ?? field.type })

  for (const candidate of candidates) {
    const Component = fieldRegistry[candidate.name]
    if (Component) {
      return {
        Component,
        name: canonicalNames[candidate.name] ?? candidate.name,
        known: true,
        requested: candidate.requested,
      }
    }
  }

  return {
    Component: TextField,
    name: 'TextField',
    known: false,
    requested: inputComponent ?? field.module?.name ?? field.type,
  }
}
