"""The scrape pipeline: fetch -> hash gate -> extract -> merge -> evaluate."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from .adapters import ADAPTERS, FetchContext
from .adapters.base import SourceText
from .config import Profile, Settings
from .enrich import Geocoder
from .extract import Extraction, ExtractionError, Extractor
from .http import Fetcher, FetchError
from .models import Listing, Org, Project, now_iso
from .rules import check
from .score import score
from .store import Store
from .textify import stable_hash

log = logging.getLogger(__name__)

Lane = str  # "hot" | "normal" | "daily" | "all"
NEWSLETTER_DAYS = 14
# Remind before a new build's letting window opens: label -> days ahead.
PROJECT_REMINDERS = {"90d": 90, "7d": 7}


def parse_letting_date(value: str | None) -> date | None:
    """Earliest day of a letting date given as YYYY-MM-DD, YYYY-MM or YYYY-Qn."""
    if not value:
        return None
    try:
        if m := re.match(r"\s*(\d{4})-(\d{2})(?:-(\d{2}))?", value):
            return date(int(m[1]), int(m[2]), int(m[3] or 1))
        if m := re.match(r"\s*(\d{4})-Q([1-4])", value, re.I):
            return date(int(m[1]), 3 * int(m[2]) - 2, 1)
    except ValueError:
        return None
    return None


@dataclass
class Alert:
    kind: str  # "listing" | "project" | "changed" | "health"
    org: Org
    text: str
    url: str | None = None
    listing: Listing | None = None
    project: Project | None = None


@dataclass
class RunReport:
    checked: int = 0
    unchanged: int = 0
    llm_calls: int = 0
    errors: list[str] = field(default_factory=list)
    alerts: list[Alert] = field(default_factory=list)
    new_listings: int = 0
    gone: int = 0

    def summary(self) -> str:
        return (
            f"checked={self.checked} unchanged={self.unchanged} llm_calls={self.llm_calls} "
            f"new={self.new_listings} gone={self.gone} errors={len(self.errors)} alerts={len(self.alerts)}"
        )


def sources_for(org: Org, lane: Lane) -> list[tuple[str, str]]:
    """Return (kind, url) pairs an org contributes to a lane."""
    out: list[tuple[str, str]] = []
    if not org.active:
        return out
    if org.vacancy_url and (
        lane == "all" or (lane == "hot" and org.hot) or (lane == "normal" and not org.hot)
    ):
        out.append(("vacancy", org.vacancy_url))
    if org.projects_url and lane in ("daily", "all"):
        out.append(("projects", org.projects_url))
    return out


def _parse_ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _minutes_since(value: str | None) -> float:
    ts = _parse_ts(value)
    return float("inf") if ts is None else (datetime.now(UTC) - ts).total_seconds() / 60


class Runner:
    def __init__(self, settings: Settings, store: Store, profile: Profile, fetcher: Fetcher,
                 extractor: Extractor | None, geocoder: Geocoder | None = None):
        self.settings = settings
        self.store = store
        self.profile = profile
        self.fetcher = fetcher
        self.extractor = extractor
        self.geocoder = geocoder

    # ------------------------------------------------------------------ public
    def run(self, orgs: list[Org], lane: Lane, only: set[str] | None = None) -> RunReport:
        report = RunReport()
        for org in orgs:
            if only and org.id not in only:
                continue
            for kind, url in sources_for(org, lane):
                report.checked += 1
                self._run_source(org, kind, url, report)
        self._sweep_stale(orgs, report)
        if lane in ("daily", "all"):
            self.remind_projects(orgs, report)
        if self.extractor:
            report.llm_calls = self.extractor.calls
        return report

    # ----------------------------------------------------------------- private
    def _run_source(self, org: Org, kind: str, url: str, report: RunReport) -> None:
        key = f"{org.id}:{kind}"
        st = self.store.source(key)
        ctx = FetchContext(self.settings.user_agent, st.etag, st.last_modified)
        adapter = ADAPTERS["page_watch" if kind == "projects" else org.adapter]
        st.last_fetch = now_iso()
        try:
            src: SourceText = adapter(org, url, self.fetcher, ctx)
        except (FetchError, Exception) as exc:  # noqa: BLE001 - one bad site must not stop the run
            self._fail(org, key, f"fetch: {exc}", report)
            return
        if ctx.result is not None:
            st.etag = ctx.result.etag or st.etag
            st.last_modified = ctx.result.last_modified or st.last_modified
        for warning in src.warnings:
            report.alerts.append(Alert("health", org, f"{org.name}: {warning}", url))

        text_hash = stable_hash(src.text) if not src.not_modified else st.text_hash
        if src.not_modified or (text_hash == st.text_hash and st.page_kind is not None):
            report.unchanged += 1
            st.last_success = now_iso()
            st.error_count = 0
            self._touch(key)
            return

        extraction = src.extraction
        if extraction is None:
            if self.extractor is None:
                # No LLM available: report the change with a link and remember the new text.
                st.text_hash = text_hash
                st.page_kind = "unparsed"
                st.last_success = now_iso()
                report.alerts.append(Alert("changed", org, f"{org.name}: {kind} page changed", src.url))
                return
            min_gap = (self.settings.llm_min_interval_hot_min if org.hot
                       else self.settings.llm_min_interval_min)
            if _minutes_since(st.last_llm_call) < min_gap or self.extractor.exhausted:
                log.info("%s: changed, extraction deferred", key)
                return  # hash stays old, so the next run retries
            try:
                extraction = self.extractor.extract(org.name, src.url, src.text, date.today().isoformat())
            except ExtractionError as exc:
                st.last_llm_call = now_iso()
                self._fail(org, key, f"extract: {exc}", report)
                return
            st.last_llm_call = now_iso()

        previous_kind = st.page_kind
        st.text_hash = text_hash
        st.page_kind = extraction.page_kind
        st.last_success = now_iso()
        st.error_count = 0
        st.last_error = None
        if extraction.page_kind == "irrelevant":
            if previous_kind != "irrelevant":
                report.alerts.append(Alert(
                    "health", org, f"{org.name}: {kind} page no longer looks like a vacancy page", src.url))
            return
        st.item_count = len(extraction.listings)
        self._merge(org, key, src.url, extraction, report)

    def _fail(self, org: Org, key: str, message: str, report: RunReport) -> None:
        st = self.store.source(key)
        st.error_count += 1
        st.last_error = message[:300]
        report.errors.append(f"{key}: {message}")
        log.warning("%s: %s", key, message)
        if st.error_count == 3:
            report.alerts.append(Alert("health", org, f"{org.name}: failing 3 times ({message[:120]})",
                                       org.vacancy_url))

    def _touch(self, key: str) -> None:
        stamp = now_iso()
        for item in self.store.listings.values():
            if item.source_key == key and item.status == "open":
                item.last_seen = stamp
        for project in self.store.projects.values():
            if project.source_key == key and project.status_flag == "open":
                project.last_seen = stamp

    def ingest_text(self, org: Org, key: str, url: str, text: str, report: RunReport) -> bool:
        """Extract and merge a one-off text (newsletter). Its listings never go 'gone' by absence."""
        if self.extractor is None:
            report.alerts.append(Alert("changed", org, f"{org.name}: newsletter received", url))
            return True
        try:
            extraction = self.extractor.extract(org.name, url, text, date.today().isoformat())
        except ExtractionError as exc:
            report.errors.append(f"{key}: extract: {exc}")
            return False
        self._merge(org, key, url, extraction, report, mark_gone=False)
        return True

    def _merge(self, org: Org, key: str, url: str, extraction: Extraction, report: RunReport,
               mark_gone: bool = True) -> None:
        stamp = now_iso()
        current: set[str] = set()
        for ext in extraction.listings:
            base_id = Listing.make_id(org.id, ext.address, ext.rooms, ext.title, ext.floor)
            listing_id, n = base_id, 2
            while listing_id in current:
                listing_id, n = f"{base_id}-{n}", n + 1
            current.add(listing_id)
            fields = ext.model_dump()
            fields["municipality"] = fields.get("municipality") or org.municipality
            old = self.store.listings.get(listing_id)
            if old is not None:
                updated = old.model_copy(update={**fields, "last_seen": stamp, "status": "open",
                                                 "source_url": url, "source_key": key})
                if old.status == "gone":
                    updated.user_state = "new"
                self.store.listings[listing_id] = self._evaluate(org, updated)
                if old.status == "gone":
                    self._announce(org, self.store.listings[listing_id], report)
                continue
            listing = Listing(
                id=listing_id, org_id=org.id, org_name=org.name, org_type=org.type,
                source_url=url, source_key=key, apply_method=org.apply_method, **fields,
            )
            listing.apply_url = listing.apply_url or url
            if self.geocoder and listing.address:
                hit = self.geocoder.lookup(listing.address, listing.municipality)
                if hit:
                    listing.lat, listing.lon = hit
            listing = self._evaluate(org, listing)
            self.store.listings[listing_id] = listing
            report.new_listings += 1
            self._announce(org, listing, report)
        for item in self.store.listings.values():
            if mark_gone and item.source_key == key and item.status == "open" and item.id not in current:
                item.status = "gone"
                report.gone += 1

        seen_projects: set[str] = set()
        for ext in extraction.projects:
            pid = Project.make_id(org.id, ext.name)
            seen_projects.add(pid)
            fields = ext.model_dump()
            old = self.store.projects.get(pid)
            if old is None:
                project = Project(id=pid, org_id=org.id, org_name=org.name, source_url=url,
                                  source_key=key, **fields)
                project.municipality = project.municipality or org.municipality
                self.store.projects[pid] = project
                report.alerts.append(Alert("project", org, f"{org.name}: new project {ext.name}", url,
                                           project=project))
            else:
                changed = any(getattr(old, k) != v for k, v in fields.items() if v is not None)
                updated = old.model_copy(update={**{k: v for k, v in fields.items() if v is not None},
                                                 "last_seen": stamp, "status_flag": "open"})
                self.store.projects[pid] = updated
                if changed and (updated.letting_start != old.letting_start):
                    report.alerts.append(Alert(
                        "project", org, f"{org.name}: {ext.name} letting update", url, project=updated))
        for project in self.store.projects.values():
            if (mark_gone and project.source_key == key and project.status_flag == "open"
                    and project.id not in seen_projects):
                project.status_flag = "gone"

    def remind_projects(self, orgs: list[Org], report: RunReport, today: date | None = None) -> None:
        today = today or date.today()
        by_id = {o.id: o for o in orgs}
        for project in self.store.projects.values():
            org = by_id.get(project.org_id)
            start = parse_letting_date(project.letting_start)
            if org is None or start is None or project.status_flag != "open":
                continue
            days = (start - today).days
            due = [label for label, ahead in PROJECT_REMINDERS.items()
                   if label not in project.reminders_sent and days <= ahead]
            if not due:
                continue
            project.reminders_sent.extend(due)
            if days >= 0:  # an open window was already covered by the project alert
                report.alerts.append(Alert(
                    "project", org, f"{org.name}: {project.name} letting opens in {days} days "
                    f"({project.letting_start})", project.source_url, project=project))

    def _evaluate(self, org: Org, listing: Listing) -> Listing:
        ok, reasons = check(listing, org, self.profile)
        listing.eligible = ok
        listing.reasons = reasons
        listing.score = score(listing)
        return listing

    def _announce(self, org: Org, listing: Listing, report: RunReport) -> None:
        if listing.eligible:
            report.alerts.append(Alert("listing", org, listing.title or listing.address or org.name,
                                       listing.apply_url, listing=listing))

    def _sweep_stale(self, orgs: list[Org], report: RunReport) -> None:
        """Close listings of sources that kept failing beyond the grace period."""
        now = datetime.now(UTC)
        for item in self.store.listings.values():
            if item.status != "open":
                continue
            days = NEWSLETTER_DAYS if ":newsletter" in item.source_key else self.settings.grace_days
            if item.deadline and ":newsletter" in item.source_key:
                try:
                    if date.fromisoformat(item.deadline[:10]) >= now.date():
                        continue
                except ValueError:
                    pass
            last_seen = _parse_ts(item.last_seen)
            if last_seen and last_seen < now - timedelta(days=days):
                item.status = "gone"
                report.gone += 1
