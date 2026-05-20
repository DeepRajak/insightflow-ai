'use client'

import { useState } from 'react'
import { motion } from 'framer-motion'
import { ArrowUpRight, Cloud, Database, FileSpreadsheet, Globe, Lock, Table2 } from 'lucide-react'

import { DatabaseConnectModal } from './database-connect-modal'
import { ApiConnectModal } from './api-connect-modal'
import { Dropzone } from './dropzone'

type ConnectorKind = 'file' | 'postgres' | 'mysql' | 'api' | 'snowflake' | 'bigquery' | 's3' | 'gdrive'

interface ConnectorDef {
  kind: ConnectorKind
  numeral: string
  title: string
  caption: string
  icon: typeof Database
  available: boolean
  plan?: string
}

const CONNECTORS: ConnectorDef[] = [
  {
    kind: 'file',
    numeral: 'I',
    title: 'File upload',
    caption: 'CSV · XLSX · Parquet, up to 100 MB',
    icon: FileSpreadsheet,
    available: true,
  },
  {
    kind: 'postgres',
    numeral: 'II',
    title: 'PostgreSQL',
    caption: 'Connect any Postgres-compatible database',
    icon: Database,
    available: true,
  },
  {
    kind: 'mysql',
    numeral: 'III',
    title: 'MySQL',
    caption: 'MariaDB and MySQL 5.7+',
    icon: Database,
    available: true,
  },
  {
    kind: 'api',
    numeral: 'IV',
    title: 'REST API',
    caption: 'Any JSON endpoint that returns rows',
    icon: Globe,
    available: true,
  },
  {
    kind: 'snowflake',
    numeral: 'V',
    title: 'Snowflake',
    caption: 'Warehouse-grade — coming on Business',
    icon: Table2,
    available: false,
    plan: 'Business',
  },
  {
    kind: 'bigquery',
    numeral: 'VI',
    title: 'BigQuery',
    caption: 'Google Cloud warehouse',
    icon: Cloud,
    available: false,
    plan: 'Business',
  },
]

interface Props {
  onCreated?: (datasetId: string) => void
}

export function ConnectorSelector({ onCreated }: Props) {
  const [openModal, setOpenModal] = useState<'pg' | 'mysql' | 'api' | null>(null)

  function handleSelect(c: ConnectorDef) {
    if (!c.available) return
    if (c.kind === 'postgres') setOpenModal('pg')
    else if (c.kind === 'mysql') setOpenModal('mysql')
    else if (c.kind === 'api') setOpenModal('api')
  }

  return (
    <div className="space-y-8">
      {/* File upload hero zone */}
      <div>
        <Dropzone onUploaded={onCreated} />
      </div>

      {/* Or connect a source */}
      <div className="relative flex items-center gap-3">
        <span className="h-px flex-1 bg-foreground/20" />
        <span className="eyebrow">Or connect a source</span>
        <span className="h-px flex-1 bg-foreground/20" />
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {CONNECTORS.slice(1).map((c, i) => {
          const Icon = c.icon
          const disabled = !c.available
          return (
            <motion.button
              key={c.kind}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.4, delay: i * 0.04 }}
              onClick={() => handleSelect(c)}
              disabled={disabled}
              className={`group relative flex h-full flex-col gap-3 border border-foreground/20 bg-paper-card p-5 text-left transition-all ${
                disabled
                  ? 'opacity-50'
                  : 'hover:border-vermillion hover:shadow-[4px_4px_0_#0a0a0a]'
              }`}
            >
              <div className="flex items-start justify-between">
                <div className="grid h-9 w-9 place-items-center border border-foreground/30 bg-paper text-vermillion">
                  <Icon className="h-4 w-4" />
                </div>
                <span className="font-serif text-2xl italic text-vermillion">Nº {c.numeral}</span>
              </div>

              <div className="flex-1">
                <h3 className="font-serif text-xl font-light leading-tight tracking-tightest">
                  {c.title}
                </h3>
                <p className="mt-1 font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
                  {c.caption}
                </p>
              </div>

              <div className="flex items-center justify-between border-t border-foreground/10 pt-2">
                {disabled ? (
                  <span className="inline-flex items-center gap-1 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                    <Lock className="h-3 w-3" /> {c.plan} plan
                  </span>
                ) : (
                  <>
                    <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
                      Connect →
                    </span>
                    <ArrowUpRight className="h-4 w-4 text-vermillion opacity-0 transition-opacity group-hover:opacity-100" />
                  </>
                )}
              </div>
            </motion.button>
          )
        })}
      </div>

      {openModal === 'pg' && (
        <DatabaseConnectModal
          source="postgres"
          open
          onClose={() => setOpenModal(null)}
          onCreated={(id) => {
            setOpenModal(null)
            onCreated?.(id)
          }}
        />
      )}
      {openModal === 'mysql' && (
        <DatabaseConnectModal
          source="mysql"
          open
          onClose={() => setOpenModal(null)}
          onCreated={(id) => {
            setOpenModal(null)
            onCreated?.(id)
          }}
        />
      )}
      {openModal === 'api' && (
        <ApiConnectModal
          open
          onClose={() => setOpenModal(null)}
          onCreated={(id) => {
            setOpenModal(null)
            onCreated?.(id)
          }}
        />
      )}
    </div>
  )
}
