# Web Search Golden Evals — State of the Benchmark

_Status: working pilot, June 2026 · pipeline code Apache-2.0 · public splits CC-BY-4.0_

This document explains what the web-search golden-evals benchmark is, what the
current data shows, and what remains to build before it can rank vendors in
public. It is written so a newcomer can understand the instrument and a
contributor can see exactly where to push next.

---

## 1. What this benchmark is

A **golden eval** is a query whose correct answer is a **fact, not a judgment** —
established and frozen before any vendor is queried. Every row carries:

- a natural-language **query**,
- an **equivalence class** of golden URLs (one canonical answer + verified mirrors),
- a **truth token** (CVE ID, Federal Register doc number, SEC accession) that must
  appear in the fetched page,
- an **authoritative timestamp** from the source of truth,
- a **stratum** and a deterministic **public/holdout split**.

Scoring is **deterministic set membership** after URL normalization — no LLM judge,
no human in the loop. A row counts as a hit for a vendor iff a returned/extracted
URL (or its token) matches the equivalence class.

### Two primitives

| Primitive | Question it asks | Status |
|---|---|---|
| **web_extraction** | Given a golden URL, does the vendor's extraction preserve the truth token? | **Live, measured** |
| **web_search** | Given the query, does the vendor return a golden URL in its top-k? | Harness + correctness mechanisms built & smoke-tested; blocked on **sentinel** for honest miss attribution before a public run |

Everything below is from the **web_extraction** primitive, which is where the live
vendor keys have been exercised.

---

## 2. Current dataset (pilot)

| Field | Value |
|---|---|
| Golden rows | **150** |
| Sources | Federal Register = 100, NVD CVE = 25, SEC EDGAR = 25 |
| Strata | `fresh` only (4 of 5 strata still empty) |
| Split | 105 public / 45 holdout — **exact 30.0% quota per stratum** |
| Equivalence classes with a verified mirror | **99 / 150** |
| Freshness | all rows < 2 weeks old at probe time |

The dataset is grown by a **registry-delta pump** (SEC EDGAR, Federal Register, NVD,
GitHub Releases) — new filings/documents/vulns arrive with an authoritative URL and
timestamp, so golden-row construction is a stream, not a hand-curation cost. The
"SoS" (Secretary-of-State) stratum is deferred: no clean APIs, no stable timestamps.

---

## 3. Current results — web_extraction (n = 150, audited)

