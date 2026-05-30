# Fly Fairly — Airport Search

A working prototype of an airport search system that handles IATA codes, city
names, country/state rollups, tourism aliases, typos, accents, exonyms,
multi-airport metro codes, same-name disambiguation, and non-Latin scripts
(Chinese, Japanese, Korean, Arabic, Cyrillic, …).

Data comes from [OurAirports](https://ourairports.com/data/) — 85k raw rows
filtered to 3,277 commercial-scheduled airports — augmented with a curated
metadata layer (aliases, localized names, metro membership, popularity
tiers, and a small set of overrides where OurAirports' fields are wrong for
search).

**64/64 golden eval cases pass — 100%.**

---

## 1 · Quick start

Requires Python 3.9+.

```bash
# from project root
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# the final airports.json is checked into the repo, so no need to rebuild;
# but if you want to regenerate from scratch:
.venv/bin/python scripts/build_data.py   # writes overrides.json + metros.json
.venv/bin/python scripts/ingest.py        # merges with data/raw/*.csv → airports.json

# run the golden eval — prints a pass/fail table with a baseline column
.venv/bin/python -m eval.runner

# run unit + integration + golden tests
.venv/bin/python -m pytest -v

# start the API + UI
.venv/bin/uvicorn flyfairly.api:app --reload
# then open http://127.0.0.1:8000 in a browser
```

Or, using the Makefile:

```bash
make install
make data      # build-overrides + ingest
make eval
make test
make serve
```

### Refreshing OurAirports data

The CSVs in `data/raw/` are a snapshot. To pull a fresh version:

```bash
curl -L -o data/raw/airports.csv  https://davidmegginson.github.io/ourairports-data/airports.csv
curl -L -o data/raw/countries.csv https://davidmegginson.github.io/ourairports-data/countries.csv
curl -L -o data/raw/regions.csv   https://davidmegginson.github.io/ourairports-data/regions.csv
make data
make eval
```

## 2 · Where the data came from

Source: [OurAirports](https://ourairports.com/data/) — public-domain, daily-updated.

| File | Rows | Why we use it |
|---|---:|---|
| `airports.csv` | 85,484 | The base list. Carries IATA, ICAO, name, type, `scheduled_service` flag, municipality (city), iso_country, iso_region. |
| `countries.csv` | 249 | Resolves `iso_country` codes (`GB`, `JP`) to display names (`United Kingdom`, `Japan`) shown in result subtitles. |
| `regions.csv` | 3,982 | Resolves `iso_region` codes (`US-HI`, `CA-ON`, `ID-BA`) to display names (`Hawaii`, `Ontario`, `Bali`). **This is the dataset that makes state/province/region rollup queries work.** |

Datasets explicitly skipped: `airport-frequencies.csv` (radio frequencies — no
search value), `airport-comments.csv` (English-only, noisy), `runways.csv`
(marginal — `type` + `scheduled_service` already prune adequately), and
`navaids.csv` (navigation aids, irrelevant to passenger search).

### The pipeline

```
data/raw/airports.csv ────┐
data/raw/countries.csv ───┼──► ingest.py ──► data/curated/airports.json
data/raw/regions.csv ─────┘         ▲          (3,277 final records)
                                    │
                            overrides.json ◄── scripts/build_data.py
                            metros.json
```

**Filter** (in `ingest.py`):

```
include row IF
    iata_code is non-empty
    AND type IN {large_airport, medium_airport}
    AND scheduled_service = "yes"
OR iata_code is in overrides.json with force_include = true
```

Effect on raw data:

```
raw_total                 85,484
  dropped_heliport       -23,040
  dropped_small_airport  -42,648
  dropped_closed         -13,194
  dropped_seaplane_base   -1,263
  dropped_balloonport        -61
  dropped_large_airport      -21  (no scheduled service)
  dropped_medium_airport  -1,980  (no scheduled service)
  ─────────────────────────────
  kept                     3,277
  (of which 137 carry curated overrides)
  (1 force-included: LOZ, London Kentucky)
```

### The LLM enrichment layer (`data/curated/overrides_llm.json`)

The ingest pipeline reads **two** override files and merges them, with
hand-curated winning on conflicts:

| File | Source | Trust | Wins on conflict? |
|---|---|---|---|
| `overrides.json` | Hand-typed | High | Yes |
| `overrides_llm.json` | LLM-proposed (one-time pass) | Medium | No |

Why split: LLMs are excellent at suggesting city renames (Aurangabad →
Sambhajinagar in 2023, Trivandrum → Thiruvananthapuram), historical names
(Rangoon, Leningrad), tourism aliases (Tahiti, Aruba, Crete), and exonyms
(Cologne / Köln). They are also prone to hallucination, so the right
design is *LLM proposes, deterministic check validates*.

For this project iteration 1 was produced by Claude in-session; the file
embeds the `_reason` for each entry so a reviewer can audit the proposal
before trusting it. To run a fresh iteration with a different model, drop
in a replacement `overrides_llm.json` and re-run `make data`. Production
would also gate each entry against Wikidata's `also known as` property
before accepting.

### The curated metadata layer (`data/curated/overrides.json`)

OurAirports gets us 90% of the way there. The remaining 10% needs hand-curated
metadata. Each override entry can carry any subset of:

| Field | Why it's an override, not from CSV |
|---|---|
| `city` | OurAirports has `municipality`, which is right for billing/legal but wrong for search. BRU's municipality is "Zaventem" — users search "Brussels". STN is "London, Essex" — users want "London". |
| `aliases` | Tourism/colloquial names. "Bali" → DPS, "Goa" → GOI, "Heathrow" → LHR, "Newark" → EWR, "Bangalore" → BLR, "Bombay" → BOM. Also non-Latin city names: "دبي" → DXB. |
| `names` | Localized names in CJK, Arabic, Cyrillic, etc. Powers `東京 → HND/NRT` and `希思罗机场 → LHR`. |
| `metro` | OurAirports doesn't model multi-airport metros. We tag each airport with its metro code (LON, NYC, TYO, …). |
| `popularity` | A 0–3 tier override. Defaults: `large_airport` → 2, `medium_airport` → 1. Used as a tie-breaker so LHR beats LOZ when both match "London". |
| `force_include` | Bypasses the commercial-service filter. Only used for LOZ (London-Corbin, Kentucky) which has no scheduled service but is needed for the brief's "London" disambiguation case. |

The merge precedence in `ingest.py`:

```
final.iata          = csv.iata_code                            # must match override key
final.icao          = csv.ident
final.name          = csv.name                                 # full official name; aliases handle short forms
final.city          = override.city ?? csv.municipality
final.country       = csv.iso_country
final.country_name  = countries.csv[csv.iso_country]
final.subdivision   = regions.csv[csv.iso_region]
final.metro         = override.metro
final.popularity    = override.popularity ?? default_for(csv.type)
final.aliases       = override.aliases ?? []
final.names         = override.names ?? {}
```

This separation matters: when OurAirports updates a city's official name or
fixes a typo in an airport name, those changes flow through automatically.
Our overrides only own the fields that genuinely need human judgment.

---

## 3 · How the search works (top to bottom)

A single query runs through the following paths in parallel, each producing
candidate results that are merged and ranked.

```
                    GET /search?q=Londn
                          │
                          ▼
                ┌─────────────────────┐
                │  normalize(q)       │  Latin → lowercase + accent strip
                │                     │  Non-Latin → preserve as-is
                └──────────┬──────────┘
                           │
        ┌──────────────────┼──────────────────┐
        ▼                  ▼                  ▼
┌───────────────┐  ┌───────────────┐  ┌──────────────────┐
│ exact code    │  │ exact name    │  │ region rollup    │
│  iata / icao  │  │  city / alias │  │ subdivision      │
│  metro_code   │  │  airport name │  │ ("Hawaii", …)    │
└───────┬───────┘  │  localized    │  └──────────┬───────┘
        │          └───────┬───────┘             │
        │                  │                     │
        │                  ▼                     │
        │          ┌───────────────┐             │
        │          │ non-Latin     │             │
        │          │ exact match   │             │
        │          │ (CJK, Arabic, │             │
        │          │  Cyrillic, …) │             │
        │          └───────┬───────┘             │
        │                  │                     │
        │                  ▼                     │
        │          ┌───────────────┐             │
        │          │ fuzzy / typo  │             │
        │          │ (only if no   │             │
        │          │  exact hit;   │             │
        │          │  length-      │             │
        │          │  banded)      │             │
        │          └───────┬───────┘             │
        │                  │                     │
        └──────────────────┼─────────────────────┘
                           │
                           ▼
                    merge + dedup
                           │
                           ▼
                ┌──────────────────────┐
                │  disambiguate:       │
                │  • expand metros     │
                │  • build region      │
                │  • annotate clashes  │
                └──────────┬───────────┘
                           │
                           ▼
                    top N → JSON
```

### Ranking contract

Score floors are chosen so the buckets are strictly ordered:

| Match type                | Floor score |
|---------------------------|-------------|
| IATA exact                | 1000        |
| ICAO / metro code exact   | 950         |
| Non-Latin name exact      | 850         |
| City exact                | 800         |
| Alias / localized exact   | 770–780     |
| Airport name exact        | 700         |
| Subdivision (region)      | 650         |
| Country exact             | 500         |
| **Fuzzy (any field)**     | ≤ 300       |

Any exact hit beats every fuzzy hit. Popularity adds 0–40, never enough to
cross tiers. Length-banded typo tolerance prevents `Bali` from typo-matching
`Balikpapan` while still letting `Londn` find `London`.

### Why no LLM at runtime

LLM calls would dominate query latency, introduce non-determinism into a
search box (which users expect to be predictable), and bring API cost into
every keystroke. The whole dataset fits in RAM and every ranking rule is
visible Python, so there's no part of this pipeline an LLM would speed up
or improve. Where an LLM *would* help — generating tourism aliases and
localized names for the long tail — we've done by hand here. See
`scripts/build_data.py`.

---

## 4 · The failure cases — how each one is solved

Cross-reference these with the brief.

| Failure                                | How we solve it                                                                  |
|----------------------------------------|----------------------------------------------------------------------------------|
| `Hawaii` returns nothing               | Subdivision rollup. Each airport carries a `subdivision` field; "Hawaii" matches it and returns a `region` result with HNL/OGG/KOA/LIH/ITO nested. |
| `Bali` matches Balikpapan              | Length-banded typo tolerance (max 1 edit on 4-char query) + `Bali` curated as an explicit alias on DPS. Fuzzy on 4 chars is too tight to reach BPN. |
| `Florida` surfaces Chile               | Subdivision rollup beats fuzzy hits. "Florida" hits the subdivision dict exactly → MIA/MCO/TPA/FLL. SCL (Santiago) is in our dataset but never reached. |
| `Manama` returns nothing               | City name is indexed → BAH directly.                                             |
| `TUL` returns nothing                  | TUL is now a first-class airport in the dataset.                                 |
| `Brussels` ≠ `Zaventem`                | BRU's `city` is "Brussels", `aliases` includes "Zaventem". Both queries hit it.  |
| `Londn` should find London             | Fuzzy with 1-edit budget (length 5 → max_edits=1). Matches `London` city.        |
| `LON` → multi-airport result           | Metro code lookup. Returns the `LON` metro with 5 airports as children.          |
| `London` disambiguation                | Same-name detection. Returns LHR/LGW/STN/LCY/LTN + YXU (Ontario) + LOZ (KY), with subtitles rewritten to subdivision. |
| `東京` → Tokyo                          | Non-Latin exact match against metro's `names.ja` and airports' Japanese names.   |
| `Sao Paulo` == `São Paulo`             | NFKD normalization strips diacritics before matching.                            |

---

## 5 · Eval harness

`data/eval/golden_queries.json` is the source of truth for "did search regress."
64 cases. Each one supports a mini-DSL of expectations:

```json
{
  "query": "Bali",
  "expect": {
    "top_iata": "DPS",
    "must_not_include_top1": "BPN"
  }
}
```

| Expectation key            | Meaning                                                    |
|----------------------------|------------------------------------------------------------|
| `top_iata`                 | First result must equal this IATA                          |
| `top_iata_in`              | First airport result must be one of these                  |
| `top_metro`                | First result must be this metro                            |
| `top_metro_or_iata`        | First result is this metro OR an airport in this metro     |
| `any_iata`                 | At least one of these airports in top 5                    |
| `any_metro`                | This metro appears in top 5                                |
| `must_include_iata`        | All listed airports must be in top 10                      |
| `must_not_include_top1`    | First result must NOT be this airport                      |
| `must_not_include_iata`    | None of these may appear in top 5                          |
| `region_includes_all_of`   | Region rollup must contain all these airports              |

`python -m eval.runner` runs all 64 cases, prints a pass/fail table, and
exits non-zero if the pass rate is below 90% — good for CI.

```
PASSED: 64/64 = 100%
```

---

## 6 · Trying it manually

After `make serve`, open http://127.0.0.1:8000 in a browser. The UI shows the
failure cases as clickable chips. Type anything in the search box — results
update in <100ms.

Or via curl:

```bash
curl 'http://127.0.0.1:8000/search?q=Bali'    | jq
curl 'http://127.0.0.1:8000/search?q=Hawaii'  | jq
curl 'http://127.0.0.1:8000/search?q=LON'     | jq
curl --data-urlencode 'q=東京' -G 'http://127.0.0.1:8000/search' | jq
```

OpenAPI docs are auto-generated at http://127.0.0.1:8000/docs.

---

## 7 · Trade-offs and what we'd do next

**What we deliberately cut:**

- **No LLM enrichment.** The brief allows it; we chose curated data for full
  determinism. With a week we'd use an LLM to *propose* alias candidates and
  then verify each one against Wikidata before adding (the LLM as a proposer,
  never as the final authority). Currently the 137 overrides are hand-typed.
- **No hosted search index.** 3,277 airports fit in ~10 MB of RAM; building
  our own ranker keeps every decision auditable in the Python source. At
  ~50k items Typesense / Meilisearch / Elasticsearch start to win on memory
  and indexing cost.
- **Localized names cover top-tier airports only.** 137 of 3,277 carry
  Chinese / Japanese / Korean / Arabic / Cyrillic names. The remaining 3,140
  are searchable in English + their CSV-provided name + city. Extending
  multilingual coverage is "more curation," not "more code."
- **OurAirports `airport-comments.csv` not mined.** It contains user-
  submitted aliases that could augment our curated list, but the signal is
  noisy and English-biased; a verified Wikidata pipeline would be a better
  next step.

**What we'd build next:**

1. **Click-through learning.** Pop popularity scores into a learned ranking
   model from real selection data. The current static popularity tier is the
   single biggest source of ties.
2. **Prefix index for autocomplete-as-you-type.** Currently we do a full
   pipeline per request; with prefix tries we'd cut p99 by another 5×.
3. **Geographic biasing.** A user in Tokyo searching "S" probably wants
   SIN/SEL/SHA before SCL/SFO. Bias by client IP region.
4. **Schedule-aware filtering.** "Show only airports with flights to JFK"
   — out of scope here but the obvious next layer for a real OTA.

---
