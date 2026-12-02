import { afterEach, describe, expect, it, vi } from 'vitest'

import { draftsApi } from '@/api'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('draftsApi.apply', () => {
  it('posts confirm_destructive=true to the apply endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ draft: { id: 5 }, result: {} }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await draftsApi.apply(5, true)

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/drafts/5/apply',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ confirm_destructive: true }),
      }),
    )
  })
})
