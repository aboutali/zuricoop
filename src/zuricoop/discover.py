"""Build candidate registry entries for every cooperative and foundation.

1. Read directory pages (wbg-zh member list, wbg-schweiz search, extra seeds) and collect
   organisation websites.
2. Visit each website: find the vacancy page, the projects page, the newsletter page and
   waitlist hints by link text; probe the WordPress REST API; detect portals and vendors.
3. Write `registry/candidates.yaml` with a confidence score. A person (or a cheap model)
   reviews it and moves good entries into `registry/orgs*.yaml`.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import yaml
from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node

from .http import Fetcher, FetchError
from .models import Org, slug

log = logging.getLogger(__name__)

DIRECTORIES = [
    "https://www.wbg-zh.ch/mitglieder/mitgliederliste/",
    "https://www.wbg-zh.ch/verband-page/plattform-wohnungssuche/",
]
WBG_SCHWEIZ_SEARCH = (
    "https://wbg-schweiz.ch/information/wohnbaugenossenschaften_schweiz/mitglieder/genossenschaften?q={q}"
)
MUNICIPALITIES = [
    "Zürich", "Winterthur", "Uster", "Dübendorf", "Wallisellen", "Opfikon", "Kloten", "Bassersdorf",
    "Dietlikon", "Schlieren", "Dietikon", "Urdorf", "Oberengstringen", "Regensdorf", "Adliswil",
    "Thalwil", "Kilchberg", "Rüschlikon", "Horgen", "Wädenswil", "Küsnacht", "Zollikon", "Meilen",
    "Stäfa", "Volketswil", "Fällanden", "Bülach", "Affoltern am Albis", "Birmensdorf",
]
SKIP_HOSTS = {
    "facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "youtube.com",
    "google.com", "maps.google.com", "goo.gl", "wbg-zh.ch", "wbg-schweiz.ch", "apple.com",
    "vimeo.com", "issuu.com", "xing.com", "tiktok.com", "whatsapp.com", "mailchimp.com",
}
PORTALS = {"flatfox.ch": "flatfox", "homegate.ch": "homegate", "immoscout24.ch": "immoscout24",
           "newhome.ch": "newhome", "comparis.ch": "comparis"}
VENDORS = {"emonitor": "emonitor", "immomig": "immomig", "garaio": "garaio", "rimo": "rimo"}

VACANCY_WORDS = [
    "freie wohnungen", "freie wohnung", "wohnungsangebot", "mietangebot", "zu vermieten",
    "freie objekte", "aktuelle angebote", "mietobjekte", "wohnungsbörse", "vermietung",
    "wohnung mieten", "wohnungen", "angebote", "vakanz", "freie mietobjekte",
]
PROJECT_WORDS = ["erstvermietung", "neubau", "bauprojekt", "ersatzneubau", "projekte", "bauvorhaben"]
NEWSLETTER_WORDS = ["newsletter"]
WAITLIST_WORDS = ["warteliste", "interessentenliste", "interessenten", "vormerkliste"]
NO_VACANCY = re.compile(
    r"(keine|zurzeit keine|momentan keine|derzeit keine|aktuell keine)\s+(freien\s+)?"
    r"(wohnungen|objekte|mietobjekte|angebote)", re.I)
# "8001 Zürich", "8910 Affoltern am Albis", "8134 Adliswil"; stops before "www." and other words.
PLZ_ORT = re.compile(r"\b(8\d{3})\s+([A-ZÄÖÜ][\wäöüéè\-]+(?:\s(?:am|an|bei|im|a\.)\s[A-ZÄÖÜ][\wäöüéè\-.]+)?)")
ORG_WORDS = re.compile(r"genossenschaft|stiftung|wohnbau|wohnen|siedlung", re.I)


def name_from_title(title: str) -> str | None:
    """Pick the organisation name from a page title such as 'Freie Wohnungen | BG Frohes Wohnen'."""
    generic = {"home", "startseite", "start", "willkommen", "welcome", "aktuelles", "news"}
    parts = [p.strip() for p in re.split(r"\s[|–—-]\s|\s·\s", title)
             if p.strip() and p.strip().lower() not in generic]
    for part in parts:
        if ORG_WORDS.search(part) and len(part) <= 80:
            return part
    return parts[0] if parts and len(parts[0]) <= 80 else None


@dataclass
class Candidate:
    name: str
    website: str
    municipality: str | None = None
    sources: list[str] = field(default_factory=list)


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


def _is_external(href: str, base_host: str) -> bool:
    host = _host(href)
    return bool(host) and host != base_host and not any(
        host == s or host.endswith("." + s) for s in SKIP_HOSTS
    )


def _row_text(node: Node) -> str:
    parent = node
    for _ in range(3):
        if parent.parent is None:
            break
        parent = parent.parent
        if parent.tag in ("tr", "li", "article", "div"):
            break
    return parent.text(separator=" ")


def parse_directory(html: str, base_url: str) -> list[Candidate]:
    tree = HTMLParser(html)
    base_host = _host(base_url)
    out: dict[str, Candidate] = {}
    for a in tree.css("a[href]"):
        href = urljoin(base_url, a.attributes.get("href") or "")
        if not href.startswith("http") or not _is_external(href, base_host):
            continue
        host = _host(href)
        label = re.sub(r"\s+", " ", a.text(separator=" ")).strip()
        context = _row_text(a)
        name = label if label and "." not in label[:4] and len(label) > 3 and not label.startswith("http") \
            else host
        municipality = None
        if match := PLZ_ORT.search(context):
            municipality = match.group(2).strip()
        website = f"{urlsplit(href).scheme}://{urlsplit(href).netloc}/"
        cand = out.setdefault(host, Candidate(name=name, website=website, municipality=municipality))
        if municipality and not cand.municipality:
            cand.municipality = municipality
        if cand.name == host and name != host:
            cand.name = name
        if base_url not in cand.sources:
            cand.sources.append(base_url)
    return list(out.values())


def _links(html: str, base_url: str) -> list[tuple[str, str]]:
    tree = HTMLParser(html)
    out = []
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        label = re.sub(r"\s+", " ", a.text(separator=" ")).strip().lower()
        out.append((label, urljoin(base_url, href)))
    return out


# Links that match vacancy words but never lead to a vacancy list.
BAD_LINK_WORDS = ("reglement", "statuten", "gaeste", "gäste", "gastzimmer", "saal", "schule", "faq",
                  "parkplatz", "gewerbe", "newsletter-archiv", ".pdf", ".docx")


def _best_link(links: list[tuple[str, str]], words: list[str], site_host: str) -> tuple[str | None, int]:
    best, best_score = None, 0
    for label, href in links:
        if _host(href) != site_host:
            continue
        path = urlsplit(href).path.lower()
        if any(bad in label or bad in path for bad in BAD_LINK_WORDS):
            continue
        score = 0
        for rank, word in enumerate(words):
            weight = len(words) - rank
            if word in label:
                score = max(score, 10 + weight)
            elif word.replace(" ", "-") in path or word.replace(" ", "") in path:
                score = max(score, 5 + weight)
        if score > best_score:
            best, best_score = href, score
    return best, best_score


def classify(name: str) -> str:
    low = name.lower()
    if "stiftung" in low:
        return "foundation"
    if low.startswith(("stadt ", "gemeinde ")):
        return "municipality"
    return "coop"


def probe_wordpress(fetcher: Fetcher, website: str) -> str | None:
    try:
        res = fetcher.get(urljoin(website, "/wp-json/wp/v2/types"), retries=0)
        types = json.loads(res.text)
    except (FetchError, json.JSONDecodeError):
        return None
    if not isinstance(types, dict):
        return None
    for key, info in types.items():
        text = f"{key} {info.get('name', '') if isinstance(info, dict) else ''}".lower()
        if any(w in text for w in ("wohnung", "objekt", "immobil", "apartment", "property", "vermietung")):
            rest_base = info.get("rest_base", key) if isinstance(info, dict) else key
            return urljoin(website, f"/wp-json/wp/v2/{rest_base}?per_page=100")
    return None


def inspect_site(fetcher: Fetcher, cand: Candidate) -> dict:
    entry: dict = {
        "id": slug(cand.name)[:40] or slug(_host(cand.website)),
        "name": cand.name,
        "type": classify(cand.name),
        "municipality": cand.municipality or "Zürich",
        "website": cand.website,
        "vacancy_url": None,
        "adapter": "page_watch",
        "projects_url": None,
        "newsletter_url": None,
        "waitlist": "unknown",
        "portal_only_risk": False,
        "confidence": 0.0,
        "evidence": list(cand.sources),
    }
    try:
        home = fetcher.get(cand.website, retries=1)
    except FetchError as exc:
        entry["error"] = str(exc)[:200]
        return entry
    site_host = _host(home.url)
    links = _links(home.text, home.url)
    if title := HTMLParser(home.text).css_first("title"):
        entry["site_title"] = re.sub(r"\s+", " ", title.text()).strip()[:120]
        looks_like_domain = " " not in cand.name and "." in cand.name
        if looks_like_domain and (better := name_from_title(entry["site_title"])):
            entry["name"] = better
            entry["id"] = slug(better)[:40] or entry["id"]

    vacancy, v_score = _best_link(links, VACANCY_WORDS, site_host)
    projects, _ = _best_link(links, PROJECT_WORDS, site_host)
    newsletter, _ = _best_link(links, NEWSLETTER_WORDS, site_host)
    waitlist, w_score = _best_link(links, WAITLIST_WORDS, site_host)
    entry["projects_url"] = projects
    entry["newsletter_url"] = newsletter
    if w_score:
        entry["waitlist_hint_url"] = waitlist
    entry["confidence"] = min(1.0, v_score / 20)

    lower_home = home.text.lower()
    vendors = sorted({v for k, v in VENDORS.items() if k in lower_home})
    if wp := probe_wordpress(fetcher, home.url):
        entry["wp_json_candidate"] = wp

    if vacancy:
        entry["vacancy_url"] = vacancy
        try:
            page = fetcher.get(vacancy, retries=0)
            lower = page.text.lower()
            vendors = sorted(set(vendors) | {v for k, v in VENDORS.items() if k in lower})
            portals = sorted({v for k, v in PORTALS.items() if k in lower})
            entry["portals"] = portals
            if NO_VACANCY.search(page.text):
                entry["currently_empty"] = True
            # Portal-only: the page links to a portal but shows little own listing content.
            own_rooms = len(re.findall(r"\d[½.,]?\d?\s*-?\s*zimmer", lower))
            if portals and own_rooms == 0:
                entry["portal_only_risk"] = True
            if own_rooms:
                entry["confidence"] = min(1.0, entry["confidence"] + 0.2)
        except FetchError as exc:
            entry["vacancy_error"] = str(exc)[:200]
            entry["vacancy_url"] = None  # a broken link is no suggestion
            entry["confidence"] = 0.0
    if vendors:
        entry["vendors"] = vendors
        if "emonitor" in vendors:
            entry["apply_method"] = "emonitor"
    entry["confidence"] = round(entry["confidence"], 2)
    return entry


def collect(fetcher: Fetcher, extra_directories: list[str] | None = None,
            municipalities: list[str] | None = None) -> list[Candidate]:
    urls = list(DIRECTORIES) + list(extra_directories or [])
    urls += [WBG_SCHWEIZ_SEARCH.format(q=m) for m in (municipalities or MUNICIPALITIES)]
    found: dict[str, Candidate] = {}
    for url in urls:
        try:
            res = fetcher.get(url, retries=1)
        except FetchError as exc:
            log.warning("directory %s: %s", url, exc)
            continue
        for cand in parse_directory(res.text, res.url):
            host = _host(cand.website)
            if host in found:
                found[host].sources.extend(s for s in cand.sources if s not in found[host].sources)
                if cand.municipality and not found[host].municipality:
                    found[host].municipality = cand.municipality
            else:
                found[host] = cand
    return list(found.values())


def load_excluded(registry_dir: Path) -> set[str]:
    path = registry_dir / "excluded.yaml"
    if not path.exists():
        return set()
    return {str(e["host"]).lower().removeprefix("www.") for e in yaml.safe_load(path.read_text()) or []}


def discover(fetcher: Fetcher, known: list[Org], limit: int | None = None,
             extra_directories: list[str] | None = None, excluded: set[str] | None = None) -> list[dict]:
    known_hosts = {_host(u) for o in known for u in (o.website, o.vacancy_url) if u} | (excluded or set())
    candidates = [c for c in collect(fetcher, extra_directories) if _host(c.website) not in known_hosts]
    log.info("%d new candidate websites", len(candidates))
    entries = []
    for cand in candidates[:limit]:
        try:
            entries.append(inspect_site(fetcher, cand))
        except Exception as exc:  # noqa: BLE001 - one broken site must not stop discovery
            log.warning("inspect %s: %s", cand.website, exc)
    entries.sort(key=lambda e: (-e["confidence"], e["id"]))
    seen: set[str] = {o.id for o in known}
    for entry in entries:  # make ids unique
        base, n = entry["id"], 2
        while entry["id"] in seen:
            entry["id"], n = f"{base}-{n}", n + 1
        seen.add(entry["id"])
    return entries


def dump(entries: list[dict]) -> str:
    return yaml.safe_dump(entries, allow_unicode=True, sort_keys=False, width=120)
