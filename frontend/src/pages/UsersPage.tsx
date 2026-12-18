import { useCollections, useUsers } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { useT } from '@/i18n'
import { CreateUserForm } from './users/CreateUserForm'
import { UserAccessCard } from './users/UserAccessCard'

export function UsersPage() {
  const t = useT()
  const users = useUsers()
  const collections = useCollections()

  return (
    <div className="space-y-4">
      <PageHeader title={t.admin.users.title} description={t.admin.users.description} />
      <CreateUserForm />
      {users.error ? (
        <ErrorAlert error={users.error} title={t.admin.users.loadUsersError} />
      ) : null}
      {collections.error ? (
        <ErrorAlert error={collections.error} title={t.admin.users.loadSectionsError} />
      ) : null}
      {users.isLoading ? (
        <LoadingBlock />
      ) : (
        <div className="space-y-4">
          {users.data?.items.map((user) => (
            <UserAccessCard
              key={user.id}
              user={user}
              collections={collections.data?.items ?? []}
            />
          ))}
        </div>
      )}
    </div>
  )
}
