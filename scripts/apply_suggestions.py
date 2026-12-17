"""Apply probe suggestions (suggestions.yaml from `zuricoop probe`) to registry/*.yaml.

Run: uv run python scripts/apply_suggestions.py probe-out/suggestions.yaml

Rules:
- A suggested vacancy, projects or newsletter page fills an empty field only.
- A redirect target (final URL of an existing vacancy page) replaces the old URL.
- Flags (render, portal_only_risk) are set to true.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from zuricoop.config import ROOT

REG = ROOT / "registry"
FILL_ONLY = {"projects_url", "newsletter_url"}


def header(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            lines.append(line)
        else:
            break
    return "\n".join(lines).rstrip() + "\n\n"


def apply(patch: dict[str, dict]) -> list[str]:
    changes = []
    for path in sorted(REG.glob("orgs*.yaml")):
        text = path.read_text()
        entries = yaml.safe_load(text) or []
        touched = False
        for entry in entries:
            fix = patch.get(entry["id"])
            if not fix:
                continue
            for key, value in fix.items():
                if key in FILL_ONLY and entry.get(key):
                    continue
                if entry.get(key) == value:
                    continue
                changes.append(f"{entry['id']}: {key} {entry.get(key)!r} -> {value!r}")
                entry[key] = value
                touched = True
        if touched:
            path.write_text(header(text) + yaml.safe_dump(entries, allow_unicode=True, sort_keys=False,
                                                           width=110))
    return changes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("suggestions", type=Path)
    args = parser.parse_args()
    patch = yaml.safe_load(args.suggestions.read_text()) or {}
    for line in apply(patch):
        print(line)


if __name__ == "__main__":
    main()
