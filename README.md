# xai-docs-watch

**Built with Grok.** Written with Grok Bot. The weekly run calls no API and no model, and needs no secrets.

A weekly check of the public Grok / xAI documentation. Every Monday it fetches a fixed list of doc pages, pulls out the numbers and limits (context windows, prices, rate-limit tiers, dates, sizes), and answers two questions with fixed rules:

1. **What changed since last week?** Facts added, removed or changed, page by page.
2. **Do two pages state different numbers for the same model?** If so, it is listed as a *possible inconsistency, needs human check*. The tool never says which page is right, and never says anything is wrong. Pages can differ on purpose (another plan, tier, or version), and a human has to look.

Why: builders copy prices and limits from the docs into budgets and code. A weekly, dated, public record of what the docs said lets anyone see when a number moved, and gives the docs team a short list of places to look.

The reports are plain Markdown in [reports/](reports/), one per week. A one-line history is in [CHANGELOG.md](CHANGELOG.md).

<!-- LATEST:START -->
## Latest run

- Snapshot **2026-12-14**, fetched 2026-12-14 21:14:48 JST.
- 39 of 39 pages reached, 1191 facts extracted.
- Since 2026-12-07: 72 added, 16 removed, 4 changed, 2 reworded with the same numbers; 35 pages with new text.
- Possible inconsistencies between pages (need human check): 0 of 63 comparable model attributes.
- Full report: [reports/2026-12-14.md](reports/2026-12-14.md).
<!-- LATEST:END -->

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

```
git clone https://github.com/proofgauge/xai-docs-watch
cd xai-docs-watch
PYTHONPATH=src python -m xai_docs_watch run
```

Python 3.9 or newer, standard library only. It sends one request per listed page (about 40) and writes `snapshots/`, `reports/`, the "Latest run" block above and `CHANGELOG.md`. Tests: `PYTHONPATH=src python -m unittest discover -s tests`.

## How the pages are fetched

The Grok docs publish every page as Markdown when `.md` is added to its URL (this is stated in the site's [llms.txt](https://docs.grok.com/llms.txt)). Those Markdown pages are what this tool reads. Old `docs.x.ai` links answer with a redirect to `docs.grok.com`, so the list uses the new address. If a page cannot be fetched in a given week, it is skipped for that week and **not** reported as removed.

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

ページ全文は保存しません（著作権のため）。保存するのは短い文、数値、URL、ページのハッシュだけです。ルールと限界は [docs/METHOD.md](docs/METHOD.md) に書いています。xAIとは無関係の個人プロジェクトで、MITライセンスです。
