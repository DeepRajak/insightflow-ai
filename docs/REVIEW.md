# InsightFlow: an honest review

_24 December 2026, and a harder look on 1 January 2027_

What the product is worth today, what was cut and added after looking at every page, and what is still weak.

**Who did the reviewing.** AI agents did, each on its own: one on how the features fit together, one on the look of
every screen, one as a recruiter, a shop owner and a data analyst, and several on the code. Their claims were run
against the code before anything was changed. It went online on 25 December 2026. No outside person is known to have used it.

## The verdict

**It is a very good demonstration, and not yet a proven product.** The investigation is the best thing in it: fixed
code finds the change, says where it sits, tries to explain it away, and shows the queries. The public accuracy page is
the most unusual thing in it: it publishes its misses and lets a stranger try to beat it. The report check is the most
useful thing for someone who is not an analyst.

**It was weaker than its own words.** It promised a query behind every figure, and the largest figures on the first
page had none. It said "18 of 18 ways agree", and 12 of them were the same sum under another name. It said private
columns stay away from the AI, and missed a column headed "Name". It stamped a finding "Solid", and in its own test the
stamp did not tell right from wrong. All of these were found by reading and running the code, and all are fixed.

**It had too much in it.** Around a strong centre stood a reports page, a bell, a second question page and a billing
page. Each worked. Together they made the product look like every other analytics tool. They are gone.

**The strongest argument against it** is that a general assistant answers one question about one file for free. That
is true, and the site now says so. This is for the same numbers coming back every week: the same checks run each time,
each load is compared with the last, somebody's answer to "what was it?" is kept, and the error rate is published.

## The second look: 1 January 2027

The first review looked at pages. This one tried to break the answers and the server, as a statistician and as an attacker
would. It was worse than expected. The code was in good order. The analysis was not as good as the page about it said.

| What was wrong | What was done |
|---|---|
| It followed the largest change from column to column. A product that collapsed inside a region that rose was missed, and a large segment that always swings was blamed | Every segment and pair is now held against its own past in one query. The more that are compared, the further one has to be |
| The Brief searched in another way than an investigation. The two could name different places | One search for both |
| “Checks passed” was printed on all 38 wrong findings of its own test | Checks were added for a renamed segment, a feed that stopped, two currencies, a change of mix and an extra Sunday. The accuracy page still prints how often a stamped finding was wrong |
| A February looked like a collapse next to a January | Months are compared per day |
| Nobody had seen it work on real data | It was given 73,004 real rows from Chicago's trains, with no hints. It found the week nine stations closed. [Read it](https://insightflowai.vercel.app/example/chicago) |
| A single clever query could take all the memory of the server | Functions that make large values weigh them first. One query at a time for a workspace, three in all |
| A small file could unpack to gigabytes, and nothing limited how many datasets one account made | Limits on both |
| A visitor had to register before seeing anything | **Open the demo**: one click, no account, deleted after a day |
| It promised to read sources every day, and nothing did | The server does it itself while it is awake, and the pages say that |
| All tests ran on SQLite, the live site runs on Postgres | The migrations and the tests of the API now also run on Postgres |

**What it did to the score.** Both versions were measured on shops they had never seen: the old one on 24 December, the new one
on 1 January.

| | Before | Now |
|---|---|---|
| Changes worth 5% of sales or more, named exactly | 312 of 366 | 334 of 366 |
| All hidden changes, named exactly | 440 of 864 | 608 of 864 |
| False alarms in quiet shops | 24 of 480 | 11 of 480 |
| Findings stamped “Checks passed” that were exactly right | 411 of 509 | 608 of 645 |
| Blamed something else | 14 of 864 | 27 of 864 |

The last line got worse. In 18 of the 27 it said that the whole total had moved, with the stamp “Take care”, and did not
see that one product was behind it. Shops with a few huge orders are still the hardest: 4 false alarms in 60.

A new comparison keeps the score honest. Sorting the same sales by the size of the change, as any spreadsheet can, names 259
of the 366 large ones.

## What was cut, changed and added in December

| Cut | Why |
|---|---|
| Reports page, and the PDF of a dataset | It exported the least useful content. The PDF of an investigation stays |
| The bell and its drawer | It repeated the Brief. The number of new findings now stands beside "Brief" |
| A second page for questions | One "Ask", which remembers the dataset |
| "Saved" answers | An answer goes straight on to a dashboard you choose |
| Two sections and about a third of the landing page | One story was told five times |

| Changed | Why |
|---|---|
| "Documents" is "Check a report" | Nobody could guess what it did |
| "Solid" is "Checks passed" | That is what it means. The accuracy page shows how often a finding with that stamp was wrong |
| "Find out why" is "See where it came from" | The data shows where, never why |
| Definitions, rules and private columns are one section, "How answers are made" | The dataset page had seven jobs in one long scroll |
| Every top-level page has the same heading, and red means only "this changed" or "this disagrees" | Red had four meanings |

