"""
Ingest OurAirports CSVs and merge with the curated overrides into a final
data/curated/airports.json that the runtime loads.

Inputs (in data/raw/):
  airports.csv     OurAirports main dataset. ~85k rows, of which ~4k are
                   commercial-scheduled-service airports we care about.
  countries.csv    iso_country (2-letter) → display name. Resolves "GB" →
                   "United Kingdom" so the UI can show real country names.
  regions.csv      iso_region (e.g. "US-HI") → display name. This is what
                   makes "Hawaii" / "Ontario" / "Bali" subdivision rollup
                   possible — without it we'd only have "US-HI" as the
                   region key, which nobody types.

Curated inputs (in data/curated/):
  overrides.json   Per-IATA metadata (aliases, localized names, metro
                   membership, popularity tier overrides, city overrides
                   where OurAirports' municipality is wrong for search).
  metros.json      Multi-airport metro groupings. OurAirports doesn't
                   model these — we own this list.

Filter:
  Include a row IF
      iata_code is non-empty
      AND ( type IN {large_airport, medium_airport}
            AND scheduled_service = 'yes' )
      OR iata_code is in overrides with force_include = true
  This drops heliports, seaplanes, military, closed airports, and small
  airports with no commercial service — exactly the "junk" the brief warns
  about. force_include lets us keep critical disambiguation cases (LOZ,
  London Kentucky) that would otherwise be filtered.

Merge rules per field:
  iata           CSV (must match override key)
  icao           CSV (ident column)
  name           CSV
  city           override.city > CSV.municipality
  country        CSV.iso_country
  country_name   countries.csv lookup
  subdivision    regions.csv lookup keyed by CSV.iso_region
  metro          override.metro (CSV has no concept)
  popularity     override.popularity > default_for_type
                 (large=2, medium=1, else 0)
  aliases        override.aliases
  names          override.names (localized scripts)

Output: data/curated/airports.json
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CURATED = ROOT / "data" / "curated"

ALLOWED_TYPES = {"large_airport", "medium_airport"}
DEFAULT_POPULARITY = {"large_airport": 2, "medium_airport": 1}


def load_countries() -> dict[str, str]:
    """iso2 → country name. ~250 rows."""
    out: dict[str, str] = {}
    with open(RAW / "countries.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["code"]] = row["name"]
    return out


def load_regions() -> dict[str, str]:
    """iso_region (e.g. 'US-HI') → region name. ~4k rows."""
    out: dict[str, str] = {}
    with open(RAW / "regions.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[row["code"]] = row["name"]
    return out


def load_overrides() -> dict[str, dict]:
    """Load both hand-curated overrides and LLM-proposed overrides, merging.

    Trust order (highest first):
      1. overrides.json       — hand-curated, human-reviewed
      2. overrides_llm.json   — LLM-proposed, additive

    Merge semantics:
      - Hand-curated entries always win on conflicting IATAs (LLM entry is
        logged + skipped for that IATA).
      - Both files use the same per-IATA schema (aliases, names, metro, ...).
      - Keys starting with "_" (metadata, reasons) are stripped at load time.
    """
    hand = json.loads((CURATED / "overrides.json").read_text(encoding="utf-8"))
    hand = {k: _strip_meta(v) for k, v in hand.items() if not k.startswith("_")}

    llm_path = CURATED / "overrides_llm.json"
    if not llm_path.exists():
        return hand

    llm = json.loads(llm_path.read_text(encoding="utf-8"))
    llm = {k: _strip_meta(v) for k, v in llm.items() if not k.startswith("_")}

    conflicts = sorted(set(hand) & set(llm))
    if conflicts:
        for iata in conflicts:
            print(f"  NOTE: hand-curated override for {iata!r} wins over LLM proposal")

    merged = {**llm, **hand}  # hand on top → hand wins
    return merged


def _strip_meta(d: dict) -> dict:
    """Remove `_*` keys (reasons, metadata) before merging into the schema."""
    return {k: v for k, v in d.items() if not k.startswith("_")}


def iter_csv_airports() -> Iterable[dict]:
    with open(RAW / "airports.csv", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def build_airports(
    countries: dict[str, str],
    regions: dict[str, str],
    overrides: dict[str, dict],
) -> tuple[list[dict], Counter]:
    """Filter + merge. Returns (airports list, stats counter)."""
    stats: Counter = Counter()
    out: list[dict] = []
    seen_iatas: set[str] = set()

    for row in iter_csv_airports():
        stats["raw_total"] += 1
        iata = (row.get("iata_code") or "").strip()
        atype = row.get("type", "")
        sched = row.get("scheduled_service") == "yes"
        ovr = overrides.get(iata, {})

        passes_filter = (
            iata
            and atype in ALLOWED_TYPES
            and sched
        )
        force = ovr.get("force_include") is True

        if not (passes_filter or force):
            stats[f"dropped_{atype or 'unknown'}"] += 1
            continue
        if not iata and force:
            # Override forced inclusion but no IATA — skip; without an IATA
            # we have no stable key to look up the airport.
            stats["dropped_no_iata"] += 1
            continue
        if iata in seen_iatas:
            # Duplicate IATA in source data — keep the first, count it
            stats["dropped_duplicate_iata"] += 1
            continue
        seen_iatas.add(iata)

        country = row["iso_country"]
        country_name = countries.get(country, country)
        subdivision = regions.get(row.get("iso_region", ""), None)

        record = {
            "iata": iata,
            "icao": (row.get("ident") or "").strip() or None,
            "name": row["name"].strip(),
            "city": (ovr.get("city") or row.get("municipality") or "").strip() or None,
            "country": country,
            "country_name": country_name,
            "subdivision": subdivision,
            "metro": ovr.get("metro"),
            "popularity": ovr.get("popularity", DEFAULT_POPULARITY.get(atype, 0)),
            "aliases": ovr.get("aliases", []),
            "names": ovr.get("names", {}),
        }
        out.append(record)
        stats["kept"] += 1
        if ovr:
            stats["kept_with_override"] += 1
        if force:
            stats["kept_via_force_include"] += 1

    # Sanity: every override should have produced exactly one airport.
    override_iatas = set(overrides.keys())
    missing = sorted(override_iatas - seen_iatas)
    if missing:
        stats[f"overrides_without_csv_match"] = len(missing)
        for m in missing:
            print(f"  WARN: override for {m!r} but no matching airport in CSV")

    return out, stats


def main() -> None:
    print("Loading reference data...")
    countries = load_countries()
    regions = load_regions()
    overrides = load_overrides()
    print(f"  countries: {len(countries)}, regions: {len(regions)}, overrides: {len(overrides)}")

    print("Filtering + merging airports.csv...")
    airports, stats = build_airports(countries, regions, overrides)

    print("\n=== ingest stats ===")
    for k, v in sorted(stats.items()):
        print(f"  {k}: {v}")

    out_path = CURATED / "airports.json"
    out_path.write_text(json.dumps(airports, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {len(airports)} airports to {out_path}")


if __name__ == "__main__":
    main()
