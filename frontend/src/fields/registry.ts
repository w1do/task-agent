import type { Field, FieldModuleInfo } from '@/api/types'
import type { FieldComponent } from './types'
import { CheckboxField } from './components/CheckboxField'
import { ColorField } from './components/ColorField'
import { DateField } from './components/DateField'
import { DateTimeField } from './components/DateTimeField'
import { EmailField } from './components/EmailField'
import { JsonField } from './components/JsonField'
import { MoneyField } from './components/MoneyField'
import { MultiSelectField } from './components/MultiSelectField'
import { NumberField } from './components/NumberField'
import { PhoneField } from './components/PhoneField'
import { ReadonlyField } from './components/ReadonlyField'
import { RefField } from './components/RefField'
import { RefManyField } from './components/RefManyField'
import { RequisitesField } from './components/RequisitesField'
import { SelectField } from './components/SelectField'
import { StatusSelect } from './components/StatusSelect'
import { StatusWidget } from './components/StatusWidget'
import { TextareaField } from './components/TextareaField'
import { TextField } from './components/TextField'
import { UrlField } from './components/UrlField'

const widgets = new Map<string, FieldComponent>()

export function registerWidget(name: string, component: FieldComponent): void {
  widgets.set(name, component)
}

export const WIDGET_NAMES = [
  'text',
  'textarea',
  'number',
  'money',
  'date',
  'datetime',
  'select',
  'multiselect',
  'checkbox',
  'phone',
  'email',
  'url',
  'status',
  'ref',
  'ref_many',
  'readonly',
  'color',
  'json',
] as const

const defaultWidgets: Record<(typeof WIDGET_NAMES)[number], FieldComponent> = {
  text: TextField,
  textarea: TextareaField,
  number: NumberField,
  money: MoneyField,
  date: DateField,
  datetime: DateTimeField,
  select: SelectField,
  multiselect: MultiSelectField,
  checkbox: CheckboxField,
  phone: PhoneField,
  email: EmailField,
  url: UrlField,
  status: StatusWidget,
  ref: RefField,
  ref_many: RefManyField,
  readonly: ReadonlyField,
  color: ColorField,
  json: JsonField,
}

for (const [name, component] of Object.entries(defaultWidgets)) {
  registerWidget(name, component)
}

const legacyRegistry: Record<string, FieldComponent> = {
  TextField,
  NumberField,
  StatusSelect,
  PhoneField,
  RequisitesField,
  text: TextField,
  first_name: TextField,
  last_name: TextField,
  number: NumberField,
  status: StatusSelect,
  phone: PhoneField,
  requisites: RequisitesField,
}

const legacyCanonicalNames: Record<string, string> = {
  TextField: 'TextField',
  NumberField: 'NumberField',
  StatusSelect: 'StatusSelect',
  PhoneField: 'PhoneField',
  RequisitesField: 'RequisitesField',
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
  name: string
  known: boolean
  requested: string | null
}

function componentName(component: FieldComponent, fallback: string): string {
  return component.displayName ?? component.name ?? fallback
}

function resolveWidget(field: {
  ui_schema?: Field['ui_schema']
}): ResolvedFieldComponent | null {
  const widget = field.ui_schema?.widget
  if (typeof widget !== 'string' || widget.length === 0) {
    return null
  }
  const Component = widgets.get(widget)
  if (!Component) {
    return {
      Component: TextField,
      name: 'TextField',
      known: false,
      requested: widget,
    }
  }
  return {
    Component,
    name: componentName(Component, widget),
    known: true,
    requested: widget,
  }
}

function resolveLegacy(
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
    const Component = legacyRegistry[candidate.name]
    if (Component) {
      return {
        Component,
        name: legacyCanonicalNames[candidate.name] ?? candidate.name,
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

export function resolveFieldComponent(
  field: Pick<Field, 'type'> & {
    module?: FieldModuleInfo | null
    ui_schema?: Field['ui_schema']
  },
): ResolvedFieldComponent {
  return resolveWidget(field) ?? resolveLegacy(field)
}
