"""Adapter for organisations that publish vacancies or registration forms as PDF."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..http import Fetcher
from ..models import Org
from ..textify import pdf_to_text
from .base import SourceText

if TYPE_CHECKING:
    from . import FetchContext


def fetch_pdf(org: Org, url: str, fetcher: Fetcher, ctx: FetchContext) -> SourceText:
    result = fetcher.get(url, etag=ctx.etag, last_modified=ctx.last_modified)
    ctx.result = result
    if result.not_modified:
        return SourceText(url=url, not_modified=True)
    return SourceText(url=result.url, text=pdf_to_text(result.content))
