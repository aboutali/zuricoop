from datetime import date

import pytest

from zuricoop.config import Profile
from zuricoop.models import Eligibility, Org
from zuricoop.rules import check, min_rent_for_income
from zuricoop.score import score


def _org(**elig) -> Org:
    return Org(id="o", name="O", eligibility=Eligibility(**elig))


def test_min_rent_for_income():
    assert min_rent_for_income(Profile(), 4) is None
    assert min_rent_for_income(Profile(taxable_income=96_000), 4) == pytest.approx(2000)
    p = Profile(taxable_income=96_000, taxable_wealth=300_000)  # +10'000 income
    assert min_rent_for_income(p, 4) == pytest.approx(106_000 / 48)


def test_accepts_fitting_flat(listing):
    ok, reasons = check(listing(rooms=3.5, rent_gross=1500, subsidy="freitragend"), _org(),
                        Profile(household_size=3))
    assert ok and reasons == []


def test_rejects_subsidised_unless_included(listing):
    flat = listing(rooms=3, subsidy="subventioniert")
    ok, reasons = check(flat, _org(), Profile())
    assert not ok and any("subsidised" in r for r in reasons)
    ok, _ = check(flat, _org(), Profile(include_subsidised=True))
    assert ok


def test_unknown_subsidy_warns(listing):
    ok, reasons = check(listing(rooms=3), _org(), Profile())
    assert ok and "warn: subsidy status unknown" in reasons


def test_occupancy_rule(listing):
    flat = listing(rooms=4.5, subsidy="freitragend")
    ok, reasons = check(flat, _org(), Profile(household_size=1))
    assert not ok and any("occupancy" in r for r in reasons)
    ok, _ = check(flat, _org(occupancy_rule=False), Profile(household_size=1))
    assert ok


def test_income_ceiling(listing):
    org = _org(income_ceiling_factor=4)
    flat = listing(rooms=3, rent_gross=1500, subsidy="freitragend")
    ok, reasons = check(flat, org, Profile(taxable_income=96_000))  # needs >= 2000
    assert not ok and any("income above ceiling" in r for r in reasons)
    ok, _ = check(flat, org, Profile(taxable_income=60_000))
    assert ok
    ok, reasons = check(flat, org, Profile())
    assert ok and any("income ceiling not checked" in r for r in reasons)


def test_other_filters(listing):
    p = Profile(max_rent_gross=1400, min_rooms=3, max_rooms=4, municipalities=["Zürich"])
    org = _org()
    assert not check(listing(rooms=3.5, rent_gross=1500, subsidy="freitragend"), org, p)[0]
    assert not check(listing(rooms=2, rent_gross=1000, subsidy="freitragend"), org, p)[0]
    assert not check(listing(rooms=5, rent_gross=1000, subsidy="freitragend"), org, p)[0]
    uster = listing(rooms=3.5, rent_gross=1000, municipality="Uster", subsidy="freitragend")
    assert not check(uster, org, p)[0]
    assert check(listing(rooms=3.5, rent_gross=1000, municipality="Zürich", subsidy="freitragend"), org, p)[0]
    assert not check(listing(category="parking"), org, Profile())[0]
    ok, reasons = check(listing(rooms=3, members_only=True, subsidy="freitragend"), org, Profile())
    assert ok and "warn: members only" in reasons


def test_org_requirements(listing):
    flat = listing(subsidy="freitragend")
    assert not check(flat, _org(city_residence=True), Profile(city_resident=False))[0]
    assert not check(flat, _org(min_age=50), Profile(age=40))[0]
    assert not check(flat, _org(min_age=50), Profile())[0]
    assert not check(flat, _org(min_children=1), Profile(children=0))[0]
    assert check(flat, _org(min_children=1), Profile(children=2))[0]


def test_score_cheaper_is_higher(listing):
    today = date(2026, 1, 1)
    cheap = listing(rooms=3, rent_gross=1500)
    dear = listing(rooms=3, rent_gross=2400)
    assert score(cheap, today) > score(dear, today)
    assert 0 <= score(dear, today) <= 100


def test_score_deadline(listing):
    today = date(2026, 1, 10)
    base = score(listing(rooms=3, rent_gross=1800, deadline="2026-03-01"), today)
    past = score(listing(rooms=3, rent_gross=1800, deadline="2026-01-01"), today)
    soon = score(listing(rooms=3, rent_gross=1800, deadline="2026-01-12"), today)
    assert past < base < soon
