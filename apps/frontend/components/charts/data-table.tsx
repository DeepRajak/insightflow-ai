'use client'

/**
 * DataTable — TanStack Table v8 wrapped in editorial chrome.
 * Used for "table" chart_type and any tabular preview.
 */
import { useState } from 'react'
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  getPaginationRowModel,
  type SortingState,
  useReactTable,
  type ColumnDef,
} from '@tanstack/react-table'
import { ChevronDown, ChevronUp, ChevronsLeft, ChevronsRight, ChevronLeft, ChevronRight } from 'lucide-react'

import { cn } from '@/lib/utils'

interface Props {
  rows: unknown[][]
  columns: string[]
  pageSize?: number
  className?: string
  /** Max height before vertical scroll. */
  maxHeight?: number
}

export function DataTable({ rows, columns, pageSize = 25, className, maxHeight = 480 }: Props) {
  const records = rows.map((r, i) =>
    Object.fromEntries([['__i', i], ...columns.map((c, j) => [c, r[j]])]),
  ) as Array<Record<string, unknown>>

  const colDefs: ColumnDef<Record<string, unknown>>[] = columns.map((c) => ({
    id: c,
    accessorKey: c,
    header: c,
    cell: (info) => {
      const v = info.getValue()
      if (v == null) return <span className="text-muted-foreground/50">—</span>
      if (typeof v === 'number')
        return <span className="tabular text-right block">{v.toLocaleString()}</span>
      return <span className="block truncate">{String(v)}</span>
    },
  }))

  const [sorting, setSorting] = useState<SortingState>([])

  const table = useReactTable({
    data: records,
    columns: colDefs,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize } },
  })

  return (
    <div className={cn('flex flex-col gap-2', className)}>
      <div
        className="overflow-auto border border-foreground/20"
        style={{ maxHeight }}
      >
        <table className="w-full border-collapse">
          <thead className="sticky top-0 z-10 bg-secondary">
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id} className="border-b border-foreground/20">
                {hg.headers.map((h) => {
                  const sorted = h.column.getIsSorted()
                  return (
                    <th
                      key={h.id}
                      onClick={h.column.getToggleSortingHandler()}
                      className="cursor-pointer select-none px-3 py-2 text-left font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground hover:text-foreground"
                    >
                      <div className="inline-flex items-center gap-1">
                        {flexRender(h.column.columnDef.header, h.getContext())}
                        {sorted === 'asc' && <ChevronUp className="h-3 w-3" />}
                        {sorted === 'desc' && <ChevronDown className="h-3 w-3" />}
                      </div>
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row, i) => (
              <tr
                key={row.id}
                className={cn(
                  'border-b border-foreground/10 transition-colors hover:bg-secondary/60',
                  i % 2 === 0 ? '' : 'bg-secondary/20',
                )}
              >
                {row.getVisibleCells().map((cell) => (
                  <td key={cell.id} className="px-3 py-1.5 align-middle text-sm">
                    {flexRender(cell.column.columnDef.cell, cell.getContext())}
                  </td>
                ))}
              </tr>
            ))}
            {table.getRowModel().rows.length === 0 && (
              <tr>
                <td colSpan={columns.length} className="px-3 py-12 text-center font-mono text-xs text-muted-foreground">
                  No rows
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {table.getPageCount() > 1 && (
        <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          <span>
            Page {table.getState().pagination.pageIndex + 1} / {table.getPageCount()} · {records.length} rows
          </span>
          <div className="flex items-center gap-1">
            <PageBtn onClick={() => table.firstPage()} disabled={!table.getCanPreviousPage()}>
              <ChevronsLeft className="h-3 w-3" />
            </PageBtn>
            <PageBtn onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>
              <ChevronLeft className="h-3 w-3" />
            </PageBtn>
            <PageBtn onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>
              <ChevronRight className="h-3 w-3" />
            </PageBtn>
            <PageBtn onClick={() => table.lastPage()} disabled={!table.getCanNextPage()}>
              <ChevronsRight className="h-3 w-3" />
            </PageBtn>
          </div>
        </div>
      )}
    </div>
  )
}

function PageBtn({
  children, disabled, onClick,
}: { children: React.ReactNode; disabled?: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className="grid h-6 w-6 place-items-center border border-foreground/20 transition-colors hover:bg-foreground hover:text-background disabled:opacity-30"
    >
      {children}
    </button>
  )
}