**Leaderboard — token survival** (does the truth token survive the vendor's extraction):

| Vendor | Survival | 95% Wilson | n |
|---|---|---|---|
| firecrawl | 100.0% | [97.5%, 100.0%] | 150 |
| jina | 100.0% | [97.5%, 100.0%] | 149 |
| tavily | 99.3% | [96.3%, 99.9%] | 150 |
| exa (live) | 33.3% | [26.3%, 41.2%] | 150 |
| _apify_ | _insufficient coverage (n=6), not ranked_ | | |

The headline number alone is misleading, which is the whole point of the next two cuts.

**Survival by canonical token depth** — where the token sits on the *source-of-truth*
page (title-zone ≤500 chars vs deep-body >500). Deep-body is the honest discriminator;
a snippet/title-only extractor cannot fake it:

| Vendor | title-zone (n=50) | **deep-body (n=100)** | median chars |
|---|---|---|---|
| firecrawl | 50/50 | **100/100** | 12,990 |
| jina | 50/50 | **99/99** | 9,201 |
| tavily | 49/50 | **100/100** | 10,280 |
| exa (live) | 50/50 | **0/100** | 1,199 |

**Why misses happen** — a miss from an anti-bot wall is a different capability gap
than extracting real content that lacked the token:

| Vendor | blocked | token_absent | empty |
|---|---|---|---|
| exa (live) | **98** | 0 | 2 |
| tavily | 0 | 1 | 0 |

**Separability (McNemar, paired):** firecrawl, jina, tavily are mutually **not
separable** (p≈1.0 — a genuine three-way tie at the top); all three are separable
from exa at p < 0.0001. **Flip rate** across 3 reps: 0% for the top three (deterministic
on this stratum).

---

## 4. The finding — and why it took rigor to get right

Exa scores 0/100 on Federal Register but 25/25 on NVD and SEC. That gap was explained
**three different ways**, and only instrumentation could distinguish them:

1. **"Index freshness lag"** — refuted: forcing a live crawl (`livecrawl=always`)
   returns byte-identical output to the cached mode.
2. **"Extraction truncates before deep tokens"** — partially real (FR tokens *are* deep,
   median offset 3,491 vs 35 for CVE IDs) but not the cause here.
3. **Anti-bot blocking** — the actual cause: Exa's crawler receives Federal Register's
   "Request Access" interstitial (1,199 chars), so it never sees the document. The
   miss-reason table shows 98/100 FR misses are `blocked`, 0 are `token_absent`.

**The lesson is baked into the harness:** report deep-body survival, classify misses
(blocked / token_absent / empty), and always run live-vs-cached before attributing a
gap to "freshness." The gap is real and meaningful — it measures **anti-bot evasion**,
not freshness or extraction quality. Naming it correctly is the difference between a
benchmark and a rumor.

---

## 5. What is trustworthy today

These invariants are enforced by code and verified on every run:

- **Deterministic scoring** — set membership, no judge. (`src/probe/extract`, `src/shared/urls.py`)
- **Audited denominators** — every golden row reconciled: probed / liveness-excluded /
  not-probed. Nothing silently dropped. (report §2)
- **Exact-quota split** — 70/30 per stratum, deterministic via `HMAC(salt, row_id)`,
  salt never shipped, holdout excluded from published snapshots. (`src/split`)
- **Truth checked at use** — a liveness gate re-verifies each token before a probe batch;
  a failing row is excluded for *all* vendors, never charged as a miss. (`src/probe/scoring.py`)
- **Verified mirrors** — a redirect/alias joins an equivalence class only after passing
  the same token check on the same registrable domain. (`src/verify`)
- **Per-domain fetch UA** — SEC's mandated `name email` UA vs a browser UA elsewhere;
  transient 5xx retried. (`src/verify/fetcher.py`, `src/shared/http.py`)

26 unit tests cover split determinism/quota, URL normalization (incl. AMP), the no-leak
rule, token-in-main-content, the McNemar sizing math, query-form construction, and search
miss/promotion logic.

---

## 6. The web_search instrument — ranking-specific decisions (implemented)

Extraction validated the *harness*; ranking has four risks that never appear in extraction
(you hand the vendor the URL). All four now have a code mechanism + tests; none has run at
public scale yet.

1. **Mirror coverage is the whole game.** A vendor that returns `govinfo.gov` instead of
   `federalregister.gov`, or `cve.org` instead of `nvd.nist.gov`, is *correct*. With only
   ~66% of rows carrying a verified mirror, unanticipated mirrors would be false-miss
   generators. **Decision:** at scoring time, any returned URL whose page holds the truth
   token is **auto-promoted** into the equivalence class (cross-domain allowed) and written
   to the **adjudication log** — never scored as a miss. (`scoring.find_promotions`,
   `probe/main.py`, `data/adjudication.jsonl`)

2. **Query form is the search analog of token depth.** A query containing the identifier
   ("CVE-2026-12345 details") is navigational and saturates every vendor — the title-zone
   trap again. **Decision:** every row carries `query_variants` — **`token_in_query`** (easy)
   and **`descriptive`** (no identifier; the honest discriminator, and the default). The
   leaderboard stratifies on form. (`probe/queries.py`)

3. **A miss has distinct causes.** **Decision:** classify each miss as `ranked_below_k`
   (correct URL returned but past k), `mirror_not_in_class` (promoted), or `not_found`.
   `not_found` **cannot** be split into "not indexed" vs "ranked deeper than our result
   depth" without the **sentinel** instrument — so honest miss attribution makes sentinel a
   *prerequisite* for a public search run, not a parallel track.

4. **k and normalization are pinned.** `hit@1` and `hit@5`, **k fixed per snapshot**.
   AMP variants normalize to canonical; redirect chains resolve to the final URL (in verify
   and in the promotion fetch); doc-vs-PDF are **not** normalized equal — a PDF that holds
   the token is admitted via promotion + adjudication instead. (`shared/urls.py`,
   unit-tested)

A live smoke (Brave, descriptive form, Federal Register rows) exercises the full path: hit@1/5,
first-correct rank, the miss taxonomy, and the promotion hook, deterministic across reps.

---

## 7. Known limits of the current pilot

| Limit | Impact | Tracked fix |
|---|---|---|
| Only the `fresh` stratum exists | No navigational / long-tail / **sentinel** / SoS coverage | §8 step 2 |
| Single-source discrimination | Deep-body signal rests entirely on Federal Register | §8 step 3 |
| Title-zone sources saturate | NVD + SEC give every vendor ~100% — no separation | §8 step 1 |
| Single-pass verification | The 2-fetch ≥6h-apart guarantee is bypassed in pilot mode | §8 step 4 |
| web_search not run at scale | Mechanisms built (§6); blocked on sentinel for honest misses | §8 step 5 |
| n is small for fine gaps | 150 rows; fine vendor gaps need the pilot-derived `n` | §8 step 6 |

---

## 8. Roadmap to a publishable benchmark

**Step 1 — Make depth the metric, not a footnote.**
Report **deep-body survival** (extraction) and **descriptive-form hit@k** (search) as the
primary scores; down-weight or rotate title-zone / token-in-query rows. A vendor must not
score by lifting a title/snippet token or being handed the identifier.

**Step 2 — Stand up the sentinel instrument (now a prerequisite, not a parallel track).**
Bench-published pages with a known publish time measure index-freshness lag — the project's
headline thesis — **and** are the only way to split a search `not_found` into "not indexed"
vs "ranked deeper than k". Until sentinel (or a per-vendor direct URL-lookup probe) exists,
a public search run would misattribute freshness lag as accuracy — exactly the Exa mistake.
Then hand-curate **navigational** and **long-tail** rows; re-enable **SoS** only if a stable
source appears.

**Step 3 — Diversify deep-token sources.**
The deep-body / hard-query signal rests on Federal Register alone. Add more sources whose
truth token sits deep in the body so neither metric is single-source.

**Step 4 — Production-grade verification.**
Switch from `--single-pass` to **2-pass verify (≥6h apart)** and keep `--reps 3` so the
6h-gap guarantee and the published flip rate hold for a release snapshot.

**Step 5 — Run web_search at scale (after step 2).**
The ranking mechanisms are built and smoke-tested (§6): mirror auto-promotion, query-form
stratification, miss taxonomy, pinned k. Search discordance will be far higher than
extraction's (vendors genuinely disagree on ranking), so size with step 6 and expect a
larger cohort for fine gaps.

**Step 6 — Size the cohort from a pilot, not a round number.**
McNemar's required `n` scales as **discordance / gap²**. Measure real discordance on a
pilot (`src/reporting/stats.py: required_n`) and let it set the cohort size — do not
assume n=500. Where the test can't separate vendors, publish a **tied-rank band** (as the
current three-way extraction tie already does).

