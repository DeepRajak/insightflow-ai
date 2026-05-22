'use client'

import { Loader2 } from 'lucide-react'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

interface Props {
  open: boolean
  onClose: () => void
  onConfirm: () => void
  pending?: boolean
  title?: string
  description?: string
}

export function DeleteDialog({
  open,
  onClose,
  onConfirm,
  pending = false,
  title = 'Confirm deletion',
  description = 'This action cannot be undone.',
}: Props) {
  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="rounded-none border-foreground bg-paper-card shadow-[8px_8px_0_#0a0a0a] sm:max-w-sm">
        <DialogHeader>
          <DialogTitle
            className="font-serif text-xl font-light italic leading-tight tracking-tightest"
            style={{ fontVariationSettings: '"opsz" 144' }}
          >
            {title}
          </DialogTitle>
          <DialogDescription className="font-serif text-sm italic text-muted-foreground">
            {description}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter className="flex-row justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={onClose}
            disabled={pending}
            className="border border-foreground/20 px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] transition-colors hover:bg-paper-soft disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={pending}
            className="inline-flex items-center gap-2 border border-destructive bg-destructive px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] text-white transition-colors hover:bg-destructive/90 disabled:opacity-50"
          >
            {pending && <Loader2 className="h-3 w-3 animate-spin" />}
            Delete
          </button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
