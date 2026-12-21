"""Paths, settings and the private user profile."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from .models import Org

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    registry_dir: Path
    llm_model: str
    llm_budget: int
    llm_min_interval_min: int
    llm_min_interval_hot_min: int
    grace_days: int
    user_agent: str

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            data_dir=Path(os.environ.get("ZURICOOP_DATA_DIR", ROOT / "data")),
            registry_dir=Path(os.environ.get("ZURICOOP_REGISTRY_DIR", ROOT / "registry")),
            llm_model=os.environ.get("ZURICOOP_LLM_MODEL", "claude-haiku-5-5"),
            llm_budget=int(os.environ.get("ZURICOOP_LLM_BUDGET", "40")),
            llm_min_interval_min=int(os.environ.get("ZURICOOP_LLM_MIN_INTERVAL_MIN", "60")),
            llm_min_interval_hot_min=int(os.environ.get("ZURICOOP_LLM_MIN_INTERVAL_HOT_MIN", "10")),
            grace_days=int(os.environ.get("ZURICOOP_GRACE_DAYS", "3")),
            user_agent=os.environ.get(
                "ZURICOOP_USER_AGENT",
                "zuricoop/0.1 (+https://github.com/aboutali/zuricoop; personal flat search)",
            ),
        )


class Profile(BaseModel):
    """Private household data. Never commit it; pass it via the ZURICOOP_PROFILE secret."""

    household_size: int | None = None
    children: int = 0
    age: int | None = None
    city_resident: bool = True
    taxable_income: float | None = None
    taxable_wealth: float | None = None
    # Share of taxable wealth above the allowance that counts as income (sources differ).
    wealth_allowance: float = 100_000
    wealth_share: float = 1 / 20
    include_subsidised: bool = False
    max_rent_gross: float | None = None
    min_rooms: float | None = None
    max_rooms: float | None = None
    municipalities: list[str] = Field(default_factory=list)
    exclude_categories: list[str] = Field(default_factory=lambda: ["commercial", "parking", "other"])
    # Org ids where the household holds a membership; members-only flats there count as open.
    memberships: list[str] = Field(default_factory=list)

    @classmethod
    def load(cls) -> Profile:
        raw = os.environ.get("ZURICOOP_PROFILE")
        if raw:
            data = json.loads(raw) if raw.lstrip().startswith("{") else yaml.safe_load(raw)
            return cls.model_validate(data or {})
        path = Path(os.environ.get("ZURICOOP_PROFILE_FILE", ROOT / "profile.yaml"))
        if path.exists():
            return cls.model_validate(yaml.safe_load(path.read_text()) or {})
        return cls()


def load_orgs(registry_dir: Path) -> list[Org]:
    orgs: list[Org] = []
    seen: set[str] = set()
    for path in sorted(registry_dir.glob("orgs*.yaml")):
        for raw in yaml.safe_load(path.read_text()) or []:
            org = Org.model_validate(raw)
            if org.id in seen:
                raise ValueError(f"duplicate org id {org.id} in {path.name}")
            seen.add(org.id)
            orgs.append(org)
    return orgs
