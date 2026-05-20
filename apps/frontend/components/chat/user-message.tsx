'use client'

import { motion } from 'framer-motion'

interface Props {
  text: string
  ts: number
}

export function UserMessage({ text, ts }: Props) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      className="flex justify-end"
    >
      <div className="max-w-[80%] border-r-2 border-foreground bg-paper-soft px-4 py-2.5">
        <div className="eyebrow mb-1 text-right">
          You · {new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
        </div>
        <p className="font-serif text-base italic leading-relaxed">{text}</p>
      </div>
    </motion.div>
  )
}
