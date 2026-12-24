import { redirect } from 'next/navigation'

/** There is no page of PDFs any more. Each investigation downloads its own. Old links end up in the list. */
export default function ReportsPage() {
  redirect('/investigations')
}
