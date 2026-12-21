"""Data models for organisations, listings and new-build projects."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

OrgType = Literal["coop", "foundation", "city", "municipality"]
AdapterName = Literal["page_watch", "html_list", "wp_json", "pdf_watch"]
Subsidy = Literal["freitragend", "subventioniert", "unknown"]
Category = Literal["flat", "room", "commercial", "parking", "other"]


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


class Membership(BaseModel):
    share_chf: float | None = None
    fee_chf: float | None = None
    member_priority: bool | None = None


class Eligibility(BaseModel):
    city_residence: bool = False
    occupancy_rule: bool = True
    # City of Zürich: income at move-in <= factor x annual gross rent (factor 4).
    income_ceiling_factor: float | None = None
    min_age: int | None = None
    min_children: int | None = None


class HtmlListConfig(BaseModel):
    item: str
    fields: dict[str, str] = Field(default_factory=dict)


class Org(BaseModel):
    id: str
    name: str
    type: OrgType = "coop"
    municipality: str = "Zürich"
    flats: int | None = None
    website: str | None = None
    vacancy_url: str | None = None
    adapter: AdapterName = "page_watch"
    render: bool = False
    projects_url: str | None = None
    newsletter_url: str | None = None
    newsletter_domains: list[str] = Field(default_factory=list)
    waitlist: Literal["open", "closed", "none", "members_only", "unknown"] = "unknown"
    membership: Membership = Field(default_factory=Membership)
    apply_method: Literal[
        "online_form", "email", "pdf", "emonitor", "lottery_registration", "unknown"
    ] = "unknown"
    eligibility: Eligibility = Field(default_factory=Eligibility)
    portal_only_risk: bool = False
    hot: bool = False
    html_list: HtmlListConfig | None = None
    notes: str | None = None
    sources: list[str] = Field(default_factory=list)  # evidence for the entry
    verified: str | None = None  # date of the last manual or live check
    active: bool = True


class Listing(BaseModel):
    id: str
    org_id: str
    org_name: str
    org_type: OrgType
    category: Category = "flat"
    title: str | None = None
    address: str | None = None
    postcode: str | None = None
    municipality: str | None = None
    rooms: float | None = None
    area_m2: float | None = None
    floor: str | None = None
    rent_gross: float | None = None
    rent_net: float | None = None
    subsidy: Subsidy = "unknown"
    available_from: str | None = None
    deadline: str | None = None
    lottery: bool | None = None
    members_only: bool | None = None
    apply_method: str | None = None
    apply_url: str | None = None
    source_url: str
    source_key: str = ""
    notes: str | None = None
    lat: float | None = None
    lon: float | None = None
    first_seen: str = Field(default_factory=now_iso)
    last_seen: str = Field(default_factory=now_iso)
    status: Literal["open", "gone"] = "open"
    eligible: bool | None = None
    reasons: list[str] = Field(default_factory=list)
    score: float | None = None
    user_state: Literal["new", "notified", "skipped", "apply_requested", "applied"] = "new"

    @staticmethod
    def make_id(org_id: str, address: str | None, rooms: float | None, title: str | None,
                floor: str | None = None) -> str:
        key = "|".join([
            org_id,
            slug(address or ""),
            f"{rooms:g}" if rooms is not None else "",
            slug(floor or ""),
            "" if address else slug(title or ""),
        ])
        return f"{org_id}-{hashlib.sha1(key.encode()).hexdigest()[:10]}"


class Project(BaseModel):
    id: str
    org_id: str
    org_name: str
    name: str
    address: str | None = None
    municipality: str | None = None
    flats: int | None = None
    status: str | None = None
    letting_start: str | None = None
    move_in: str | None = None
    source_url: str
    source_key: str = ""
    notes: str | None = None
    first_seen: str = Field(default_factory=now_iso)
    last_seen: str = Field(default_factory=now_iso)
    status_flag: Literal["open", "gone"] = "open"
    reminders_sent: list[str] = Field(default_factory=list)  # e.g. ["90d", "7d"]

    @staticmethod
    def make_id(org_id: str, name: str) -> str:
        return f"{org_id}-p-{hashlib.sha1(slug(name).encode()).hexdigest()[:8]}"


class SourceState(BaseModel):
    """Per-source bookkeeping kept between runs."""

    text_hash: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    last_fetch: str | None = None
    last_success: str | None = None
    last_llm_call: str | None = None
    last_error: str | None = None
    error_count: int = 0
    item_count: int | None = None
    page_kind: str | None = None
