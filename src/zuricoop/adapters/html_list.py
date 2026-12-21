"""Exact CSS-selector adapter for high-churn pages; no LLM call needed.

Config (in orgs.yaml):
    html_list:
      item: ".property-list .item"          # one node per offer
      fields:                               # CSS selectors relative to the item
        title: "h3"
        address: ".address"
        rooms: ".rooms"
        rent_gross: ".rent"
        apply_url: "a@href"                 # "@attr" reads an attribute
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..extract import ExtractedListing, Extraction
from ..http import Fetcher, FetchError
from ..models import Org
from ..textify import stable_hash
from .base import SourceText

if TYPE_CHECKING:
    from . import FetchContext

NUMBER = re.compile(r"(\d+(?:[.,']\d+)*)")


def _number(text: str | None) -> float | None:
    if not text:
        return None
    text = text.replace("½", ".5").replace("’", "'")
    # Thousands separated by a space or narrow space: "12 345" -> "12345".
    text = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}\b)", "", text)
    match = NUMBER.search(text)
    if not match:
        return None
    raw = match.group(1).replace("'", "")
    if raw.count(",") == 1 and raw.count(".") == 0:
        raw = raw.replace(",", ".")
    raw = raw.replace(",", "")
    try:
        return float(raw)
    except ValueError:
        return None


def parse_items(html: str, base_url: str, item_sel: str, fields: dict[str, str]) -> list[dict]:
    tree = HTMLParser(html)
    rows = []
    for node in tree.css(item_sel):
        row: dict[str, str | None] = {}
        for name, sel in fields.items():
            attr = None
            if "@" in sel:
                sel, attr = sel.rsplit("@", 1)
            target = node.css_first(sel) if sel else node
            if target is None:
                row[name] = None
            elif attr:
                value = target.attributes.get(attr)
                row[name] = urljoin(base_url, value) if value and attr in ("href", "src") else value
            else:
                row[name] = re.sub(r"\s+", " ", target.text(separator=" ")).strip() or None
        rows.append(row)
    return rows


def fetch_html_list(org: Org, url: str, fetcher: Fetcher, ctx: FetchContext) -> SourceText:
    if org.html_list is None:
        raise FetchError(f"{org.id}: adapter html_list needs an html_list config")
    result = fetcher.get(url, etag=ctx.etag, last_modified=ctx.last_modified)
    ctx.result = result
    if result.not_modified:
        return SourceText(url=url, not_modified=True)
    rows = parse_items(result.text, result.url, org.html_list.item, org.html_list.fields)
    listings = [
        ExtractedListing(
            category="flat",
            title=row.get("title"),
            address=row.get("address"),
            postcode=row.get("postcode"),
            municipality=row.get("municipality") or org.municipality,
            rooms=_number(row.get("rooms")),
            area_m2=_number(row.get("area_m2")),
            floor=row.get("floor"),
            rent_gross=_number(row.get("rent_gross")),
            rent_net=_number(row.get("rent_net")),
            available_from=row.get("available_from"),
            deadline=row.get("deadline"),
            apply_url=row.get("apply_url"),
            notes=row.get("notes"),
        )
        for row in rows
    ]
    extraction = Extraction(
        page_kind="vacancies" if listings else "no_vacancies", listings=listings
    )
    text = "\n".join(str(sorted(r.items())) for r in rows)
    source = SourceText(url=result.url, text=text or stable_hash(result.text), extraction=extraction)
    if not rows:
        source.warnings.append("html_list matched no items; check the selector")
    return source
