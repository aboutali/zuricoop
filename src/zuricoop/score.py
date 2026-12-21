"""A transparent 0-100 score: cheap per room, soon deadline, good chances."""

from __future__ import annotations

from datetime import date

from .models import Listing

# Rough reference: gross rent per room for a cost-rent flat in Zürich (CHF/month).
REFERENCE_RENT_PER_ROOM = 650.0


def score(listing: Listing, today: date | None = None) -> float:
    today = today or date.today()
    points = 50.0
    if listing.rent_gross and listing.rooms:
        per_room = listing.rent_gross / max(listing.rooms, 1)
        points += max(-30.0, min(30.0, (REFERENCE_RENT_PER_ROOM - per_room) / 10))
    if listing.deadline:
        try:
            days = (date.fromisoformat(listing.deadline[:10]) - today).days
            if 0 <= days <= 3:
                points += 10
            elif days < 0:
                points -= 40
        except ValueError:
            pass
    if listing.lottery is False:
        points += 5  # first come: speed pays
    if listing.members_only:
        points -= 15
    if listing.subsidy == "freitragend":
        points += 5
    if listing.org_type in ("city", "foundation"):
        points += 5
    return round(max(0.0, min(100.0, points)), 1)
