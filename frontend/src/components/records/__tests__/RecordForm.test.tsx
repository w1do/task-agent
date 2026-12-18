import userEvent from '@testing-library/user-event'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api'
import type { Field } from '@/api'
import { RecordForm } from '@/components/records/RecordForm'

afterEach(() => {
  cleanup()
})

const fields: Field[] = [
  {
    id: 1,
    key: 'title',
    label: 'Название',
    type: 'text',
    required: true,
    config: {},
    ui_schema: { widget: 'text', props: {} },
    order: 0,
  },
  {
    id: 2,
    key: 'description',
    label: 'Описание',
    type: 'text',
    required: false,
    config: {},
    ui_schema: { widget: 'textarea', props: {} },
    order: 1,
  },
  {
    id: 3,
    key: 'phone',
    label: 'Телефон',
    type: 'phone',
    required: false,
    config: {},
    ui_schema: { widget: 'phone', props: {} },
    order: 2,
  },
  {
    id: 4,
    key: 'owner',
    label: 'Владелец',
    type: 'lookup',
    required: false,
    config: {},
    ui_schema: { widget: 'readonly', props: {} },
    order: 3,
  },
  {
    id: 5,
    key: 'code',
    label: 'Код',
    type: 'text',
    required: false,
    config: { computed: 'title' },
    ui_schema: { widget: 'text', props: {} },
    order: 4,
  },
]

describe('RecordForm partial PATCH', () => {
  it('sends only filled fields on create and skips empty strings and readonly fields', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn().mockResolvedValue(undefined)

    render(<RecordForm fields={fields} submitLabel="Создать" onSubmit={onSubmit} />)

    await user.type(screen.getByLabelText(/Название/), 'Новая сделка')
    expect(screen.getByLabelText(/Владелец/)).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Создать' }))

    expect(onSubmit).toHaveBeenCalledWith({ title: 'Новая сделка' })
  })

  it('sends only changed fields on edit and clears a field with null', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn().mockResolvedValue(undefined)
    const initial = {
      title: 'Старая сделка',
      description: 'Подробности',
      phone: '+79990000000',
      owner: 'Иван',
      code: 'OLD',
    }

    render(
      <RecordForm fields={fields} initial={initial} onSubmit={onSubmit} />,
    )

    const title = screen.getByLabelText(/Название/)
    await user.clear(title)
    await user.type(title, 'Новая сделка')
    await user.clear(screen.getByLabelText(/Описание/))
    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    expect(onSubmit).toHaveBeenCalledWith({
      title: 'Новая сделка',
      description: null,
    })
  })

  it('shows server field errors from 422 details next to inputs', async () => {
    const user = userEvent.setup()
    const onSubmit = vi.fn().mockRejectedValue(
      new ApiError(422, 'VALIDATION_ERROR', 'Запись не прошла валидацию', {
        fields: { description: 'слишком длинное описание' },
      }),
    )

    render(
      <RecordForm
        fields={fields}
        initial={{ title: 'Сделка', description: 'Текст' }}
        onSubmit={onSubmit}
      />,
    )

    const description = screen.getByLabelText(/Описание/)
    await user.clear(description)
    await user.type(description, 'Другой текст')
    await user.click(screen.getByRole('button', { name: 'Сохранить' }))

    expect(await screen.findByText('слишком длинное описание')).toBeInTheDocument()
    expect(onSubmit).toHaveBeenCalledWith({ description: 'Другой текст' })
  })
})
