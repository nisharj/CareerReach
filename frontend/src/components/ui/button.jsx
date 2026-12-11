import { cn } from '@/lib/utils'

export function Button({ className, children, ...props }) {
  return (
    <button type="button" className={cn('ui-button', className)} {...props}>
      {children}
    </button>
  )
}
