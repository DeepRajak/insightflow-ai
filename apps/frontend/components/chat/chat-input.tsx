'use client'

import { useState, type FormEvent } from 'react'
import { ArrowRight, Loader2 } from 'lucide-react'

interface Props {
  onSubmit: (text: string) => void
  disabled?: boolean
  placeholder?: string
}

export function ChatInput({ onSubmit, disabled, placeholder = 'Ask a question of your data…' }: Props) {
  const [text, setText] = useState('')

  function submit(e: FormEvent) {
    e.preventDefault()
    const t = text.trim()
    if (!t || disabled) return
    onSubmit(t)
    setText('')
  }

  return (
    <form
      onSubmit={submit}
      className="group relative flex items-center gap-3 border border-foreground/30 bg-paper-card px-4 py-3 transition-all focus-within:border-vermillion focus-within:shadow-[4px_4px_0_#0a0a0a]"
    >
      <span className="hidden font-serif text-xl italic text-vermillion sm:inline" aria-hidden>
        ?
      </span>

      <input
        type="text"
        value={text}
        onChange={(e) => setText(e.target.value)}
        disabled={disabled}
        placeholder={placeholder}
        autoFocus
        autoComplete="off"
        className="flex-1 border-0 bg-transparent text-base placeholder:font-serif placeholder:italic placeholder:text-muted-foreground focus:outline-none focus:ring-0 disabled:opacity-50"
      />

      <button
        type="submit"
        disabled={disabled || !text.trim()}
        className="group inline-flex items-center gap-2 border border-foreground bg-foreground px-4 py-2 font-mono text-[10px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-40"
      >
        {disabled ? (
          <Loader2 className="h-3 w-3 animate-spin" />
        ) : (
          <>
            Ask
            <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
          </>
        )}
      </button>
    </form>
  )
}
