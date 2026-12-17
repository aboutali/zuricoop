"""Write registry/waitlists.md and registry/memberships.md from the registry YAML files.

Run: uv run python scripts/registry_docs.py
"""

from __future__ import annotations

from datetime import date

from zuricoop.config import ROOT, load_orgs
from zuricoop.models import Org

REG = ROOT / "registry"


def chf(value: float | None) -> str:
    return f"CHF {value:,.0f}".replace(",", "'") if value else "?"


def link(org: Org) -> str:
    url = org.website if org.adapter == "wp_json" else (org.vacancy_url or org.website)
    return f"[{org.name}]({url})" if url else org.name


def waitlists(orgs: list[Org]) -> str:
    order = {"open": 0, "members_only": 1, "unknown": 2, "closed": 3, "none": 4}
    rows = sorted(orgs, key=lambda o: (order[o.waitlist], o.municipality != "Zürich", -(o.flats or 0)))
    lines = [
        "# Waitlists and application channels",
        "",
        f"Generated {date.today().isoformat()} from `registry/*.yaml`. Values come from web research;",
        "check each entry on the organisation's site before you register.",
        "",
        "| Waitlist | What to do |",
        "|---|---|",
        "| open | Register now. Registrations often expire after 12 months. |",
        "| members_only | Join the cooperative first; vacancies go to members. |",
        "| unknown | Check the site; ask by email if it shows nothing. |",
        "| closed | Watch the newsletter for a reopening. |",
        "| none | No list; apply per vacancy. The scraper covers these. |",
        "",
        "| Organisation | Municipality | Flats | Waitlist | Apply method | Notes |",
        "|---|---|---|---|---|---|",
    ]
    for o in rows:
        note = (o.notes or "").replace("|", "/")
        if len(note) > 140:
            note = note[:137] + "..."
        lines.append(f"| {link(o)} | {o.municipality} | {o.flats or '?'} | {o.waitlist} | "
                     f"{o.apply_method} | {note} |")
    return "\n".join(lines) + "\n"


def memberships(orgs: list[Org]) -> str:
    members = [o for o in orgs if o.membership.member_priority or o.waitlist == "members_only"]

    def flats_per_kchf(o: Org) -> float | None:
        cost = (o.membership.share_chf or 0) + (o.membership.fee_chf or 0)
        return (o.flats / cost * 1000) if (o.flats and cost) else None

    members.sort(key=lambda o: (-(flats_per_kchf(o) or 0), -(o.flats or 0)))
    lines = [
        "# Membership shortlist",
        "",
        f"Generated {date.today().isoformat()}.",
        "These organisations give members priority or rent to members only.",
        "Share capital (Anteilscheine) is usually refunded when you leave; the entry fee is not.",
        "The ranking puts known flats per CHF 1,000 first, then size.",
        "'?' means the live check is still open.",
        "",
        "| Organisation | Municipality | Flats | Share capital | Entry fee | Flats per CHF 1,000 "
        "| Waitlist |",
        "|---|---|---|---|---|---|---|",
    ]
    for o in members:
        ratio = flats_per_kchf(o)
        lines.append(f"| {link(o)} | {o.municipality} | {o.flats or '?'} | {chf(o.membership.share_chf)} | "
                     f"{chf(o.membership.fee_chf)} | {f'{ratio:.0f}' if ratio else '?'} | {o.waitlist} |")
    lines += ["", "Pick the memberships you want and list their ids under `memberships` in your profile.",
              "The bot then treats members-only flats there as open."]
    return "\n".join(lines) + "\n"


def main() -> None:
    orgs = [o for o in load_orgs(REG) if o.active]
    (REG / "waitlists.md").write_text(waitlists(orgs))
    (REG / "memberships.md").write_text(memberships(orgs))
    print(f"wrote waitlists.md and memberships.md for {len(orgs)} organisations")


if __name__ == "__main__":
    main()
