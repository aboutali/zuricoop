"""Turn HTML, JSON and PDF into stable plain text for hashing and extraction."""

from __future__ import annotations

import hashlib
import io
import json
import re
from urllib.parse import urljoin

from selectolax.lexbor import LexborHTMLParser as HTMLParser

DROP_TAGS = ["script", "style", "noscript", "svg", "nav", "footer", "header", "iframe", "template"]
NOISE_PATTERNS = [
    re.compile(r"cookie", re.I),
    re.compile(r"consent", re.I),
]
# Volatile fragments that change on every load and must not trigger a new hash.
VOLATILE = [
    re.compile(r"\b\d{1,2}:\d{2}(:\d{2})?\b"),
    re.compile(r"©\s*\d{4}"),
]


def _clean(text: str) -> str:
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    out: list[str] = []
    for line in lines:
        if line and (not out or out[-1] != line):
            out.append(line)
    return "\n".join(out)


def html_to_text(html: str, base_url: str, keep_links: bool = True) -> str:
    tree = HTMLParser(html)
    for tag in DROP_TAGS:
        for node in tree.css(tag):
            node.decompose()
    for node in tree.css("[id],[class]"):
        if node.tag in ("html", "body", "main"):
            continue  # sites put "cookie-consent" classes on these; dropping them would empty the page
        marker = f"{node.attributes.get('id') or ''} {node.attributes.get('class') or ''}"
        if any(p.search(marker) for p in NOISE_PATTERNS):
            node.decompose()
    root = tree.css_first("main") or tree.css_first("[role=main]") or tree.body or tree.root
    if root is None:
        return ""
    text = _clean(root.text(separator="\n"))
    if keep_links:
        links: list[str] = []
        seen: set[str] = set()
        for a in root.css("a[href]"):
            href = (a.attributes.get("href") or "").strip()
            label = _clean(a.text(separator=" ")).replace("\n", " ")
            if not href or href.startswith(("#", "javascript:", "tel:")) or not label:
                continue
            absolute = urljoin(base_url, href)
            if absolute in seen:
                continue
            seen.add(absolute)
            links.append(f"- {label[:120]} -> {absolute}")
        if links:
            text += "\n\nLINKS:\n" + "\n".join(links[:300])
    return text


def json_to_text(data: object) -> str:
    """Flatten WordPress REST JSON into readable text, one block per item."""
    items = data if isinstance(data, list) else [data]
    blocks = []
    for item in items:
        if not isinstance(item, dict):
            continue
        parts = []
        title = item.get("title")
        if isinstance(title, dict):
            title = title.get("rendered")
        if title:
            parts.append(f"TITLE: {html_to_text(str(title), '', keep_links=False)}")
        if item.get("link"):
            parts.append(f"LINK: {item['link']}")
        for key in ("acf", "meta", "fields"):
            if isinstance(item.get(key), dict) and item[key]:
                parts.append(f"{key.upper()}: {json.dumps(item[key], ensure_ascii=False, sort_keys=True)}")
        for key in ("excerpt", "content"):
            val = item.get(key)
            if isinstance(val, dict):
                val = val.get("rendered")
            if val:
                parts.append(f"{key.upper()}: {html_to_text(str(val), item.get('link') or '', False)}")
        if parts:
            blocks.append("\n".join(parts))
    return "\n\n---\n\n".join(blocks)


def pdf_to_text(content: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(content))
    return _clean("\n".join(page.extract_text() or "" for page in reader.pages))


def stable_hash(text: str) -> str:
    normalised = text
    for pattern in VOLATILE:
        normalised = pattern.sub("", normalised)
    normalised = re.sub(r"\s+", " ", normalised).strip().lower()
    return hashlib.sha256(normalised.encode()).hexdigest()[:16]
