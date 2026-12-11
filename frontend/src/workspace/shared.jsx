import { Button } from '@/components/ui/button'

export function PageHeading({ title, description }) {
  return <div className="page-heading"><h1>{title}</h1><p>{description}</p></div>
}

export function WorkspaceQuery({ query, name, children }) {
  if (query.isPending) return <p role="status">Loading {name}…</p>
  if (query.isError) {
    return (
      <div className="workspace-stack">
        <ActionMessage error={query.error} />
        <div><Button onClick={() => query.refetch()}>Retry</Button></div>
      </div>
    )
  }
  return children(query.data)
}

export function ActionMessage({ error, notice }) {
  if (error) return <p className="inline-error" role="alert">{error.message}</p>
  if (notice) return <p className="workspace-notice" role="status">{notice}</p>
  return null
}
