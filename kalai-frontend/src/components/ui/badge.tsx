import * as React from 'react'
import { cn } from '../../lib/utils'

export function Badge({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn('ui-badge inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium', className)}
      {...props}
    />
  )
}