**Step 7 — Accountability wrapper.**
Right-of-reply window for vendors, the **adjudication log** (already populated by mirror
promotions) for edge-case rulings, CC-BY-4.0 public split with schemas + scoring docstrings,
holdout withheld so tuning-to-public shows.

---

## 9. How to reproduce

```bash
cp .env.example .env            # fill keys; openssl rand -hex 32 -> HMAC_SALT
make install && make test       # 26 invariant tests

python -m src.cli pump  --source all --days 12 --limit 100
python -m src.cli verify --single-pass          # 2-pass (drop the flag) for production
python -m src.cli split                         # exact-quota 70/30 per stratum
python -m src.cli reslice                        # assign/refresh slice tags (no refetch)

# web_extraction
python -m src.cli extract --split all --vendor firecrawl,jina,tavily,exa_live --reps 1
python -m src.cli analyze --out reports/snapshot-analysis.md

# web_search (descriptive = honest form; token_in_query = easy form)
python -m src.cli probe   --split all --vendor brave,exa,tavily --form descriptive

# per-slice leaderboards + wins matrix
python -m src.cli slices  --primitive extraction --out reports/slices.md
```

The analysis report regenerates from `data/results/*.jsonl`, so it stays in sync as coverage
grows. Mirror promotions land in `data/adjudication.jsonl`. Freeze a release with
`python -m src.cli snapshot --version vX`.

---

## 10. Stage 2 — slicing (implemented)

A single leaderboard ("Vendor A is #1") is less useful and less credible than a per-intent
one ("Firecrawl wins government_registry, Exa wins semantic docs, Brave wins broad
freshness"). A **slice** is a cross-cutting intent tag, orthogonal to `stratum` (difficulty)
and `source` (registry). Vocabulary (`src/slices.py`): `government_registry`,
`company_lookup`, `technical_docs`, `docs_lookup`, `fresh_news`, `b2b_tools`,
`local_regional`, `pricing_pages`, `long_tail`, `citation_needed`.

**Assignment is deterministic and frozen with the row** — source defaults plus conservative
content rules, no model, no fetch, so it is reproducible and auditable. A row may carry
several slices (an SEC filing is `government_registry` + `company_lookup` + `citation_needed`).

**Reporting** (`gev slices`) emits a per-slice leaderboard and a **wins matrix** that names a
winner only when its Wilson interval clears the runner-up's — otherwise a **TIE band** plus an
**Excluded** column (who loses that slice). Even before any single-winner slice exists, the
matrix already discriminates: in the current pilot Exa **ties** on `company_lookup` (SEC) and
`technical_docs` (NVD) but is **excluded** from `government_registry` / `citation_needed`
(Federal Register anti-bot block). Single-winner slices need more diverse vendors/sources and
the search primitive.

**To target a new slice:** add a source that produces it (map it in `slices.SOURCE_SLICES`) or
add a content rule, then `gev reslice`. Examples to fill the empty slices: a docs/specs source
→ `technical_docs`/`docs_lookup`; a newsroom/press-release feed → `fresh_news`; a
vendor-pricing crawl → `pricing_pages`; a company directory → `company_lookup`/`b2b_tools`.

---

## 11. Stage 3 — private evals (the product)

Once the public per-slice benchmark has traffic, the monetizable offer is **"run this against
your exact use case."** The harness already supports it: a private eval is the same pipeline
pointed at a customer-supplied row set (their queries, their sources, their slice of interest),
scored with the same deterministic contract and the same audited denominators — just on a
holdout the public never sees.

Questions it answers directly:

- _"Which search API should my AI SDR use?"_ → a `company_lookup` / `b2b_tools` private slice.
- _"Which vendor finds companies using Snowflake?"_ → a custom source + `company_lookup` slice.
- _"Which enrichment API has best recall for Series A SaaS?"_ → custom golden rows, hit@k recall.
- _"Which source has the lowest hallucination rate for cited answers?"_ → `citation_needed`
  slice with the truth-token gate as the hallucination check.

Nothing new is needed in the engine — private evals are a slice + a source + a private split.
That is the payoff of building the slicing dimension into the row contract rather than bolting
it onto the report.
