import type { Metadata } from 'next'

import { Assistants } from './assistants'

export const metadata: Metadata = { title: 'Claude and MCP' }

export default function AssistantsPage() {
  return <Assistants />
}
