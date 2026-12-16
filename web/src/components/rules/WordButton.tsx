import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

/** One clickable word of a rule: a real button with a visible dotted underline and focus ring. */
export function WordButton({ className, type = 'button', ...props }: ComponentProps<'button'>) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex min-h-8 items-center max-sm:min-h-10 rounded-md px-1.5 text-sm font-medium underline decoration-dotted underline-offset-4 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-expanded:bg-muted',
        className,
      )}
      {...props}
    />
  )
}
