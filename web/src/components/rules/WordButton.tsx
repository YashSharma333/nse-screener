import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

/** One clickable word of a rule: compact spacing so function calls read cleanly without gaps. */
export function WordButton({ className, type = 'button', ...props }: ComponentProps<'button'>) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex min-h-8 items-center rounded-md px-1 text-sm font-medium underline decoration-dotted underline-offset-4 outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 aria-expanded:bg-muted max-sm:min-h-10',
        className,
      )}
      {...props}
    />
  )
}
