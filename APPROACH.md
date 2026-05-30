# Fly Fairly — Airport Search · Approach Memo

*One page. Grading axes: judgment · LLM fluency · craft. Code lives in this repo; this memo defends the calls.*

---

### TL;DR

A deterministic, in-memory ranked search over **3,277 commercial airports** distilled from OurAirports' 85k rows. No LLM at runtime — the dataset fits in ~10 MB of RAM and every ranking rule is auditable Python. The LLM did its work *offline*, as a proposer of aliases and localized names that a human/test gate then validated. **64/64 golden eval cases pass**, and the harness compares every case against a naive-substring baseline so the win is provable, not asserted.

---

### 1 · Where the data came from and what I did to it

[OurAirports](https://ourairports.com/data/) (public domain, daily-updated) — three CSVs: `airports.csv` (85k), `countries.csv` (ISO2 → name, for subtitles), `regions.csv` (ISO region → "Hawaii", "Ontario", "Bali" — **this is what makes state/region rollup work**). I dropped `frequencies`, `comments`, `runways`, `navaids` as zero search value.

**Prune:** keep rows where `iata_code` is set **AND** `type ∈ {large, medium}` **AND** `scheduled_service = yes`. That kills heliports (−23k), small airports (−42k), closed (−13k), seaplane/balloon bases, and large/medium fields with no commercial service — exactly the "most airport databases are junk" problem. 85,484 → **3,277**.

**Curated metadata layer** (137 of 3,277 carry overrides) owns only the fields that need human judgment: `city` (OurAirports' `municipality` is legally right but search-wrong — BRU is "Zaventem", STN is "London, Essex"), `aliases` (Bali→DPS, Heathrow→LHR, Bombay→BOM), `names` (CJK/Arabic/Cyrillic), `metro` membership, `popularity` tier, and `force_include` (LOZ, London-KY, for the disambiguation case). Precedence is explicit in `ingest.py`: when OurAirports fixes a name upstream it flows through automatically; overrides only win on the fields they claim.

### 2 · Search approach — what I evaluated, why this one

Considered: (a) hosted index (Typesense/Meilisearch/Elastic), (b) LLM-at-runtime, (c) a custom in-memory ranked index. **Chose (c).** At 3.3k records a hosted index is operational overhead with no payoff; an LLM per keystroke adds latency, cost, and non-determinism to the one box users expect to be instant and predictable. The whole corpus is dicts in RAM, queries return in <100 ms, and every decision is readable.

The pipeline runs **all lookup paths in parallel and merges**, rather than `if code → elif name → …`, because real queries match multiple paths at once ("PAR" is a plausible IATA *and* a metro *and* a prefix of "Paris"). Paths feed a **strict score-floor contract**: IATA exact (1000) > ICAO/metro (950) > non-Latin exact (850) > city (800) > alias (770) > airport name (700) > subdivision (650) > country (500) > **any fuzzy (≤300)**. *Any exact hit beats every fuzzy hit*; popularity only adds 0–40, never enough to cross a tier. Fuzzy uses **length-banded edit budgets** (5-char query → 1 edit) plus a **position multiplier** (prefix 1.5× / word-start 1.3× / mid-substring 0.85×) — that combination is what lets `Londn`→London while stopping `Bali`→`Balikpapan` and `Florida`→`La Florida`.

### 3 · Which LLMs/tools and why

**Claude (Claude Code), in-session, throughout.** Used for: scaffolding the package, drafting the ranking contract, and generating the `overrides_llm.json` enrichment pass (city renames, historical names, tourism aliases, exonyms). I did **not** use it at runtime. The split file design — hand-typed `overrides.json` (trusted, wins conflicts) vs `overrides_llm.json` (medium trust, additive, each entry carries a `_reason`) — is the whole LLM-fluency thesis in one artifact: *LLM proposes, deterministic check validates.*

### 4 · Prompt iteration log — what failed, what worked, what surprised me

- **"Generate aliases for the top 200 airports"** → too broad; output mixed confident facts with confident fabrications and no provenance. **Fix:** require a `_reason` field per entry and constrain scope to *additive* aliases on IATAs that already exist. Made every row auditable in seconds.
- **"Write the ranker"** first draft indexed every field into one fuzzy pool and sorted by WRatio — the brief's "index every field and hope" anti-pattern. It surfaced La Florida for Florida. **Fix:** separate exact-match tiers from fuzzy, and add the position multiplier so substring location matters.
- **Surprise:** the model was *better* at endonym/exonym pairs (Köln/Cologne, München/Munich, Roma/Rome) and recent renames (Aurangabad→Sambhajinagar, 2023) than I expected — genuinely useful long-tail it would have taken hours to compile by hand.

### 5 · Build vs buy vs fake

- **Built (real code):** the prune pipeline, the ranking/disambiguation engine, normalization (NFKD fold for Latin, preserve for non-Latin), metro expansion, region rollup, same-name annotation, the FastAPI + the eval harness.
- **Bought:** OurAirports (data), `rapidfuzz` (edit-distance primitive only — the *ranking* on top is mine), FastAPI/pydantic.
- **Faked / deliberately bounded:** localized names cover the **137 top-tier airports**, not all 3,277 (the rest are searchable in English + CSV name + city) — this is "more curation, not more code." `force_include` for LOZ is a one-off to satisfy the brief's London-KY case. No live flight/schedule data.

### 6 · Where the LLM was wrong and how I caught it

- It proposed treating "Bali" as a fuzzy match — which reaches Balikpapan (BPN). Caught by the **golden case `must_not_include_top1: BPN`**; fixed by making Bali an explicit alias and tightening the short-query edit band.
- It suggested aliases for an IATA spelled with a typo'd code — `ingest.py` silently drops override keys that don't match a real airport, so the bad entry never shipped; the missing alias showed up as a failing golden case.
- General defense: **nothing the LLM proposes reaches runtime without either a human reading the `_reason` or a golden case asserting the behavior.** The model is never the final authority.

### 7 · How I'd evaluate this in production

- **Offline:** the golden set (64 cases today) is the regression gate — `eval.runner` exits non-zero below 90% pass, and prints a **naive-substring baseline column** so every PR shows the delta over the dumb approach. CI-ready.
- **Online metrics:** zero-result rate (the #1 silent failure — "Hawaii returns nothing"), null-to-click rate, **rank of the clicked result** (MRR/NDCG), and query→booking funnel by query class (code / city / region / non-Latin / typo).
- **Failure modes I actually hunted:** state-vs-fuzzy-name collisions (Florida/La Florida), short-query over-correction (Bali/Balikpapan), city-vs-municipality gaps (Brussels/Zaventem, Manama), code/name asymmetry (TUL↔Tulsa), multi-airport metros (LON ≠ one airport), accent equivalence (Sao Paulo/São Paulo), and non-Latin exact (東京/北京/서울/دبي).

### 8 · What I'd do differently with more time — and what I'd push back on

**More time:** (1) **Click-through learning** — replace the static popularity tier (the single biggest source of ties) with a model trained on real selections. (2) **Wikidata validation pipeline** for every LLM-proposed alias before merge, so enrichment scales past 137 airports safely. (3) **Geographic biasing** — a user in Tokyo typing "S" wants SIN/SEL before SCL/SFO. (4) **Prefix trie** for true type-ahead p99.

**Push-back:** "Fix Search" is graded against your v1, but the *real* win is owning the **curation + eval loop**, not the matching algorithm — the algorithm is a weekend; the golden set and the alias-validation pipeline are the durable asset. I'd also challenge shipping multilingual coverage for only 137 airports as "done" — it's honest for a take-home, but in production the long-tail localized names are exactly where international conversion leaks, so I'd want that prioritized over any further ranking polish.
