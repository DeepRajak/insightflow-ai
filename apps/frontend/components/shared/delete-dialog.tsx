'use client'

import { Loader2 } from 'lucide-react'
import { action } from '@/components/shared/action'
import { PANEL } from '@/components/shared/field'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

interface Props {
  open: boolean
  onClose: () => void
  onConfirm: () => void
  pending?: boolean
  title?: string
  description?: string
  /** The word on the button. */
  confirm?: string
}

export const DESTRUCTIVE = 'border-destructive bg-destructive text-white hover:border-vermillion-ink hover:bg-vermillion-ink'

export function DeleteDialog({
  open,
  onClose,
  onConfirm,
  pending = false,
  title = 'Delete this?',
  description = 'This cannot be undone.',
  confirm = 'Delete',
}: Props) {
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className={cn(PANEL, 'bg-paper-card sm:max-w-sm')}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-xl">{title}</DialogTitle>
          <DialogDescription className="pt-1 text-base leading-relaxed text-ink-mute">{description}</DialogDescription>
        </DialogHeader>
        <DialogFooter className="flex-row justify-end gap-2 pt-2">
          <button type="button" onClick={onClose} disabled={pending} className={action('secondary')}>
            Cancel
          </button>
          <button type="button" onClick={onConfirm} disabled={pending} className={action('primary', DESTRUCTIVE)}>
            {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
            {confirm}
          </button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
