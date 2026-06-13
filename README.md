# GoldenEvals — Web Search & Extraction Benchmark

A **golden-eval benchmark** for the APIs that AI agents now buy mid-task: web **search**
(query → ranked URLs) and web **extraction** (URL → clean content). Answers are **facts, not
judgments** — a CVE ID, a Federal Register document number, an SEC accession — established and
frozen *before any vendor is queried*. Scoring is **deterministic set membership** with a
truth-token check: no LLM judge, no human in the loop.

> The goal is to replace "use the vendor from the tutorial" with **verified, per-slice ground
> truth, exposed where agents actually decide** — and to be honest enough to say "first place is
> a statistical tie" when the data can't separate vendors.

📄 Full methodology & roadmap: **[`docs/BENCHMARK.md`](docs/BENCHMARK.md)**

---

## Why this exists

- **Agents buy APIs with no evidence.** The corpus those decisions draw on today is vendor
  marketing and training-data folklore. This replaces it with measured ground truth.
- **It measures what a prior can't.** *This week's* retrievability, *this month's* freshness lag,
  whether a vendor regressed on Tuesday — the zone where static knowledge fails.
- **It's non-backfillable.** Every week the registry pump runs, the timestamped historical series
  becomes something a newcomer can't reconstruct at any price.

---

## What's built

| Piece | Status |
|---|---|
| **Registry-delta pump** (SEC EDGAR, Federal Register, NVD, GitHub Releases) → golden rows as a stream | ✅ |
| **Verification** — truth token in main content, equivalence class + verified mirrors, audited rejections | ✅ |
| **Exact-quota HMAC split** (70/30 per stratum, salt never shipped) | ✅ |
| **web_extraction** primitive — Firecrawl, Jina, Exa, Tavily, Apify (live, measured) | ✅ |
| **web_search** primitive — Brave, Exa, Tavily, SerpAPI, … with mirror auto-promotion + miss taxonomy | ✅ |
| **Slicing** — 10 intent slices, per-slice wins matrix ("X wins docs, Y wins freshness") | ✅ |
| **Reporting** — Wilson intervals, McNemar + tied-rank bands, flip rate, coverage audit | ✅ |
| **Sentinel** index-freshness instrument | ⏳ prerequisite for a public search leaderboard |

30 unit tests cover the scoring contract, split determinism/quota, URL normalization, query
forms, and the search promotion/miss logic.

---

## Headline results (live pilot, June 2026)

**web_search — per-slice hit@5 (descriptive queries, n=90).** Vendors genuinely diverge:

| Slice | Winner / tie | The signal |
|---|---|---|
| **company_lookup** (SEC filings) | 🏆 **Exa** | Exa **88%** vs **0%** for Brave/SerpAPI/Tavily — only vendor that finds the exact filing from a company description |
| government_registry / citation_needed | TIE: Exa, SerpAPI | Exa 77 · Serp 67 · Brave 49 · Tavily 40 |
| technical_docs (NVD) | TIE: Exa, SerpAPI, Tavily | Brave lags (72%) |

That `company_lookup` cell is invisible in an overall leaderboard (Exa 0.77 vs Serp 0.67) — it
only appears **because we sliced**. This is the Stage-3 private-eval pitch in miniature.

**web_extraction — token survival (n=150).** Firecrawl / Jina / Tavily tie at ~100%; **Exa 33%**
— but *not* for the reason it first looked like. The gap was chased through three explanations
(freshness → truncation → **anti-bot blocking**) and only instrumentation settled it: Exa's
crawler hits Federal Register's anti-bot wall (98/100 misses are `blocked`, 0 are
`token_absent`). The benchmark names the gap **anti-bot evasion**, not freshness.

---

## Quickstart

```bash
cp .env.example .env            # fill keys; `openssl rand -hex 32` -> HMAC_SALT
make install && make test       # 30 invariant tests

python -m src.cli pump  --source all --days 12 --limit 100   # registries -> candidates
python -m src.cli verify --single-pass                        # 2-pass (drop flag) for production
python -m src.cli split                                       # exact-quota 70/30 per stratum
python -m src.cli reslice                                     # assign slice tags (no refetch)

# web_extraction
python -m src.cli extract --split all --vendor firecrawl,jina,tavily,exa_live
python -m src.cli analyze --out reports/extraction.md

# web_search (descriptive = honest form; token_in_query = easy form)
python -m src.cli probe   --split all --vendor brave,exa,tavily,serpapi --form descriptive

# per-slice leaderboards + wins matrix
python -m src.cli slices  --primitive search     --out reports/slices-search.md
python -m src.cli slices  --primitive extraction --out reports/slices-extraction.md
```

**Secrets:** all credentials live in `.env`, which is git-ignored. `HMAC_SALT` and the holdout
split are never published. See `.env.example` for the full list (no real keys committed).

---

## Trust guarantees (enforced by code, verified each run)

- **Deterministic scoring** — set membership, no judge.
- **Audited denominators** — every golden row reconciled: probed / liveness-excluded / not-probed.
  Nothing silently dropped.
- **Truth checked at use** — a liveness gate re-verifies each token before a probe batch; a
  failing row is excluded for *all* vendors, never charged as a miss.
- **Mirror auto-promotion** — a returned URL holding the truth token joins the equivalence class
  (cross-domain) and lands in `data/adjudication.jsonl`, instead of scoring a false miss.
- **Honest ties** — a slice names a winner only when its Wilson interval clears the runner-up's;
  otherwise a tie band.

---

## How we continue

The instrument is publishable-grade; the path to a credible public board is laid out in
[`docs/BENCHMARK.md`](docs/BENCHMARK.md) §8. In priority order:

1. **Stand up the sentinel instrument** — *prerequisite* for a public search leaderboard: it's the
   only way to split a search `not_found` into "not indexed" vs "ranked below k", so freshness lag
   isn't misreported as accuracy (the lesson the Exa episode taught).
2. **Fill the empty slices** — add a source per slice and `gev reslice`: a docs/specs feed →
   `technical_docs`/`docs_lookup`; a newsroom feed → `fresh_news`; a pricing crawl →
   `pricing_pages`; a company directory → `company_lookup`/`b2b_tools`.
3. **Diversify deep-token sources** so neither metric rests on Federal Register alone.
4. **Production verification** — 2-pass verify (≥6h apart) and `--reps 3` for the published flip rate.
5. **Size from a pilot** — McNemar's `n ∝ discordance/gap²`; search discordance is high, so a fine-gap
   board needs a bigger cohort. Don't assume n=500.
6. **Stage 3 — private evals.** A customer eval is just *a slice + a source + a private split* on this
   same engine: *"which search API should my AI SDR use?"* → the `company_lookup` slice;
   *"lowest hallucination rate for cited answers?"* → the `citation_needed` slice with the
   truth-token gate as the hallucination check.

---

## Licensing

Pipeline code **Apache-2.0** (`LICENSE`). Published public dataset splits **CC-BY-4.0**
(`LICENSE-DATA`). The HMAC salt and holdout split are never published.
