"""Check every registry entry against the live web and suggest fixes.

For each organisation the probe fetches the vacancy page. It records the status, the
final URL, the amount of text, room mentions, "no vacancies" phrases and portal links.
Organisations without a vacancy page get a site inspection that suggests one.
"""

from __future__ import annotations

import json
import re
from datetime import date
from urllib.parse import urlsplit

import yaml

from .config import Settings
from .discover import NO_VACANCY, PORTALS, VACANCY_WORDS, VENDORS, Candidate, inspect_site
from .http import Fetcher, FetchError
from .models import Org
from .textify import html_to_text, json_to_text, pdf_to_text

ROOMS = re.compile(r"\d[½.,]?\d?\s*-?\s*zi(?:mmer|\.)", re.I)
NOT_FOUND = re.compile(r"404|not-?found|nicht-?gefunden|seite-existiert-nicht", re.I)


def _norm(url: str) -> str:
    parts = urlsplit(url)
    return parts.netloc.lower().removeprefix("www.") + parts.path.rstrip("/")


def redirect_kind(old: str, new: str) -> str | None:
    """None: same page. 'not_found': lands on an error page. 'moved': elsewhere, no vacancy words.
    'renamed': new address that still looks like a vacancy page."""
    if _norm(old) == _norm(new):
        return None
    path = urlsplit(new).path.lower() + "#" + urlsplit(new).fragment.lower()
    if NOT_FOUND.search(path):
        return "not_found"
    words = [w.replace(" ", "-") for w in VACANCY_WORDS] + ["frei", "vermiet", "wohnungen", "objekte"]
    return "renamed" if any(w in path for w in words) else "moved"


def _page_text(result, url: str) -> str:
    ctype = result.content_type.lower()
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        return pdf_to_text(result.content)
    if "json" in ctype:
        try:
            return json_to_text(json.loads(result.content))
        except ValueError:
            return ""
    return html_to_text(result.text, result.url)


def probe_org(fetcher: Fetcher, org: Org) -> dict:
    row: dict = {"id": org.id, "name": org.name, "municipality": org.municipality}
    if not org.active:
        row["status"] = "inactive"
        return row
    if not org.vacancy_url:
        if not org.website:
            row["status"] = "no website"
            return row
        found = inspect_site(fetcher, Candidate(org.name, org.website, org.municipality))
        row["status"] = "suggested" if found.get("vacancy_url") else "no vacancy link found"
        for key in ("vacancy_url", "projects_url", "newsletter_url", "waitlist_hint_url", "wp_json_candidate",
                    "portals", "vendors", "currently_empty", "portal_only_risk", "confidence", "error",
                    "vacancy_error", "site_title"):
            if found.get(key) not in (None, [], False):
                row[key] = found[key]
        return row
    try:
        result = fetcher.get(org.vacancy_url, retries=1)
    except FetchError as exc:
        row["status"] = "error"
        row["error"] = str(exc)[:200]
        return row
    text = _page_text(result, result.url)
    raw = result.text.lower()
    row["status"] = "ok"
    row["http"] = result.status
    kind = redirect_kind(org.vacancy_url, result.url)
    if kind:
        row["final_url"] = result.url
        row["redirect"] = kind
        if kind in ("not_found", "moved"):
            row["status"] = "page moved"
    if "json" in result.content_type.lower():
        try:
            data = json.loads(result.content)
            row["json_items"] = len(data) if isinstance(data, list) else 1
        except ValueError:
            row["status"] = "invalid json"
        if row.get("json_items") == 0 and org.website:
            # An empty feed may mean no flats, or a feed nobody fills: find the HTML page as a fallback.
            found = inspect_site(fetcher, Candidate(org.name, org.website, org.municipality))
            if found.get("vacancy_url"):
                row["html_alternative"] = found["vacancy_url"]
    row["chars"] = len(text)
    row["room_mentions"] = len(ROOMS.findall(text))
    if NO_VACANCY.search(text):
        row["currently_empty"] = True
    portals = sorted({v for k, v in PORTALS.items() if k in raw})
    vendors = sorted({v for k, v in VENDORS.items() if k in raw})
    if portals:
        row["portals"] = portals
    if vendors:
        row["vendors"] = vendors
    scripts = raw.count("<script")
    if len(text) < 400 and scripts >= 5:
        row["needs_render"] = True
    return row


def probe(fetcher: Fetcher, orgs: list[Org], only: set[str] | None = None) -> list[dict]:
    rows = []
    for org in orgs:
        if only and org.id not in only:
            continue
        try:
            rows.append(probe_org(fetcher, org))
        except Exception as exc:  # noqa: BLE001 - one broken page must not stop the report
            rows.append({"id": org.id, "name": org.name, "municipality": org.municipality,
                         "status": "crash", "error": f"{type(exc).__name__}: {exc}"[:200]})
    return rows


def render_markdown(rows: list[dict]) -> str:
    lines = [f"# Registry probe {date.today().isoformat()}", "",
             "| id | status | http | chars | rooms | flags | url |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        flags = []
        if "json_items" in r:
            flags.append(f"json_items:{r['json_items']}")
        if r.get("redirect"):
            flags.append(f"redirect:{r['redirect']}")
        for key in ("currently_empty", "needs_render", "portal_only_risk"):
            if r.get(key):
                flags.append(key)
        flags += [f"portal:{p}" for p in r.get("portals", [])]
        flags += [f"vendor:{v}" for v in r.get("vendors", [])]
        url = r.get("final_url") or r.get("vacancy_url") or r.get("html_alternative") or ""
        err = r.get("error") or r.get("vacancy_error") or ""
        lines.append(f"| {r['id']} | {r['status']} | {r.get('http', '')} | {r.get('chars', '')} | "
                     f"{r.get('room_mentions', '')} | {' '.join(flags)} {err[:80]} | {url} |")
    ok = sum(1 for r in rows if r["status"] == "ok")
    # "page moved", "error", "invalid json", "no website" and "no vacancy link found" need manual work.
    sug = sum(1 for r in rows if r["status"] == "suggested")
    lines += ["", f"{len(rows)} organisations: {ok} ok, {sug} with a suggested vacancy page, "
              f"{len(rows) - ok - sug} need manual work."]
    return "\n".join(lines) + "\n"


def suggestions_yaml(rows: list[dict]) -> str:
    """Registry patches: only fields the probe found, keyed by org id."""
    patch = {}
    for r in rows:
        fix = {}
        if r["status"] == "suggested":
            for key in ("vacancy_url", "projects_url", "newsletter_url"):
                if r.get(key):
                    fix[key] = r[key]
        if r.get("redirect") == "renamed":
            fix["vacancy_url"] = r["final_url"]
        if r.get("needs_render"):
            fix["render"] = True
        if r.get("portal_only_risk") or (r.get("portals") and not r.get("room_mentions")):
            fix["portal_only_risk"] = True
        if fix:
            patch[r["id"]] = fix
    return yaml.safe_dump(patch, allow_unicode=True, sort_keys=True, width=110)


def default_fetcher(settings: Settings) -> Fetcher:
    return Fetcher(settings.user_agent, min_host_interval=1.0, timeout=30)
