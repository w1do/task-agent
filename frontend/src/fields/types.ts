import type { ComponentType } from 'react'

import type { Field } from '@/api/types'

export interface FieldInputProps {
  field: Field
  value: unknown
  onChange: (value: unknown) => void
  error?: string
  disabled?: boolean
  id?: string
}

export type FieldComponent = ComponentType<FieldInputProps>
