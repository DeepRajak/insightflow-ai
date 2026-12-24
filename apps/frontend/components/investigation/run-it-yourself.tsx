'use client'

import { useRouter } from 'next/navigation'

import { action } from '@/components/shared/action'

/** Opens the SQL page with this query already in it. That page reads the draft once and removes it. */
export function RunItYourself({ datasetId, sql }: { datasetId: string; sql: string }) {
  const router = useRouter()
  return (
    <button
      type="button"
      onClick={() => {
        try {
          sessionStorage.setItem('ifa_sql_draft', JSON.stringify({ dataset_id: datasetId, sql }))
        } catch {
          // Storage is full. The editor opens with its own first query.
        }
        router.push(`/datasets/${datasetId}/sql`)
      }}
      className={action('small')}
    >
      Run it yourself
    </button>
  )
}
