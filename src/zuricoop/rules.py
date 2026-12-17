"""Eligibility checks: decide which listings the household can actually get."""

from __future__ import annotations

from .config import Profile
from .models import Listing, Org


def min_rent_for_income(profile: Profile, factor: float) -> float | None:
    """City rule: income at move-in <= factor x annual gross rent.

    Returns the lowest monthly gross rent the household may take, or None if unknown.
    """
    if profile.taxable_income is None:
        return None
    income = profile.taxable_income
    if profile.taxable_wealth:
        income += max(0.0, profile.taxable_wealth - profile.wealth_allowance) * profile.wealth_share
    return income / (factor * 12)


def check(listing: Listing, org: Org, profile: Profile) -> tuple[bool, list[str]]:
    """Return (eligible, reasons). Reasons explain a rejection or carry warnings ("warn: ...")."""
    reasons: list[str] = []
    ok = True

    def reject(msg: str) -> None:
        nonlocal ok
        ok = False
        reasons.append(msg)

    if listing.category in profile.exclude_categories:
        reject(f"category {listing.category}")
    if listing.subsidy == "subventioniert" and not profile.include_subsidised:
        reject("subsidised flat (income limits)")
    elif listing.subsidy == "unknown":
        reasons.append("warn: subsidy status unknown")

    elig = org.eligibility
    if elig.city_residence and not profile.city_resident:
        reject("requires residence in the City of Zürich")
    if elig.min_age and (profile.age is None or profile.age < elig.min_age):
        reject(f"minimum age {elig.min_age}")
    if elig.min_children and profile.children < elig.min_children:
        reject(f"needs {elig.min_children}+ children")

    if elig.income_ceiling_factor and listing.rent_gross:
        floor = min_rent_for_income(profile, elig.income_ceiling_factor)
        if floor is not None and listing.rent_gross < floor:
            reject(f"income above ceiling (needs gross rent ≥ CHF {floor:,.0f})")
        elif floor is None:
            reasons.append("warn: income ceiling not checked (no income in profile)")

    if listing.rooms is not None:
        if elig.occupancy_rule and profile.household_size is not None:
            if profile.household_size < listing.rooms - 1:
                reject(f"occupancy rule: {listing.rooms:g} rooms need ≥ {listing.rooms - 1:g} persons")
        if profile.min_rooms is not None and listing.rooms < profile.min_rooms:
            reject(f"fewer than {profile.min_rooms:g} rooms")
        if profile.max_rooms is not None and listing.rooms > profile.max_rooms:
            reject(f"more than {profile.max_rooms:g} rooms")

    if profile.max_rent_gross and listing.rent_gross and listing.rent_gross > profile.max_rent_gross:
        reject(f"rent above CHF {profile.max_rent_gross:,.0f}")

    if profile.municipalities and listing.municipality:
        if listing.municipality not in profile.municipalities:
            reject(f"municipality {listing.municipality} not preferred")

    if listing.members_only and org.id not in profile.memberships:
        reasons.append("warn: members only")
    return ok, reasons
