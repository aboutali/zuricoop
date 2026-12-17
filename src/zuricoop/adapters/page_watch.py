"""Default adapter: fetch (or render) a vacancy page and return its main text."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..http import Fetcher, render
from ..models import Org
from ..textify import html_to_text, pdf_to_text
from .base import SourceText

if TYPE_CHECKING:
    from . import FetchContext


def fetch_page(org: Org, url: str, fetcher: Fetcher, ctx: FetchContext) -> SourceText:
    if org.render:
        result = render(url, ctx.user_agent)
    else:
        result = fetcher.get(url, etag=ctx.etag, last_modified=ctx.last_modified)
    ctx.result = result
    if result.not_modified:
        return SourceText(url=url, not_modified=True)
    if "pdf" in result.content_type or url.lower().endswith(".pdf"):
        return SourceText(url=result.url, text=pdf_to_text(result.content))
    return SourceText(url=result.url, text=html_to_text(result.text, result.url))
