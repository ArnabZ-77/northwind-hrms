import { Link } from 'react-router'

import { EmptyState, PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Page not found" />
      <EmptyState
        title="There is no page at this address."
        action={
          <Button asChild variant="outline" size="sm">
            <Link to="/">Go to the dashboard</Link>
          </Button>
        }
      />
    </>
  )
}