| Added | Why |
|---|---|
| "What did it turn out to be?" on an investigation | An investigation had no ending. The next one of the same place now shows the last answer |
| Findings that end | An old finding stood under today's date until someone dismissed it |
| "See the query" under every large figure | The promise on the first page |
| "See where it falls short" on a goal | "Behind" led nowhere |
| A web address may return CSV | A published Google Sheet can be read every day. Many small teams keep their numbers there |

## Page by page

The marks are from the look at every screen, before the changes. Nobody has marked them again.

| Page | Before | What was wrong | Now |
|---|---|---|---|
| Landing | 8, phone 7 | 18 screens long, the proof half way down | About 11 screens. The score and the report check are higher up |
| Example, Accuracy | 9, 8 | Claims that were not exact | Exact words, and a table of how often each stamp was right |
| Sign in, sign up | 7, 7 | The picture was louder than the form | A smaller picture |
| Brief | 8, phone 7 | No queries, today's date on old findings, one figure a row on phones | All three fixed |
| Ask | 6, empty 3 | The question was larger than the answer. Nearly blank without data | The answer leads. An example when there is no data |
| Investigations | list 6, page 9 | No ending, nothing on the list but a title | The outcome on both |
| Check a report | 8, empty 5 | A large blank sheet | A marked-up example beside it |
| Goals | 6 | The forecast was inside a paragraph | "Heading for" is a large figure |
| Datasets | 6 | One row on an empty page | Adding data stands below it |
| Dataset | 6, phone 5 | Seven sections, "First load" at the top | Four parts, the rest folded |
| SQL | 7 | Columns cut off without a sign | Shown, with queries to start from |
| Dashboards | list 5, editor 6 | Names without figures. Two people saving overwrote each other | Plain rows. The second person is asked |
| Shared dashboard, ended link | 6, 4 | No name, nothing to press | A heading, and a way on |
| Settings | 7, activity 6 | Double lines, an email on every row | Tidied |

## Speed

Measured on a laptop with the site and the server both running on it, so a visitor on the internet will wait longer.
Nothing here was measured on the live server.

| | Before | Now |
|---|---|---|
| Compressed code, Brief | 541 KB | 459 KB |
| Compressed code, investigation | 558 KB | 468 KB |
| Compressed code, dataset | 684 KB | 467 KB |
| Compressed code, SQL page | 1,275 KB | 301 KB |
| Compressed code, landing page | 461 KB | 201 KB |
| Dataset page jumping while it loads (0.1 or less is good) | 0.236 | 0.001 |
| A question, until the table shows | 6.2 to 10.6 s | 1.1 to 6.8 s |
| A question, until the sentence shows | the same moment | 1.1 to 11.6 s |

Six questions were timed before and nine after. The slowest one after was slower than any before. It was the first
one after a start, and it needed two AI calls.

The last look also found a wrong answer: "How much did we sell last month?" gave the 23 days of December instead of
November. The AI had to work out the dates itself. Now code works them out and tells it.

## What is still weak

- **Nobody has used it.** No customer data and no outside user. The figures about accuracy come from one kind of made-up
  shop, and the tool and the test were made together. One real dataset with a known event is an example, not a proof.
- **It works on one table at a time.** "Did the campaign change orders?" needs two. This is the most limiting thing it
  cannot do.
- **The free server sleeps.** The first visit after a pause can take about a minute. Only a paid server removes that.
- **Work runs inside the web server.** A restart stops a load or an investigation. Someone has to start it again, from the beginning.
- **Both AI models come from Google.** If Google is down, new questions fail with a clear message. Investigations go on.
- **Sessions are kept where scripts on the page can read them.** A policy now limits where a page can send anything, but
  inline scripts still have to be allowed.
- **The memory limits are a fence, not a wall.** They weigh the functions known to be dangerous. A hard limit needs a
  process of its own for each query, and the free server has no room for one.
- **Goals, dashboards and teams do not make it different.** They are sound, and other tools do them better. They stay
  because a small team needs them next to the findings, not because anyone would choose the product for them.

## Not checked for real

A PDF on a server that can draw one, a full sign-in with Google, an email, Slack message or webhook that really arrives,
the scheduled checks, and the settings of the live server and database.

## What to do next, in this order

1. **Use it on real numbers for two weeks,** and get three people who are not its maker to try it. Nothing else on this
   list is worth as much.
2. **Give the same hidden changes to a general assistant** and publish the comparison, also if it wins.
3. **Move the session out of reach of scripts,** and ask people to confirm their address.
4. **Answer questions across two tables.** Last, because it adds new ways to be wrong, which the test has to catch.

What was considered and dropped is in the [roadmap](ROADMAP.md).
