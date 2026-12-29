# Method and limits

This page says exactly what xai-docs-watch does, so you can judge what a report is worth. Everything is fixed rules. There is no language model, no scoring, and no randomness: the same page text always gives the same facts.

## 1. Which pages

`sources.json` lists page paths. Each is fetched as `https://docs.grok.com/<path>.md` with the header `Accept: text/markdown` and a User-Agent that names this project. The docs say they offer every page as Markdown this way (see `llms.txt` on the docs site). The collector pauses between pages. It tries a page up to three times after transport errors or HTTP 5xx responses and stops on HTTP 4xx, including 429.

A usable page must return HTTP 200 with a Markdown media type (`text/markdown`, `text/x-markdown` or `application/markdown`). The collector rejects bodies over 4 MiB, byte counts that differ from a supplied Content-Length, invalid UTF-8, empty text, NUL bytes and responses starting with an HTML document tag. Offline fixtures go through the same body checks. A plausible but incomplete Markdown response without a length header can still pass.

The list was built by hand from the site's `llms.txt`, covering models, pricing, rate limits, release notes, the tool pages, the batch / caching / compaction / priority pages, image, video and voice pages, the Grok Bot pages, and the subscription and FAQ pages. Every URL was checked to answer 200 before it was added. It is a sample, not the whole site.

## 2. What is stored

For each page: the URL, the HTTP status, the byte length of the normalised text, and the SHA-256 of that text (line endings and repeated spaces normalised, nothing else). For each fact: the page, the section heading, a key, a short text (at most 240 characters), and the canonical numbers found in it. **Full page text is never written to disk.**

## 3. Facts

The Markdown is read line by line. Code blocks are skipped.

- **Table cells.** Each non-empty cell below the first column becomes one fact: row label, column header, value. A cell like `T0: 150, T1: 172` is split into one fact per tier. If the row label contains a model id (`grok-` followed by letters, digits, dots and dashes, containing a digit or ending in `-latest`, or starting with `grok-imagine-`), the model id is the row's entity; text in brackets after it, such as `(< 200k prompt tokens)`, is kept as a qualifier.
- **Prose.** Paragraphs and list items are cut into sentences. A sentence becomes a fact only if it contains a number-like quantity or a model id. Common abbreviations (`e.g.`, `i.e.`, `vs.`, `etc.`) do not end a sentence.
- **Quantities** recognised, and written in one canonical form so that `500k tokens`, `500,000 tokens` and `500K tokens` compare equal: dollar amounts (with per-unit, such as `usd:2 per 1M token`), numbers followed by a unit word (tokens, requests, images, seconds, minutes, hours, days, MiB, MB, GB, characters, sessions, RPS, RPM, TPM and a few more), percentages, bare `k` / `M` / `B` numbers, and dates written as `Month D, YYYY`.

A fact's **key** is built from the page, the section, and either the row label and column header (tables) or the sentence with every number replaced by `#` (prose). Two identical keys on one page get a counter.

## 4. Diff 1: this week against last week

Facts are matched by key.

- **Changed** means a matching key with different quantities, table values or model IDs. Digit replacement in prose keys can mask a change of model, so the comparison also checks model IDs in the saved excerpt.
- **Added / removed**: key present on one side only.
- **Reworded** pairs an added and a removed prose fact from the same page with the same model IDs and matching, nonempty quantities. Each old sentence can match once. Each unpaired removal appears once in its original order. Coincidental matches are possible.
- **Page text changed**: the SHA-256 differs. This catches edits that did not move any extracted fact.
- Only pages usable in both snapshots contribute to the counts. The report separates pages added to or dropped from the watch list from pages where a fetch failed. It identifies comparisons with no overlapping pages.

The baseline is the newest snapshot older than today's date (Japan time). Re-running on the same day replaces that day's files and keeps the same baseline. The loader rejects unknown snapshot schemas, duplicate fact keys, mismatched fact counts and malformed snapshot records. A bad baseline stops the run.

The weekly job requires 30 usable pages. The program checks the minimum before writing or pruning. For an accepted run it stages and validates the outputs, backs up the files it will change, replaces each file and then expires old snapshots. An ordinary replacement or retention error triggers rollback. Use one writer per checkout. A process crash, power loss or further I/O failure during rollback may require recovery from Git.

Early reports could count the same removed table cell twice. The read-only `compare` command recomputes differences from stored facts and does not re-extract the original pages. Replaying December 7–14, 2026 finds 10 distinct removals. Replaying December 14–21 finds 5. The original reports listed 16 and 10 respectively.

## 5. Diff 2: the same model on different pages

Only a short, fixed list of attributes is compared, because these are the ones that several pages state:

- context window,
- input price, cached input price and output price, for the standard tier and for the tier above 200k prompt tokens,
- image, video and voice cost.

They are read from three places: table rows whose row label is a model id; two-column "Property / Value" tables on a page whose model is named in `sources.json` (`entities`); and prose paragraphs of a narrow, fixed shape, where the model is the single model id in the paragraph's first sentence. The prose shapes are `<N> context window` / `context window of <N>`, `$a / $b / $c per 1M tokens (input / cached input / output)` with an optional `$d / $e / $f above`, and `$a / 1M input tokens and $b / 1M output tokens`.

A group is (model id, attribute, tier). If two or more pages state it and the numbers are not all equal, it is listed as **possible inconsistency, needs human check**, with each page's exact text. The report also says how many groups were compared and how many agreed, so that "None found" can be read as a real result.

What it deliberately skips:

- Price sentences near a multiplier, "regional", "priority", "batch" or "discount", because those are other rates, not conflicts. (For example, a sentence giving a model's price at 1.1 times standard on a regional endpoint is not compared with the standard price.)
- Tables that are not about models (error codes, parameter names, and so on). The same row label in two different tables usually means two different things.
- Any attribute not in the list above. Rate-limit tiers, for instance, are tracked week to week by Diff 1 but not cross-checked, because only one page states them.

For the tier below 200k, the table qualifier `(< 200k prompt tokens)` and a prose price with no tier are treated as the same standard tier. That is an assumption of this tool.

## 6. Limits you should know

- **It reads numbers, not meaning.** A change from "must" to "should" with no number is invisible unless the page hash changes (then the page is listed, but not the sentence).
- **Layout changes cause noise.** Keys contain the section heading. Renaming a heading makes its facts appear as removed and added. Reworded prose with the same numbers is paired off; table cells are not.
- **Excerpt limit of 240 characters.** Extraction can retain quantities found beyond the displayed excerpt. The normalised value of a long nonnumeric table cell is stored as a SHA-256 comparison token. Replay uses the same conversion for legacy snapshots with longer cells. Some early snapshots also kept longer table excerpts.
- **Only the listed pages**, only as published in Markdown, only on the day fetched. Pages that need a login, and anything rendered by script, are out of scope.
- **Pages can differ on purpose.** A difference may be a different plan, a different date, or a model that is priced differently in a special mode. The tool cannot know. That is why every item says "needs human check".
- **A zero is not a clean bill of health.** It means none among the attributes listed in section 5.
- **No history before the first snapshot.** Week-over-week results start with the second run.
- **Fetch failures** (network, rate limiting, a changed URL scheme) show as an error on that page. If fewer than 30 pages answer, the weekly run fails and commits nothing.

## 7. Etiquette

About 40 requests once a week, one at a time, with a User-Agent that identifies this project. The docs site's `robots.txt` allows crawling and declares that content may be used as AI input but not for AI training. This tool does not train anything and keeps only short facts. If the publisher asks for any change to what is fetched or stored, open an issue and it will be changed.
