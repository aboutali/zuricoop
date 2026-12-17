"""Adapter for WordPress REST endpoints that list flats (e.g. ABZ /wp-json/wp/v2/wohnung)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from ..http import Fetcher, FetchError
from ..models import Org
from ..textify import json_to_text
from .base import SourceText

if TYPE_CHECKING:
    from . import FetchContext


def fetch_wp_json(org: Org, url: str, fetcher: Fetcher, ctx: FetchContext) -> SourceText:
    result = fetcher.get(url, etag=ctx.etag, last_modified=ctx.last_modified)
    ctx.result = result
    if result.not_modified:
        return SourceText(url=url, not_modified=True)
    try:
        data = json.loads(result.text)
    except json.JSONDecodeError as exc:
        raise FetchError(f"invalid JSON from {url}: {exc}") from exc
    return SourceText(url=result.url, text=json_to_text(data))
