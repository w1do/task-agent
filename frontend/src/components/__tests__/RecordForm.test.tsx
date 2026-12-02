import userEvent from '@testing-library/user-event'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api'
import type { Field } from '@/api'
import { RecordForm } from '@/components/records/RecordForm'

const fields: Field[] = [
  {
    id: 1,
    key: 'title',
    label: 'Название',
    type: 'text',
    required: true,
    config: {},
    order: 0,
    module: { name: 'text', status: 'active', input_component: 'TextField' },
  },
]

describe('RecordForm', () => {
  it('shows a 422 field error next to the input', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn().mockRejectedValue(
      new ApiError(422, 'VALIDATION_ERROR', 'Запись не прошла валидацию', {
        fields: { title: 'обязательное поле' },
      }),
    )

    render(<RecordForm fields={fields} onSubmit={onSubmit} />)

    await user.type(screen.getByLabelText(/Название/), 'Новая сделка')
    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    expect(await screen.findByText('обязательное поле')).toBeInTheDocument()
    expect(onSubmit).toHaveBeenCalledWith({ title: 'Новая сделка' })
  })
})
