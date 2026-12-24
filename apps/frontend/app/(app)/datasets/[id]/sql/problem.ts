/** Turns what the database says about a query into a sentence, and finds the word it is about. */

export interface Problem {
  text: string
  /** Where in the typed SQL, when it can be found. */
  at: { from: number; to: number; line: number } | null
  /** The database's own words, when they say more than `text`. */
  original: string | null
}

type Rule = [RegExp, (m: RegExpMatchArray, message: string) => string]

const meant = (message: string) => {
  const names = message.match(/(?:Candidate bindings:|Did you mean)\s*"([^"]+)"/)
  return names ? ` Did you mean ${names[1].split('.').pop()}?` : ''
}

/** VARCHAR and INT64 are the database's names for text and number. */
const plainType = (type: string) =>
  /char|string/i.test(type) ? 'text' : /int|double|float|decimal/i.test(type) ? 'number' : /date|time/i.test(type) ? 'date' : type.toLowerCase()

const RULES: Rule[] = [
  [/Referenced column "([^"]+)" not found/i, (m, all) => `There is no column called ${m[1]}.${meant(all)}`],
  [/Referenced table "([^"]+)" not found/i, (m) => `${m[1]} is not a table in this query. Your rows are in a table called data.`],
  [/Table with name (\S+) does not exist/i, (m) => `There is no table called ${m[1]}. Your rows are in a table called data.`],
  [/Function with name "?([^\s"]+)"? does not exist/i, (m, all) => `There is no function called ${m[1]}.${meant(all)}`],
  [/column "([^"]+)" must appear in the GROUP BY/i, (m) => `Add ${m[1]} to GROUP BY, or put it inside a function such as sum() or max().`],
  [/syntax error at end of input/i, () => 'The query stops before it is finished.'],
  [/syntax error at or near "([^"]*)"/i, (m) => `The query stops making sense at ${m[1]}. Look for a missing comma, bracket or word just before it.`],
  [/unterminated quoted (string|identifier)/i, () => 'A quote is opened and never closed.'],
  [/No function matches the given name and argument types '([\w ]+)\((.*?)\)'/i, (m) => `${m[1]}() does not work on ${m[2].split(', ').map(plainType).join(' and ')}.`],
  [/best candidate function for the function call "([^"(]+)\((.*?)\)"/i, (m) => `${m[1]} does not work between ${m[2].split(', ').map(plainType).join(' and ')}. Turn one into the other first, for example with CAST(... AS DATE).`],
  [/invalid (?:date|timestamp) field format: "([^"]*)"/i, (m) => `The text "${m[1]}" could not be read as a date. Dates are written as 2026-12-24.`],
  [/Could not convert string '([^']*)' to (\w+)/i, (m) => `The text "${m[1]}" could not be read as a ${plainType(m[2])}.`],
  [/Only SELECT\/WITH allowed \(got (.*)\)/i, (m) => `Only questions can be run here, so a query has to start with SELECT or WITH. This one starts with ${m[1]}.`],
  [/Expected exactly 1 statement, found (\d+)/i, (m) => `Run one query at a time. This has ${m[1]}, separated by a semicolon.`],
  [/Forbidden keyword: (.*)/i, (m) => `${m[1]} changes data, and queries here can only read it.`],
  [/Function not allowed: (.*)/i, (m) => `${m[1]}() reads files, which is switched off here.`],
]

const lineAt = (sql: string, at: number) => sql.slice(0, at).split('\n').length

/** Where this text stands in the query, or -1. Of several places, the one closest to the line. */
function closest(sql: string, text: string, line: number): number {
  const exact = text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const places = [...sql.matchAll(new RegExp(/^\w+$/.test(text) ? `\\b${exact}\\b` : exact, 'gi'))].map((m) => m.index)
  const away = (at: number) => Math.abs(lineAt(sql, at) - line)
  return places.sort((a, b) => away(a) - away(b))[0] ?? -1
}

/**
 * DuckDB prints the line and a caret under the word. The server removes comments before running, so its
 * line numbers can be off. The word is looked up again in what was typed, with its surroundings first.
 */
function place(message: string, sql: string): Problem['at'] {
  const shown = message.match(/LINE (\d+): (.*)\n(\s*)\^/)
  if (!shown) return null
  const [all, line, code, before] = shown
  const start = before.length - (all.indexOf(': ') + 2)
  const token = code.slice(start).match(/^("[^"]*"|'[^']*'|\w+|\S)/)?.[0]
  if (start < 0 || !token) return null
  const near = code.slice(Math.max(0, start - 16), start + token.length)
  const around = near.startsWith('...') ? near.slice(3) : near
  const whole = closest(sql, around, +line)
  let from = whole >= 0 ? whole + around.length - token.length : closest(sql, token, +line)
  let to = from + token.length
  // The server adds a LIMIT. When that is the word it trips over, the query simply ends too early.
  if (from < 0 && /^limit$/i.test(token)) {
    to = sql.trimEnd().length
    from = Math.max(0, to - (sql.trimEnd().match(/\S+$/)?.[0].length ?? 0))
  }
  return from < 0 ? null : { from, to, line: lineAt(sql, from) }
}

export function explain(message: string, sql: string): Problem {
  const at = place(message, sql)
  const bare = message.replace(/^SQL rejected: /, '')
  if (/at or near "limit"/i.test(bare) && !/\blimit\b/i.test(sql)) {
    return { text: 'The query stops before it is finished.', at, original: null }
  }
  for (const [pattern, say] of RULES) {
    const m = bare.match(pattern)
    if (m) return { text: say(m, bare), at, original: bare === message ? message : null }
  }
  // The first line without the class of error. The rest is one click away.
  const first = bare.split('\n')[0].replace(/^\w+(?: \w+)? Error:\s*/, '').trim()
  return { text: first, at, original: bare.includes('\n') ? message : null }
}
