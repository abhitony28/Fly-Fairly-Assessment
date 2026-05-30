"""Golden eval runner.

Reads data/eval/golden_queries.json, runs each case through the search, and
reports pass/fail per case plus an overall pass rate.

Exit code is 0 if pass rate is at least PASS_THRESHOLD, else 1 (useful for
CI). Threshold defaults to 0.9 — we want at least 90% of golden cases
green before shipping.

Expectations supported (all optional, all checked if present):
  top_iata               first result must be this airport
  top_iata_in            first airport result must be one of these
  top_metro              first result must be this metro
  top_metro_or_iata      first result is a metro with this code, OR an
                         airport that belongs to this metro
  any_iata               at least one of these airports appears in top 5
  any_metro              this metro appears in top 5
  must_include_iata      every listed airport must be in top 10
  must_not_include_top1  first result must not be this airport
  must_not_include_iata  none of these airports may appear in top 5
  region_includes_all_of region/metro result must contain all these airports
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from flyfairly.index import load_index
from flyfairly.models import SearchResult
from flyfairly.search import search

GOLDEN_PATH = Path(__file__).resolve().parent.parent / "data" / "eval" / "golden_queries.json"
PASS_THRESHOLD = 0.90


def check_expectations(results: list[SearchResult], expect: dict) -> tuple[bool, str]:
    if not results:
        return False, "no results"

    airport_results = [r for r in results if r.kind == "airport"]
    top = results[0]
    top_iata = top.iata if top.kind == "airport" else None
    top_metro = top.metro_code if top.kind == "metro" else None

    # ---- top result must equal a specific IATA ----
    if "top_iata" in expect:
        if top_iata != expect["top_iata"]:
            return False, f"top={top_iata or top.kind}, expected {expect['top_iata']}"

    # ---- top airport result must be one of these ----
    if "top_iata_in" in expect:
        first_airport = next((r.iata for r in results if r.kind == "airport"), None)
        if first_airport not in expect["top_iata_in"]:
            return False, f"top airport={first_airport}, expected one of {expect['top_iata_in']}"

    # ---- top result must equal a specific metro ----
    if "top_metro" in expect:
        if top_metro != expect["top_metro"]:
            # Allow region rollup with same name to qualify
            if not (top.kind == "region" and top.name.upper().startswith(expect["top_metro"][:3])):
                return False, f"top={top_metro or top.kind}, expected metro {expect['top_metro']}"

    # ---- top is a metro OR an airport in that metro ----
    if "top_metro_or_iata" in expect:
        wanted = expect["top_metro_or_iata"]
        if top.kind == "metro":
            if top.metro_code != wanted:
                return False, f"top metro={top.metro_code}, expected {wanted}"
        elif top.kind == "airport":
            # Look up metro membership through the children of any expanded
            # metro result. Simpler: re-load index? Pass metro mapping in
            # would be cleaner but for the runner we keep it inline.
            return _check_top_in_metro(top.iata, wanted)
        else:
            return False, f"top kind={top.kind}, expected metro {wanted}"

    # ---- any of these airports in top 5 ----
    if "any_iata" in expect:
        wanted = set(expect["any_iata"])
        found = {r.iata for r in airport_results[:5]} | _collect_children_iatas(results[:5])
        if not (wanted & found):
            return False, f"none of {sorted(wanted)} in {sorted(found)}"

    # ---- a specific metro must appear in top 5 ----
    if "any_metro" in expect:
        wanted = expect["any_metro"]
        metros_seen = [r.metro_code for r in results[:5] if r.kind == "metro"]
        if wanted not in metros_seen:
            return False, f"metro {wanted} not in {metros_seen}"

    # ---- all of these IATAs must be in top 10 ----
    if "must_include_iata" in expect:
        wanted = set(expect["must_include_iata"])
        found = {r.iata for r in airport_results} | _collect_children_iatas(results)
        missing = wanted - found
        if missing:
            return False, f"missing {sorted(missing)} from top results"

    # ---- top must not be this IATA ----
    if "must_not_include_top1" in expect:
        if top_iata == expect["must_not_include_top1"]:
            return False, f"top should not have been {top_iata}"

    # ---- these IATAs must not appear in top 5 ----
    if "must_not_include_iata" in expect:
        forbidden = set(expect["must_not_include_iata"])
        found = {r.iata for r in airport_results[:5]} | _collect_children_iatas(results[:5])
        bad = forbidden & found
        if bad:
            return False, f"forbidden {sorted(bad)} appeared in top 5"

    # ---- region/metro must contain all these airports ----
    if "region_includes_all_of" in expect:
        wanted = set(expect["region_includes_all_of"])
        # Look at any region or metro result and inspect children
        found: set[str] = set()
        for r in results:
            if r.kind in ("region", "metro"):
                for c in r.children:
                    if c.iata:
                        found.add(c.iata)
        missing = wanted - found
        if missing:
            return False, f"region missing {sorted(missing)}"

    return True, "ok"


def _collect_children_iatas(results: list[SearchResult]) -> set[str]:
    out: set[str] = set()
    for r in results:
        for c in r.children:
            if c.iata:
                out.add(c.iata)
    return out


def _check_top_in_metro(iata: str | None, metro_code: str) -> tuple[bool, str]:
    """Lazy helper — look up metro membership from a fresh index. This only
    fires for top_metro_or_iata cases, so it's not on the hot path."""
    if iata is None:
        return False, "no top airport"
    idx = load_index()
    metro = idx.metros.get(metro_code.upper())
    if metro and iata in metro.airports:
        return True, "ok"
    return False, f"top airport {iata} not in metro {metro_code}"


def main() -> int:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    idx = load_index()

    passed = 0
    rows = []

    for case in cases:
        q = case["query"]
        expect = case["expect"]
        tag = case.get("tag", "")

        resp = search(idx, q, limit=10)
        ok, reason = check_expectations(resp.results, expect)
        if ok:
            passed += 1
        rows.append((ok, q, tag, reason, resp.took_ms))

    total = len(cases)
    rate = passed / total

    print()
    print(f"{'RESULT':<7} {'QUERY':<22} {'TAG':<32} {'REASON':<40} {'MS':>6}")
    print("-" * 110)
    for ok, q, tag, reason, ms in rows:
        mark = "PASS" if ok else "FAIL"
        q_disp = q if len(q) < 22 else q[:19] + "..."
        print(f"{mark:<7} {q_disp:<22} {tag:<32} {reason:<40} {ms:>6.2f}")
    print("-" * 110)
    print(f"PASSED: {passed}/{total} = {rate:.0%}")
    print()

    return 0 if rate >= PASS_THRESHOLD else 1


if __name__ == "__main__":
    sys.exit(main())
