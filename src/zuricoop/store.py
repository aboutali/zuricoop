"""JSON-lines storage for listings, projects and per-source state.

The data directory is public (it lives on the `data` branch of a public repo). Fields derived
from the private profile (eligibility and reasons) are never written there. The user's own
decisions (skip, apply) go to an optional private directory (ZURICOOP_PRIVATE_DIR).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from .models import Listing, Project, SourceState

T = TypeVar("T", bound=BaseModel)
PERSONAL_FIELDS = {"eligible", "reasons", "user_state"}


def _read_jsonl(path: Path, model: type[T]) -> list[T]:
    if not path.exists():
        return []
    return [model.model_validate_json(line) for line in path.read_text().splitlines() if line.strip()]


def _write_jsonl(path: Path, items: list[BaseModel], key: str, exclude: set[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    items = sorted(items, key=lambda i: getattr(i, key))
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(i.model_dump_json(exclude_none=True, exclude=exclude) + "\n" for i in items))
    tmp.replace(path)


class Store:
    def __init__(self, data_dir: Path, private_dir: Path | None = None):
        self.dir = data_dir
        self.private_dir = private_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.listings: dict[str, Listing] = {
            item.id: item for item in _read_jsonl(self.dir / "listings.jsonl", Listing)
        }
        self.projects: dict[str, Project] = {
            item.id: item for item in _read_jsonl(self.dir / "projects.jsonl", Project)
        }
        state_path = self.dir / "state.json"
        raw = json.loads(state_path.read_text()) if state_path.exists() else {}
        self.state: dict[str, SourceState] = {
            k: SourceState.model_validate(v) for k, v in raw.get("sources", {}).items()
        }
        self.meta: dict = raw.get("meta", {})
        self.private: dict = {}
        if private_dir and (private_dir / "user_state.json").exists():
            self.private = json.loads((private_dir / "user_state.json").read_text())
            for listing_id, user_state in self.private.get("listings", {}).items():
                if listing_id in self.listings:
                    self.listings[listing_id].user_state = user_state

    def source(self, key: str) -> SourceState:
        return self.state.setdefault(key, SourceState())

    def save(self) -> None:
        _write_jsonl(self.dir / "listings.jsonl", list(self.listings.values()), "id", PERSONAL_FIELDS)
        _write_jsonl(self.dir / "projects.jsonl", list(self.projects.values()), "id")
        payload = {
            "meta": self.meta,  # only counters such as the Telegram update offset
            "sources": {k: v.model_dump(exclude_none=True) for k, v in sorted(self.state.items())},
        }
        (self.dir / "state.json").write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n")
        if self.private_dir:
            self.private_dir.mkdir(parents=True, exist_ok=True)
            private = {
                "listings": {
                    i.id: i.user_state for i in self.listings.values() if i.user_state not in ("new",)
                },
            }
            (self.private_dir / "user_state.json").write_text(json.dumps(private, indent=1) + "\n")
