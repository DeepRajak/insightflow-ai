'use client'

import { Database, Globe } from 'lucide-react'
import type { ComponentPropsWithRef } from 'react'

import { NeedsAccount } from '@/components/shared/needs-account'
import { useCurrentUser } from '@/hooks/use-current-user'
import { cn } from '@/lib/utils'

import { ApiConnectModal } from './api-connect-modal'
import { DatabaseConnectModal } from './database-connect-modal'
import { Dropzone } from './dropzone'

/** Every way to add data: a file, or a source that is read again when it is due. */
export function ConnectorSelector({ onCreated }: { onCreated: (datasetId: string) => void }) {
  return (
    <div className="grid gap-x-10 gap-y-8 lg:grid-cols-2">
      <div>
        <h3 className="heading-display mb-4 text-2xl">Upload a file</h3>
        <Dropzone onUploaded={onCreated} />
      </div>
      <div>
        <h3 className="heading-display mb-4 text-2xl">Connect a source</h3>
        <Sources onCreated={onCreated} />
      </div>
    </div>
  )
}

/** A button for each kind of source, each with its own dialog. */
export function Sources({ onCreated, className }: { onCreated: (datasetId: string) => void; className?: string }) {
  const { isGuest } = useCurrentUser()
  if (isGuest) return <NeedsAccount to="connect a database or a web address" />
  return (
    <div className={cn('grid gap-3', className)}>
      <DatabaseConnectModal source="postgres" onCreated={onCreated}>
        <Source icon={Database} name="PostgreSQL" note="Or a database that works like it" />
      </DatabaseConnectModal>
      <DatabaseConnectModal source="mysql" onCreated={onCreated}>
        <Source icon={Database} name="MySQL" note="MariaDB works too" />
      </DatabaseConnectModal>
      <ApiConnectModal onCreated={onCreated}>
        <Source icon={Globe} name="Web address" note="JSON or CSV, such as a published Google Sheet" />
      </ApiConnectModal>
      <p className="col-span-full text-sm text-ink-mute">
        A source is read again once a day, the next time the site is in use. You can change that afterwards.
      </p>
    </div>
  )
}

/** Opens a dialog, so it passes on whatever the dialog's trigger gives it. */
function Source({ icon: Icon, name, note, ...button }: { icon: typeof Database; name: string; note: string } & ComponentPropsWithRef<'button'>) {
  return (
    <button
      type="button"
      {...button}
      className="flex items-center gap-4 border border-ink/30 bg-paper-card px-4 py-3 text-left transition-shadow hover:border-ink hover:shadow-[4px_4px_0_#0A0A0A] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
    >
      <Icon className="h-5 w-5 shrink-0" aria-hidden />
      <span>
        <span className="block font-semibold">{name}</span>
        <span className="block text-sm text-ink-mute">{note}</span>
      </span>
    </button>
  )
}
