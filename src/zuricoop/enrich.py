"""Geocoding via the free swisstopo search API, cached in data/geocode.json."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .http import Fetcher, FetchError

log = logging.getLogger(__name__)
SEARCH = "https://api3.geo.admin.ch/rest/services/api/SearchServer"


class Geocoder:
    def __init__(self, fetcher: Fetcher, cache_path: Path):
        self.fetcher = fetcher
        self.path = cache_path
        self.cache: dict[str, list[float] | None] = (
            json.loads(cache_path.read_text()) if cache_path.exists() else {}
        )

    def save(self) -> None:
        self.path.write_text(json.dumps(self.cache, indent=0, sort_keys=True, ensure_ascii=False))

    def lookup(self, address: str, municipality: str | None) -> tuple[float, float] | None:
        query = address if not municipality or municipality in address else f"{address} {municipality}"
        query = re.sub(r"\s+", " ", query).strip()
        if query in self.cache:
            hit = self.cache[query]
            return (hit[0], hit[1]) if hit else None
        from urllib.parse import urlencode

        url = f"{SEARCH}?{urlencode({'searchText': query, 'type': 'locations', 'limit': 1, 'sr': 4326})}"
        try:
            data = json.loads(self.fetcher.get(url, check_robots=False).text)
        except (FetchError, json.JSONDecodeError) as exc:
            log.warning("geocode failed for %s: %s", query, exc)
            return None
        results = data.get("results") or []
        if not results:
            self.cache[query] = None
            return None
        attrs = results[0].get("attrs", {})
        lat, lon = attrs.get("lat"), attrs.get("lon")
        self.cache[query] = [lat, lon] if lat and lon else None
        return (lat, lon) if lat and lon else None
