"""Build the static dashboard (GitHub Pages). Public data only: no profile-derived fields."""

from __future__ import annotations

import json
from pathlib import Path

from ..health import rows as health_rows
from ..models import Org, now_iso
from ..store import PERSONAL_FIELDS, Store

TEMPLATE = Path(__file__).with_name("index.html")


def build(orgs: list[Org], store: Store, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    listings = [
        item.model_dump(exclude_none=True, exclude=PERSONAL_FIELDS)
        for item in sorted(store.listings.values(), key=lambda i: i.first_seen, reverse=True)
    ]
    projects = [p.model_dump(exclude_none=True) for p in store.projects.values()]
    payload = {
        "generated": now_iso(),
        "listings": listings,
        "projects": projects,
        "orgs": health_rows(orgs, store),
    }
    (out_dir / "data.json").write_text(json.dumps(payload, ensure_ascii=False))
    (out_dir / "index.html").write_text(TEMPLATE.read_text())
    (out_dir / ".nojekyll").write_text("")
    return out_dir / "index.html"
