export interface Piece {
  text: string
  kind: 'comment' | 'text' | 'name' | 'number' | 'keyword' | 'plain'
  from: number
}

const KEYWORDS = new Set(
  `select from where group by order having limit offset with as on using join left right full inner outer cross
   union all except intersect distinct and or not in is null like ilike between case when then else end asc desc
   nulls first last over partition rows range preceding following current row filter qualify exists cast interval
   true false values pivot unpivot extract`.split(/\s+/),
)

const PIECE = /(--[^\n]*|\/\*[\s\S]*?(?:\*\/|$))|('(?:[^']|'')*'?)|("(?:[^"]|"")*"?)|(\d[\d.]*)|([A-Za-z_]\w*)|(\s+)|([\s\S])/g

/** Splits SQL into coloured pieces, one list per line. Good enough to read by; the database does the real parsing. */
export function lines(sql: string): Piece[][] {
  const out: Piece[][] = [[]]
  for (const m of sql.matchAll(PIECE)) {
    const kind: Piece['kind'] = m[1] ? 'comment' : m[2] ? 'text' : m[3] ? 'name' : m[4] ? 'number'
      : m[5] && KEYWORDS.has(m[5].toLowerCase()) ? 'keyword' : 'plain'
    let from = m.index
    m[0].split('\n').forEach((text, i) => {
      if (i) out.push([])
      if (text) out[out.length - 1].push({ text, kind, from })
      from += text.length + 1
    })
  }
  return out
}
