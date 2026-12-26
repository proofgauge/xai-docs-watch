# xai-docs-watch

**Originally built with Grok Bot.** The weekly run uses public Markdown pages and needs no API key or model.

A weekly check of the public Grok / xAI documentation. Every Monday it fetches a fixed list of doc pages, pulls out the numbers and limits (context windows, prices, rate-limit tiers, dates, sizes), and answers two questions with fixed rules:

1. **What changed since last week?** Facts added, removed or changed, page by page.
2. **Do two pages state different numbers for the same model?** If so, it is listed as a *possible inconsistency, needs human check*. The tool never says which page is right, and never says anything is wrong. Pages can differ on purpose (another plan, tier, or version), and a human has to look.

Why: builders copy prices and limits from the docs into budgets and code. A weekly, dated, public record of what the docs said lets anyone see when a number moved, and gives the docs team a short list of places to look.

The reports are plain Markdown in [reports/](reports/), one per week. A one-line history is in [CHANGELOG.md](CHANGELOG.md).

<!-- LATEST:START -->
## Latest run

- Snapshot **2026-12-21**, fetched 2026-12-21 12:49:40 JST.
- 39 of 39 pages reached, 1193 facts extracted.
- Since 2026-12-14: 7 added, 10 removed, 2 changed, 2 reworded with the same numbers; 31 pages with new text.
- Possible inconsistencies between pages (need human check): 0 of 63 comparable model attributes.
- Full report: [reports/2026-12-21.md](reports/2026-12-21.md).
<!-- LATEST:END -->

**Historical counts.** The original reports counted some removed table cells twice. Replaying the stored snapshots gives 10 distinct removals for 14 December 2026 and 5 for 21 December 2026. The reports and changelog retain the figures recorded at the time. [How to replay a comparison](#replay-a-comparison).

## What is in this repository

| Path | What |
| --- | --- |
| `sources.json` | The list of pages that are watched. Add a line to watch another page. |
| `snapshots/` | The newest 8 weekly snapshots: facts and page hashes only. Older ones are in git history. |
| `reports/` | One report per week. |
| `docs/METHOD.md` | The extraction rules and their limits, in plain words. Read this before trusting a report. |
| `.github/workflows/weekly.yml` | Monday 00:00 UTC (09:00 JST) run; also runnable by hand (`workflow_dispatch`). |

Full page text is **not** stored here. The docs belong to their publisher. A snapshot keeps short sentences and table cells (at most 240 characters each), numbers, URLs and a SHA-256 of each page's normalised text, so a change in a page is visible even when no extracted fact moved.

## Run it yourself

Python 3.9 or newer is sufficient. The tests and the following preview work offline. Run them in a checkout.

```sh
git clone https://github.com/proofgauge/xai-docs-watch
cd xai-docs-watch
PYTHONPATH=src python -m unittest discover -s tests
PYTHONPATH=src python -m xai_docs_watch run --root tests/fixtures --offline tests/fixtures/week1 --min-pages 3 --dry-run
```

The preview prints Markdown. The fixture includes one missing page, so changing the minimum to 4 gives exit code 2. A failed minimum leaves snapshots, reports, README and changelog untouched, even on a same-day retry.

For a live check, use the weekly job's 30-page minimum. Remove `--dry-run` to write the new files and keep the latest eight snapshots. The CLI defaults to one usable page for small watch lists.

```sh
PYTHONPATH=src python -m xai_docs_watch run --min-pages 30 --dry-run
```

## Replay a comparison

Use two saved snapshots in date order. This prints a report using the current comparison rules. It makes no network requests and leaves the historical files unchanged.

```sh
PYTHONPATH=src python -m xai_docs_watch compare snapshots/2026-12-14.json snapshots/2026-12-21.json
```

As older snapshots leave the working tree, substitute any two available dates or recover the files from Git history.

## How the pages are fetched

The Grok docs publish Markdown at page URLs ending in `.md`, as described in [llms.txt](https://docs.grok.com/llms.txt). The watch list uses `docs.grok.com`. The tool checks the HTTP status, media type and body before accepting a page. Bodyless HTTP errors preserve their status. The client closes available error responses before a retry and stops on HTTP 429 even if cleanup fails. Unusable pages are skipped in comparisons and their facts never count as removals. The [method](docs/METHOD.md) describes retries, limits and failure handling.

## Related

[grok-receipts](https://github.com/proofgauge/grok-receipts) checks, with fixed rules, whether the quotes and numbers in a written report really appear in its sources. xai-docs-watch is independent of it and shares no code. They fit together: a report that cites the docs can be checked with grok-receipts, and this repository shows what the docs said on a given week.

## Limits, briefly

- It reads numbers. It does not understand meaning, so it cannot tell whether a rewording changed a promise.
- Diff 2 only compares the few attributes listed in [docs/METHOD.md](docs/METHOD.md). "None found" means none among those, not that the docs are free of inconsistencies.
- Not affiliated with xAI. Findings are observations of public text on the date shown.

License: MIT.

## 日本語

xAI（Grok）の公開ドキュメントを、毎週月曜に自動で確認する小さな道具です。AIモデルもAPIも使わず、決まったルールだけで動きます。

- **先週からの変更**: 数値や上限（コンテキスト長、料金、レート制限、日付など）の追加・削除・変更を一覧にします。
- **ページ間のずれ**: 同じモデルについて、別のページが違う数字を書いている場合に「要確認の可能性」として挙げます。どちらが正しいかは判断せず、誤りだとも言いません。プランやバージョンの違いで、わざと違う場合もあります。

`run --dry-run` でファイルを書き換えずに報告を確認できます。`--min-pages` の指定に満たない場合は終了コード 2 で止まり、以前の記録を維持します。`compare` では保存した2日分をオフラインで再比較できます。旧版には表の削除を二重に数える不具合があり、再比較で確認した削除数は2026年12月14日が10件、21日が5件です。当時の報告書はそのまま残しています。

ページ全文は保存しません（著作権のため）。保存するのは短い文、数値、URL、ページのハッシュだけです。ルールと限界は [docs/METHOD.md](docs/METHOD.md) に書いています。xAIとは無関係の個人プロジェクトで、MITライセンスです。

## Reruns and clock changes

For the same Japanese calendar date, a rerun must retain every page already
read successfully that day. Replacing a missing page with a different one
does not qualify, even if the number of pages is unchanged. A run dated
before the newest saved snapshot also stops before publication. Use
`run --dry-run` to inspect such a result. Check the clock and source list,
then retry when the missing pages are available. On a new date the existing
`--min-pages` policy still applies.
