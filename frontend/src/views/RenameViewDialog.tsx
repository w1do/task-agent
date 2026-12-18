import { useState } from 'react'

import type { View } from '@/api'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useT } from '@/i18n'

export interface RenameViewDialogProps {
  view: View | null
  pending?: boolean
  onClose: () => void
  onSubmit: (name: string) => void
}

export function RenameViewDialog({ view, pending = false, onClose, onSubmit }: RenameViewDialogProps) {
  const t = useT()
  const [name, setName] = useState(view?.name ?? '')

  return (
    <Dialog
      open={view !== null}
      onOpenChange={(open) => {
        if (!open) {
          onClose()
        }
      }}
      title={t.views.renameTitle}
      footer={
        <>
          <Button variant="outline" onClick={onClose} disabled={pending}>
            {t.common.cancel}
          </Button>
          <Button
            onClick={() => onSubmit(name.trim())}
            disabled={pending || name.trim() === ''}
          >
            {pending ? t.common.saving : t.common.save}
          </Button>
        </>
      }
    >
      <div className="grid gap-1.5">
        <Label htmlFor="rename-view-name">{t.views.renameLabel}</Label>
        <Input
          id="rename-view-name"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </div>
    </Dialog>
  )
}
