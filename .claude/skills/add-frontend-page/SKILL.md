---
name: add-frontend-page
description: Use when adding a new Next.js page to InsightFlow's frontend, or a new section of the app, including pages under app/(app)/ (need an account), app/(auth)/ (sign-in), public pages such as /example, and shared links under app/d, app/s and app/invite. Covers the files a new section needs, protection, data fetching, loading, empty and failed states, forms, and the look.
---

# Add a page to InsightFlow

Read `docs/DESIGN.md` before you write markup. It holds the type, the colours, the words, the motion
rules and the parts. `app/(app)/goals/page.tsx` is a good page to start from.

## 1. Decide first

```
ADDRESS:     [/goals]
WHO SEES IT: [people with an account | anyone | anyone with the link]
PURPOSE:     [one sentence. It becomes the line under the title]
MAIN ACTION: [one]
DATA:        [every call it makes]
EMPTY:       [what is there before there is anything, and the one thing to do]
FAILED:      [what did not load, and "Try again"]
PHONE:       [what moves or folds at 375px]
```

## 2. Which folder

| Folder | For | Note |
|---|---|---|
| `app/(app)/` | Everything behind an account | Has the menu. Needs the four steps below |
| `app/(auth)/` | Sign in, sign up, passwords | Shares one frame, `auth-page.tsx` |
| `app/<name>/` | Public pages: `/example`, `/accuracy` | Use `PageHeader` from `components/landing/page-header.tsx`. Add them to `app/sitemap.ts`. Best if they need no server, which may be asleep |
| `app/d/`, `app/s/`, `app/invite/` | Links people share | Drawn in the browser. The layout says `noindex` and `no-referrer`, and the preview text gives nothing away |

**A new section of the app needs all of these:**

1. `app/(app)/<name>/page.tsx`
2. `app/(app)/<name>/layout.tsx` with `export const metadata: Metadata = { title: 'Goals' }`. The page is a client component
   and cannot set its own title.
3. The address in `matcher` in `middleware.ts`, as a plain string. Without it, signed-out people see an empty app instead
   of the sign-in form.
4. The address in `disallow` in `app/robots.ts`.
5. An entry in `NAV` in `app/(app)/layout.tsx`, if it belongs in the menu. There are seven, which is about the most that fit.

Protection is not your job inside a page. `middleware.ts` sends signed-out people to sign in, `(app)/layout.tsx` handles a
session that ends, and the API checks every request.

## 3. The page

```tsx
'use client'

export default function GoalsPage() {
  const { data, isLoading, isError, refetch } = useGoals()
  const { canEdit } = useWorkspace()
  return (
    <div>
      <PageHead title="Goals" actions={canEdit && <button type="button" className={action()}>Set a goal</button>}>
        What each period is heading for.
      </PageHead>
      <div className="pt-10">
        {isLoading ? <Loading /> : isError && !data ? (
          <LoadError what="your goals" onRetry={() => refetch()} />
        ) : data?.length ? <List goals={data} /> : <Empty />}
      </div>
    </div>
  )
}
```

A page with an id reads it with React's `use`:

```tsx
export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
```

- The title comes from `PageHead` in `components/shared/page-head.tsx` and follows `docs/DESIGN.md`, 9.6. No label above it, no italics, no coloured words.
- Buttons: `action('primary' | 'secondary' | 'small' | 'quiet')` from `components/shared/action.tsx`. One primary per view.
- Figures in columns: `tabular`. `font-mono` is for code only.
- Hide what a viewer may not do with `canEdit` from `useWorkspace()`.

## 4. Data

- Every call is a typed method in `lib/api.ts`. Components never call `fetch`.
- Every query and change is a hook in `hooks/`, so two pages share one cache entry. See `hooks/use-goals.ts`.
- Keys of lists hold the workspace: `['goals', workspaceKey()]` from `hooks/poll.ts`.
- To wait for work on the server: `refetchInterval: (q) => pollWhile(q, runningIds)` from the same file. It asks less and
  less often and stops after fifteen minutes. Never use a fixed interval.
- After a change, invalidate every list that shows it. The Brief (`['brief']`) usually does.

## 5. Loading, empty, failed

| State | Use |
|---|---|
| Loading | Grey blocks in the shape and height of what is coming, plus `<WakingNotice pending />` from `components/shared/waking.tsx`. It explains a sleeping server after 4 seconds |
| A list that failed | `<LoadError what="your goals" onRetry={...} />` from `components/shared/load-error.tsx` |
| One item that failed | `<PageProblem error what back onRetry />` from `components/brief/page-problem.tsx`. It says "not here" only when the server said 404 |
| Needs a dataset first | `<NeedsData />` from `components/brief/needs-data.tsx`: "Add your data" (`/datasets?add=1`) and "Try a sample shop" |
| Empty | A heading, one sentence, one action |
| A long list | `ListTools` and `NoMatch` from `components/brief/list-tools.tsx`, from six entries |

Never say something was deleted, and never show an empty state, because a request failed.

## 6. Forms and messages

- `TextField`, `PasswordField`, `FormError` and `SubmitButton` from `components/shared/form-field.tsx`. Read the values with
  `readForm`. For other fields, `FIELD` from `components/shared/field.ts` has the look.
- What went wrong stands in the form, in `FormError`. It does not fade away.
- `toast` from `sonner` is for things that worked, and for failures without a form. Offer "Undo" where you can.
- Ask before deleting with `DeleteDialog` from `components/shared/delete-dialog.tsx`.

## 7. Motion and weight

- `Reveal`, `Parallax`, `Lift` and `Tilt` from `components/motion`. There is no animation library. They stand still when
  someone prefers less motion, in print and without JavaScript.
- 3D is three.js, used directly through `useScene` in `components/three`. It is always a drawing first. Do not import
  three.js anywhere else, and do not add React Three Fiber.
- Load charts and other heavy parts with `next/dynamic`, and hold their height while they load.

## 8. Look at it

`npm run dev:local` uses the local API. Plain `npm run dev` reads `.env.local`, which can point at the live server.

```
[ ] Title, matcher, robots and menu are done for a new section
[ ] Loading, empty, failed, viewer and "not here" all look right
[ ] 375px wide, keyboard only, and with less motion
[ ] Nothing jumps while it loads
[ ] One h1, and headings go down one level at a time
[ ] Every sentence says what happened, then what to do
[ ] npm run typecheck and npm run lint are clean
```
