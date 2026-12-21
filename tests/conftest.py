from __future__ import annotations

from pathlib import Path

import pytest

from zuricoop.config import Profile, Settings
from zuricoop.models import Listing, Org

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data", registry_dir=tmp_path / "registry", llm_model="test",
        llm_budget=10, llm_min_interval_min=0, llm_min_interval_hot_min=0, grace_days=3,
        user_agent="test",
    )


@pytest.fixture
def org() -> Org:
    return Org(id="testcoop", name="Test Coop", vacancy_url="https://example.ch/frei")


@pytest.fixture
def profile() -> Profile:
    return Profile(household_size=3, taxable_income=80_000)


def make_listing(**kw) -> Listing:
    base = dict(id="l1", org_id="testcoop", org_name="Test Coop", org_type="coop",
                source_url="https://example.ch/frei", source_key="testcoop:vacancy")
    base.update(kw)
    return Listing(**base)


@pytest.fixture
def listing():
    return make_listing
