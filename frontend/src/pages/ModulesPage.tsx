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

export function ModulesPage() {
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
        title="Модули полей"
        description="Каталог модулей FieldModule: манифест, компонент ввода и статус регистрации"
        actions={
          <Button onClick={() => rescan.mutate()} disabled={rescan.isPending}>
            {rescan.isPending ? 'Сканирование…' : 'Пересканировать каталог'}
          </Button>
        }
      />
      {modules.error ? <ErrorAlert error={modules.error} title="Не удалось загрузить модули" /> : null}
      {rescan.error ? <ErrorAlert error={rescan.error} title="Ошибка пересканирования" /> : null}
      {rescan.isSuccess ? (
        <p className="text-sm text-emerald-700">
          Каталог пересканирован: модулей {rescan.data.modules.length}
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
                  <TableHead>Модуль</TableHead>
                  <TableHead>Заголовок</TableHead>
                  <TableHead>Версия</TableHead>
                  <TableHead>Компонент ввода</TableHead>
                  <TableHead>Статус</TableHead>
                  <TableHead>Ошибка</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {modules.data?.modules.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">
                      Модули не найдены
                    </TableCell>
                  </TableRow>
                ) : (
                  modules.data?.modules.map((module) => (
                    <TableRow key={module.name}>
                      <TableCell className="font-mono text-xs">{module.name}</TableCell>
                      <TableCell>{module.title ?? '—'}</TableCell>
                      <TableCell>{module.version ?? '—'}</TableCell>
                      <TableCell className="font-mono text-xs">
                        {module.input_component ?? '—'}
                      </TableCell>
                      <TableCell>
                        <Badge variant={module.status === 'active' ? 'success' : 'destructive'}>
                          {module.status}
                        </Badge>
                      </TableCell>
                      <TableCell className="max-w-[320px] text-xs text-destructive">
                        {module.error ?? '—'}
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
          Ядро {modules.data.core_version} · активных модулей: {modules.data.active.length} ·
          отклонённых: {modules.data.rejected.length}
        </p>
      ) : null}
    </div>
  )
}
