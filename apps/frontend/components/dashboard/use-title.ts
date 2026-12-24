import { useEffect } from 'react'

/** Name the browser tab after something that is only known once it has loaded. */
export function useTitle(name: string | undefined) {
  useEffect(() => {
    if (!name) return
    const before = document.title
    const mine = `${name} | InsightFlow`
    document.title = mine
    return () => {
      // The next page may have set its own already.
      if (document.title === mine) document.title = before
    }
  }, [name])
}
