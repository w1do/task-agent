import { useMutation, useQueryClient } from '@tanstack/react-query'

import { modulesApi } from '@/api'
import { useModules } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useT } from '@/i18n'

export function ModulesPage() {
  const t = useT()
  const queryClient = useQueryClient()
  const modules = useModules()
  const rescan = useMutation({
    mutationFn: modulesApi.rescan,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['modules'] })
    },
  })

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.admin.modules.title}
        description={t.admin.modules.description}
        actions={
          <Button onClick={() => rescan.mutate()} disabled={rescan.isPending}>
            {rescan.isPending ? t.admin.modules.rescanning : t.admin.modules.rescan}
          </Button>
        }
      />
      {modules.error ? (
        <ErrorAlert error={modules.error} title={t.admin.modules.loadError} />
      ) : null}
      {rescan.error ? <ErrorAlert error={rescan.error} title={t.admin.modules.rescanError} /> : null}
      {rescan.isSuccess ? (
        <p className="text-sm text-primary" role="status">
          {t.admin.modules.rescanned(rescan.data.modules.length)}
        </p>
      ) : null}

      {modules.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t.admin.modules.module}</TableHead>
                  <TableHead>{t.admin.modules.titleColumn}</TableHead>
                  <TableHead>{t.admin.modules.version}</TableHead>
                  <TableHead>{t.admin.modules.inputComponent}</TableHead>
                  <TableHead>{t.admin.modules.status}</TableHead>
                  <TableHead>{t.admin.modules.error}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {modules.data?.modules.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">
                      {t.admin.modules.notFound}
                    </TableCell>
                  </TableRow>
                ) : (
                  modules.data?.modules.map((module) => (
                    <TableRow key={module.name}>
                      <TableCell className="font-mono text-xs">{module.name}</TableCell>
                      <TableCell>{module.title ?? t.common.none}</TableCell>
                      <TableCell>{module.version ?? t.common.none}</TableCell>
                      <TableCell className="font-mono text-xs">
                        {module.input_component ?? t.common.none}
                      </TableCell>
                      <TableCell>
                        <Badge variant={module.status === 'active' ? 'success' : 'destructive'}>
                          {module.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="max-w-[320px] text-xs text-destructive">
                        {module.error ?? t.common.none}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      {modules.data ? (
        <p className="text-xs text-muted-foreground">
          {t.admin.modules.footer(
            modules.data.core_version,
            modules.data.active.length,
            modules.data.rejected.length,
          )}
        </p>
      ) : null}
    </div>
  )
}
