"""Pydantic data models. Used both for the in-memory index and the API."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class Airport(BaseModel):
    iata: str
    icao: Optional[str] = None
    name: str
    city: Optional[str] = None
    country: str
    country_name: str
    subdivision: Optional[str] = None
    metro: Optional[str] = None
    popularity: int = Field(ge=0, le=3)
    aliases: list[str] = Field(default_factory=list)
    names: dict[str, str] = Field(default_factory=dict)


class Metro(BaseModel):
    code: str
    name: str
    country: str
    country_name: str
    airports: list[str]
    popularity: int = Field(ge=0, le=3)
    aliases: list[str] = Field(default_factory=list)
    names: dict[str, str] = Field(default_factory=dict)


class SearchResult(BaseModel):
    """A single entry in the search response.

    `kind` distinguishes airports, multi-airport metros, and region rollups so
    the UI can render them differently (e.g. a metro shows nested airports).
    """

    kind: Literal["airport", "metro", "region"]
    iata: Optional[str] = None  # set for airport
    metro_code: Optional[str] = None  # set for metro
    name: str
    subtitle: str  # "London, United Kingdom" or "5 airports"
    country: str
    country_name: str
    subdivision: Optional[str] = None
    score: float
    matched_on: str  # debug: which path matched (iata_exact, fuzzy, ...)
    children: list["SearchResult"] = Field(default_factory=list)  # metro/region members


class SearchResponse(BaseModel):
    query: str
    took_ms: float
    count: int
    results: list[SearchResult]
