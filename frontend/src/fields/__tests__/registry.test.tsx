import { screen } from '@testing-library/react'
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { Field } from '@/api'
import { FieldInput } from '@/fields/FieldInput'
import { resolveFieldComponent } from '@/fields/registry'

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
})
