"""Golden eval as parametrized pytest cases.

This file imports the same eval logic the CLI runner uses. Each golden query
becomes one pytest case so test output shows exactly which queries failed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval.runner import check_expectations
from flyfairly.index import load_index
from flyfairly.search import search

GOLDEN_PATH = Path(__file__).resolve().parent.parent / "data" / "eval" / "golden_queries.json"
CASES = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def idx():
    return load_index()


@pytest.mark.parametrize("case", CASES, ids=[c["query"] for c in CASES])
def test_golden(idx, case):
    resp = search(idx, case["query"], limit=10)
    ok, reason = check_expectations(resp.results, case["expect"])
    assert ok, f"{case['query']!r} ({case.get('tag', '')}): {reason}"
