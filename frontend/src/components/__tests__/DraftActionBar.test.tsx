import userEvent from '@testing-library/user-event'
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { DraftActionBar } from '@/components/DraftActionBar'

describe('DraftActionBar', () => {
  it('asks for confirmation and sends confirm_destructive for destructive drafts', async () => {
    const user = userEvent.setup()
    const apply = vi.fn().mockResolvedValue(undefined)
    const reject = vi.fn().mockResolvedValue(undefined)

    render(
      <DraftActionBar
        draftId={7}
        classification="destructive"
        warnings={[
          {
            code: 'FIELD_DATA_LOSS',
            message: 'Поле «phone» будет удалено',
            records_with_values: 3,
          },
        ]}
        apply={apply}
        reject={reject}
      />,
    )

    await user.click(screen.getByRole('button', { name: 'Применить с подтверждением' }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText(/Поле «phone» будет удалено/)).toBeInTheDocument()
    expect(apply).not.toHaveBeenCalled()

    await user.click(screen.getByRole('button', { name: 'Подтвердить и применить' }))
    await waitFor(() => expect(apply).toHaveBeenCalledWith(true))
  })

  it('applies additive drafts without a confirmation dialog', async () => {
    const user = userEvent.setup()
    const apply = vi.fn().mockResolvedValue(undefined)

    render(
      <DraftActionBar
        draftId={8}
        classification="additive"
        warnings={[]}
        apply={apply}
        reject={vi.fn()}
      />,
    )

    await user.click(screen.getByRole('button', { name: 'Применить' }))
    await waitFor(() => expect(apply).toHaveBeenCalledWith(false))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
