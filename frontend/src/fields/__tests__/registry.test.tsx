import { cleanup, screen, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import type { Field } from '@/api'
import { FieldValue } from '@/components/records/FieldValue'
import { FieldInput } from '@/fields/FieldInput'
import { formatMoneyInput, parseMoneyInput } from '@/fields/money'
import {
  WIDGET_NAMES,
  registerWidget,
  resolveFieldComponent,
} from '@/fields/registry'
import type { FieldInputProps } from '@/fields/types'

afterEach(() => {
  cleanup()
})

function makeField(overrides: Partial<Field> = {}): Field {
  return {
    id: 1,
    key: 'title',
    label: 'Название',
    type: 'text',
    required: false,
    config: {},
    order: 0,
    module: {
      name: 'text',
      status: 'active',
      input_component: 'TextField',
      title: 'Текст',
      version: '1.0.0',
    },
    ...overrides,
  }
}

describe('field component registry', () => {
  it('resolves the component declared by manifest.input_component', () => {
    expect(resolveFieldComponent(makeField()).name).toBe('TextField')
    expect(
      resolveFieldComponent(
        makeField({
          type: 'status',
          module: { name: 'status', status: 'active', input_component: 'StatusSelect' },
        }),
      ).name,
    ).toBe('StatusSelect')
    expect(
      resolveFieldComponent(
        makeField({
          type: 'requisites',
          module: { name: 'requisites', status: 'active', input_component: 'RequisitesField' },
        }),
      ).name,
    ).toBe('RequisitesField')
  })

  it('falls back to a text input with a warning for an unknown input_component', () => {
    const field = makeField({
      type: 'magic',
      module: { name: 'magic', status: 'active', input_component: 'MagicField' },
    })
    const resolved = resolveFieldComponent(field)
    expect(resolved.known).toBe(false)
    expect(resolved.name).toBe('TextField')

    render(<FieldInput field={field} value="" onChange={() => undefined} />)
    expect(screen.getByRole('status')).toHaveTextContent(
      'Неизвестный компонент ввода «MagicField»',
    )
    expect(screen.getByRole('textbox')).toBeInTheDocument()
  })

  it('uses module-name aliases when the manifest has no input_component', () => {
    expect(
      resolveFieldComponent(makeField({ module: { name: 'first_name', status: 'active' } })).name,
    ).toBe('TextField')
    expect(
      resolveFieldComponent(makeField({ module: { name: 'phone', status: 'active' } })).name,
    ).toBe('PhoneField')
  })

  it('registers and resolves all 18 ui_schema widgets', () => {
    expect(WIDGET_NAMES).toHaveLength(18)
    const components = new Set<string>()
    for (const widget of WIDGET_NAMES) {
      const resolved = resolveFieldComponent(
        makeField({ ui_schema: { widget, props: {} } }),
      )
      expect(resolved.known).toBe(true)
      expect(resolved.requested).toBe(widget)
      components.add(resolved.name)
    }
    expect(components.size).toBe(18)
  })

  it('allows registering an external widget without editing the registry', () => {
    function ExternalWidget({ id }: FieldInputProps) {
      return <input id={id} data-testid="external-widget" />
    }
    registerWidget('external_widget', ExternalWidget)
    const field = makeField({ ui_schema: { widget: 'external_widget', props: {} } })
    const resolved = resolveFieldComponent(field)
    expect(resolved.Component).toBe(ExternalWidget)
    expect(resolved.known).toBe(true)

    render(<FieldInput field={field} value="" onChange={() => undefined} />)
    expect(screen.getByTestId('external-widget')).toBeInTheDocument()
  })

  it('falls back to a text input with a warning for an unknown ui_schema widget', () => {
    const field = makeField({ ui_schema: { widget: 'magic_widget', props: {} } })
    const resolved = resolveFieldComponent(field)
    expect(resolved.known).toBe(false)
    expect(resolved.name).toBe('TextField')
    expect(resolved.requested).toBe('magic_widget')

    render(<FieldInput field={field} value="" onChange={() => undefined} />)
    expect(screen.getByRole('status')).toHaveTextContent(
      'Неизвестный компонент ввода «magic_widget»',
    )
    expect(screen.getByRole('textbox')).toBeInTheDocument()
  })

  it('renders table cells by ui_schema.list_cell', () => {
    const statusField = makeField({
      key: 'status',
      type: 'status',
      ui_schema: {
        widget: 'select',
        props: {
          options: [
            { value: 'won', label: 'Успешно', color: 'green' },
            { value: 'lost', label: 'Отказ', color: 'red' },
          ],
        },
        list_cell: 'status',
      },
    })
    render(<FieldValue field={statusField} value="won" />)
    expect(screen.getByText('Успешно')).toBeInTheDocument()

    const refField = makeField({
      key: 'company',
      type: 'ref',
      ui_schema: { widget: 'ref', props: { target: 'companies' }, list_cell: 'ref' },
    })
    render(
      <FieldValue
        field={refField}
        value={5}
        expanded={{ id: 5, data: { title: 'Альфа' } }}
      />,
    )
    expect(screen.getByText('Альфа')).toBeInTheDocument()
  })

  it('converts money values between minor units and display text', () => {
    expect(formatMoneyInput(199050)).toBe('1990.50')
    expect(parseMoneyInput('1 990,50')).toBe(199050)
    expect(parseMoneyInput('')).toBeNull()
    expect(parseMoneyInput('abc')).toBeNull()
  })
})
