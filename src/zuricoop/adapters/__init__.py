"""Adapters turn one organisation source into plain text (or ready listings)."""

from __future__ import annotations

from collections.abc import Callable

from ..http import Fetcher, FetchResult
from ..models import Org
from .base import SourceText
from .html_list import fetch_html_list
from .page_watch import fetch_page
from .pdf_watch import fetch_pdf
from .wp_json import fetch_wp_json

AdapterFn = Callable[[Org, str, Fetcher, "FetchContext"], SourceText]


class FetchContext:
    def __init__(self, user_agent: str, etag: str | None = None, last_modified: str | None = None):
        self.user_agent = user_agent
        self.etag = etag
        self.last_modified = last_modified
        self.result: FetchResult | None = None


ADAPTERS: dict[str, AdapterFn] = {
    "page_watch": fetch_page,
    "html_list": fetch_html_list,
    "wp_json": fetch_wp_json,
    "pdf_watch": fetch_pdf,
}

__all__ = ["ADAPTERS", "FetchContext", "SourceText"]
