import { redirect } from 'next/navigation'

/** Conversations live on /ask now. Older links and bookmarks come through here with everything they carried. */
export default async function OldChatPage({ params, searchParams }: {
  params: Promise<{ id: string }>
  searchParams: Promise<Record<string, string | string[] | undefined>>
}) {
  const { id } = await params
  const query = new URLSearchParams({ dataset: id })
  for (const [name, value] of Object.entries(await searchParams)) {
    if (name === 'dataset') continue
    for (const one of [value ?? []].flat()) query.append(name, one)
  }
  redirect(`/ask?${query}`)
}
