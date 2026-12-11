import { cn } from '@/lib/utils'

export function Card({ className, children, ...props }) {
  return (
    <section className={cn('ui-card', className)} {...props}>
      {children}
    </section>
  )
}
