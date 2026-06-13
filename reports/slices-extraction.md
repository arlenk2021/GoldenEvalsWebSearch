# Per-slice leaderboards — extraction

_A winner is named only when its Wilson interval clears the runner-up's; otherwise a TIE band._

## government_registry  (n≈150)

| Vendor | rate | 95% Wilson | n |
|---|---|---|---|
| firecrawl | 100.0% | [97.5%, 100.0%] | 150 |
| jina | 100.0% | [97.5%, 100.0%] | 149 |
| tavily | 99.3% | [96.3%, 99.9%] | 150 |
| exa_live | 33.3% | [26.3%, 41.2%] | 150 |

**TIE: firecrawl, jina, tavily**

## company_lookup  (n≈25)

| Vendor | rate | 95% Wilson | n |
|---|---|---|---|
| exa_live | 100.0% | [86.7%, 100.0%] | 25 |
| firecrawl | 100.0% | [86.7%, 100.0%] | 25 |
| jina | 100.0% | [86.7%, 100.0%] | 25 |
| tavily | 100.0% | [86.7%, 100.0%] | 25 |

**TIE: exa_live, firecrawl, jina, tavily**

## technical_docs  (n≈25)

| Vendor | rate | 95% Wilson | n |
|---|---|---|---|
| exa_live | 100.0% | [86.7%, 100.0%] | 25 |
| firecrawl | 100.0% | [86.7%, 100.0%] | 25 |
| jina | 100.0% | [86.7%, 100.0%] | 25 |
| tavily | 96.0% | [80.5%, 99.3%] | 25 |

**TIE: exa_live, firecrawl, jina, tavily**

## b2b_tools  (n≈1  ⚠️ thin)

| Vendor | rate | 95% Wilson | n |
|---|---|---|---|
| exa_live | 100.0% | [20.7%, 100.0%] | 1 |
| firecrawl | 100.0% | [20.7%, 100.0%] | 1 |
| jina | 100.0% | [20.7%, 100.0%] | 1 |
| tavily | 100.0% | [20.7%, 100.0%] | 1 |

**TIE: exa_live, firecrawl, jina, tavily**

## pricing_pages  (n≈5  ⚠️ thin)

| Vendor | rate | 95% Wilson | n |
|---|---|---|---|
| firecrawl | 100.0% | [56.6%, 100.0%] | 5 |
| jina | 100.0% | [56.6%, 100.0%] | 5 |
| tavily | 100.0% | [56.6%, 100.0%] | 5 |
| exa_live | 0.0% | [0.0%, 43.4%] | 5 |

**TIE: firecrawl, jina, tavily**

## citation_needed  (n≈150)

| Vendor | rate | 95% Wilson | n |
|---|---|---|---|
| firecrawl | 100.0% | [97.5%, 100.0%] | 150 |
| jina | 100.0% | [97.5%, 100.0%] | 149 |
| tavily | 99.3% | [96.3%, 99.9%] | 150 |
| exa_live | 33.3% | [26.3%, 41.2%] | 150 |

**TIE: firecrawl, jina, tavily**

## Wins matrix

| Slice | n | Winner / tie band | Excluded (loses here) |
|---|---|---|---|
| government_registry | 150 | TIE: firecrawl, jina, tavily | exa_live |
| company_lookup | 25 | TIE: exa_live, firecrawl, jina, tavily | — |
| technical_docs | 25 | TIE: exa_live, firecrawl, jina, tavily | — |
| b2b_tools | 1 | TIE: exa_live, firecrawl, jina, tavily | — |
| pricing_pages | 5 | TIE: firecrawl, jina, tavily | exa_live |
| citation_needed | 150 | TIE: firecrawl, jina, tavily | exa_live |

> No slice yet has a *single* clear winner — every slice resolves to a tie band. The signal so far is **divergence**: a vendor that ties on most slices but is excluded on others. See the 'Excluded' column — e.g. a vendor blocked on one source loses exactly the slices that source dominates, while staying competitive elsewhere. Single-winner slices need more diverse vendors/sources (and the search primitive).
