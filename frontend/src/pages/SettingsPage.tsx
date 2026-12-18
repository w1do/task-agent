import { useState } from 'react'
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
import { Select } from '@/components/ui/select'
import { useI18n } from '@/i18n'
import type { Locale } from '@/i18n/locale'

export function SettingsPage() {
  const { t, locale, setLocale } = useI18n()
  const queryClient = useQueryClient()
  const settings = useSettings()
  const [autoModeOverride, setAutoModeOverride] = useState<boolean | null>(null)
  const autoMode = autoModeOverride ?? settings.data?.auto_mode ?? false

  const update = useMutation({
    mutationFn: (value: boolean) => settingsApi.update(value),
    onSuccess: (data) => {
      setAutoModeOverride(null)
      queryClient.setQueryData(['settings'], data)
      return queryClient.invalidateQueries({ queryKey: ['settings'] })
    },
  })

  return (
    <div className="space-y-4">
      <PageHeader title={t.admin.settings.title} description={t.admin.settings.description} />
      {settings.error ? (
        <ErrorAlert error={settings.error} title={t.admin.settings.loadError} />
      ) : null}
      {settings.isLoading ? (
        <LoadingBlock />
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>{t.admin.settings.autoTitle}</CardTitle>
              <CardDescription>{t.admin.settings.autoDescription}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex items-center gap-2">
                <Checkbox
                  id="auto-mode"
                  checked={autoMode}
                  onChange={(event) => setAutoModeOverride(event.target.checked)}
                />
                <Label htmlFor="auto-mode">{t.admin.settings.autoLabel}</Label>
              </div>
              <Button
                onClick={() => update.mutate(autoMode)}
                disabled={update.isPending || autoMode === settings.data?.auto_mode}
              >
                {update.isPending ? t.admin.settings.saving : t.admin.settings.save}
              </Button>
              {update.error ? (
                <ErrorAlert error={update.error} title={t.admin.settings.saveError} />
              ) : null}
              {update.isSuccess ? (
                <p className="text-sm text-primary" role="status">
                  {t.admin.settings.saved}
                </p>
              ) : null}
              {settings.data ? (
                <p className="text-xs text-muted-foreground">
                  {t.admin.settings.versionFooter(
                    settings.data.core_version,
                    settings.data.api_version,
                  )}
                </p>
              ) : null}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>{t.admin.settings.languageTitle}</CardTitle>
              <CardDescription>{t.admin.settings.languageDescription}</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="grid max-w-xs gap-1.5">
                <Label htmlFor="interface-language">{t.admin.settings.languageLabel}</Label>
                <Select
                  id="interface-language"
                  value={locale}
                  onChange={(event) => setLocale(event.target.value as Locale)}
                >
                  <option value="ru">{t.app.languageRu}</option>
                  <option value="en">{t.app.languageEn}</option>
                </Select>
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  )
}
