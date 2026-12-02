import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { settingsApi } from '@/api'
import { useSettings } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'

export function SettingsPage() {
  const queryClient = useQueryClient()
  const settings = useSettings()
  const [autoMode, setAutoMode] = useState(false)

  useEffect(() => {
    if (settings.data) {
      setAutoMode(settings.data.auto_mode)
    }
  }, [settings.data])

  const update = useMutation({
    mutationFn: (value: boolean) => settingsApi.update(value),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['settings'] })
    },
  })

  return (
    <div className="space-y-4">
      <PageHeader title="Настройки" description="Параметры ядра и режим применения черновиков" />
      {settings.error ? <ErrorAlert error={settings.error} title="Не удалось загрузить настройки" /> : null}
      {settings.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Авторежим</CardTitle>
            <CardDescription>
              При включённом авторежиме аддитивные черновики применяются без подтверждения.
              Деструктивные изменения всегда требуют явного подтверждения.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="flex items-center gap-2">
              <Checkbox
                id="auto-mode"
                checked={autoMode}
                onChange={(event) => setAutoMode(event.target.checked)}
              />
              <Label htmlFor="auto-mode">Применять аддитивные изменения автоматически</Label>
            </div>
            <Button
              onClick={() => update.mutate(autoMode)}
              disabled={update.isPending || autoMode === settings.data?.auto_mode}
            >
              {update.isPending ? 'Сохранение…' : 'Сохранить'}
            </Button>
            {update.error ? <ErrorAlert error={update.error} title="Не удалось сохранить" /> : null}
            {update.isSuccess ? <p className="text-sm text-emerald-700">Настройки сохранены</p> : null}
            {settings.data ? (
              <p className="text-xs text-muted-foreground">
                Ядро {settings.data.core_version} · API {settings.data.api_version}
              </p>
            ) : null}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
