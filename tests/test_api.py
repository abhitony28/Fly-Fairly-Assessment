"""End-to-end smoke test of the FastAPI endpoint."""
from fastapi.testclient import TestClient

from flyfairly.api import app

client = TestClient(app)


def test_healthz():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["airports"] > 0


def test_search_iata():
    r = client.get("/search", params={"q": "JFK"})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] > 0
    assert body["results"][0]["iata"] == "JFK"


def test_search_metro():
    r = client.get("/search", params={"q": "LON"})
    body = r.json()
    assert body["results"][0]["kind"] == "metro"
    assert body["results"][0]["metro_code"] == "LON"
    assert len(body["results"][0]["children"]) >= 5


def test_search_cjk():
    r = client.get("/search", params={"q": "東京"})
    body = r.json()
    # Top result is either the TYO metro or one of its airports
    top = body["results"][0]
    if top["kind"] == "metro":
        assert top["metro_code"] == "TYO"
    else:
        assert top["iata"] in ("HND", "NRT")


def test_search_empty_query():
    r = client.get("/search", params={"q": "   "})
    assert r.status_code == 200
    assert r.json()["count"] == 0
