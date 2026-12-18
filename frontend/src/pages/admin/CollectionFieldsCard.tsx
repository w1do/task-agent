import type { Field } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useT } from '@/i18n'

export interface CollectionFieldsCardProps {
  fields: Field[]
  onEdit: (field: Field) => void
  onRemove: (field: Field) => void
}

export function CollectionFieldsCard({ fields, onEdit, onRemove }: CollectionFieldsCardProps) {
  const t = useT()
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t.admin.builder.fieldsTitle}</CardTitle>
        <CardDescription>{t.admin.builder.fieldsDescription}</CardDescription>
      </CardHeader>
      <CardContent className="p-0">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t.admin.builder.tableKey}</TableHead>
              <TableHead>{t.admin.builder.tableLabel}</TableHead>
              <TableHead>{t.admin.builder.tableType}</TableHead>
              <TableHead>{t.admin.builder.tableModuleStatus}</TableHead>
              <TableHead>{t.admin.builder.tableRequired}</TableHead>
              <TableHead>{t.admin.builder.tableOrder}</TableHead>
              <TableHead>{t.common.actions}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {fields.length === 0 ? (
              <TableRow>
                <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                  {t.admin.builder.emptyFields}
                </TableCell>
              </TableRow>
            ) : (
              fields.map((field) => (
                <TableRow key={field.id}>
                  <TableCell className="font-mono text-xs">{field.key}</TableCell>
                  <TableCell>{field.label}</TableCell>
                  <TableCell className="text-xs">
                    {field.type}
                    <span className="text-muted-foreground">
                      {field.module?.input_component ? ` → ${field.module.input_component}` : ''}
                    </span>
                  </TableCell>
                  <TableCell>
                    <Badge
                      variant={
                        field.module?.status === 'active'
                          ? 'success'
                          : field.module?.status === 'missing'
                            ? 'destructive'
                            : 'warning'
                      }
                    >
                      {field.module?.status ?? 'missing'}
                    </Badge>
                  </TableCell>
                  <TableCell>{field.required ? t.common.yes : t.common.no}</TableCell>
                  <TableCell>{field.order}</TableCell>
                  <TableCell className="text-right">
                    <Button variant="ghost" size="sm" onClick={() => onEdit(field)}>
                      {t.common.edit}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive"
                      onClick={() => onRemove(field)}
                    >
                      {t.common.delete}
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            )}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
