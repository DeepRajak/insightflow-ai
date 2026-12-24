'use client'

import * as Menu from '@radix-ui/react-dropdown-menu'
import { ArrowDown, ArrowUp, Check, MoreHorizontal, Trash2 } from 'lucide-react'
import type { ReactNode } from 'react'

import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup,
  DropdownMenuSeparator, DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { SIZES, type WidgetSize } from './types'

const WIDTHS: Record<WidgetSize, string> = {
  3: 'A quarter of the row',
  4: 'A third',
  6: 'Half',
  8: 'Two thirds',
  12: 'The full row',
}

const ROW = 'min-h-10 rounded-none'

export function MenuRow({ onSelect, disabled, children }: { onSelect: () => void; disabled?: boolean; children: ReactNode }) {
  return <DropdownMenuItem onSelect={onSelect} disabled={disabled} className={ROW}>{children}</DropdownMenuItem>
}

/** Everything that can be done to a widget, by mouse, touch or keyboard. */
export function WidgetMenu({
  id,
  name,
  size,
  first,
  last,
  keepFocus = false,
  children,
  onOpen,
  onMove,
  onResize,
  onRemove,
}: {
  /** Marks the button, so the focus can be sent back to it. Not its own id: the menu is labelled by that. */
  id: string
  name: string
  size: WidgetSize
  first: boolean
  last: boolean
  /** What was chosen opened something that has the focus now, so it does not come back here. */
  keepFocus?: boolean
  /** What only this kind of widget can do. */
  children?: ReactNode
  onOpen?: () => void
  onMove: (by: -1 | 1) => void
  onResize: (size: WidgetSize) => void
  onRemove: () => void
}) {
  return (
    // Not modal, because a dialog can open from it.
    <DropdownMenu modal={false} onOpenChange={(open) => open && onOpen?.()}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          data-menu-of={id}
          aria-label={`Change ${name}`}
          className="grid h-10 w-10 place-items-center text-ink-mute transition-colors hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink data-[state=open]:bg-ink data-[state=open]:text-paper-card"
        >
          <MoreHorizontal className="h-5 w-5" aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        onCloseAutoFocus={(e) => keepFocus && e.preventDefault()}
        className="w-60 rounded-none border-ink bg-paper-card shadow-[4px_4px_0_#0A0A0A]"
      >
        {children}
        {children && <DropdownMenuSeparator />}
        <MenuRow onSelect={() => onMove(-1)} disabled={first}><ArrowUp aria-hidden /> Move earlier</MenuRow>
        <MenuRow onSelect={() => onMove(1)} disabled={last}><ArrowDown aria-hidden /> Move later</MenuRow>
        <div className="max-sm:hidden">
          <DropdownMenuSeparator />
          <DropdownMenuLabel className="text-sm font-normal text-ink-mute">Width on a computer</DropdownMenuLabel>
          <DropdownMenuRadioGroup value={String(size)} onValueChange={(v) => onResize(Number(v) as WidgetSize)}>
            {SIZES.map((s) => (
              <Menu.RadioItem
                key={s}
                value={String(s)}
                className="flex min-h-10 cursor-pointer select-none items-center gap-2 px-2 text-sm outline-none focus:bg-secondary"
              >
                <span className="grid h-4 w-4 place-items-center"><Menu.ItemIndicator><Check className="h-4 w-4" aria-hidden /></Menu.ItemIndicator></span>
                {WIDTHS[s]}
              </Menu.RadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </div>
        <DropdownMenuSeparator />
        <MenuRow onSelect={onRemove}><Trash2 aria-hidden /> Remove</MenuRow>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
