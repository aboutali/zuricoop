"""Coverage and health report per organisation."""

from __future__ import annotations

from .models import Org
from .store import Store


def rows(orgs: list[Org], store: Store) -> list[dict]:
    out = []
    for org in orgs:
        st = store.state.get(f"{org.id}:vacancy")
        open_count = sum(
            1 for item in store.listings.values() if item.org_id == org.id and item.status == "open"
        )
        if not org.active:
            status = "inactive"
        elif not org.vacancy_url:
            status = "no vacancy page"
        elif st is None or st.last_fetch is None:
            status = "never checked"
        elif st.error_count:
            status = f"failing x{st.error_count}"
        elif st.page_kind == "irrelevant":
            status = "page moved?"
        else:
            status = "ok"
        out.append({
            "id": org.id,
            "name": org.name,
            "type": org.type,
            "municipality": org.municipality,
            "status": status,
            "page_kind": st.page_kind if st else None,
            "last_success": st.last_success if st else None,
            "last_error": st.last_error if st else None,
            "open_listings": open_count,
            "vacancy_url": org.vacancy_url,
            "portal_only_risk": org.portal_only_risk,
            "waitlist": org.waitlist,
        })
    return out


def render_table(data: list[dict]) -> str:
    header = f"{'id':<22} {'status':<18} {'open':>4}  {'last success':<26} municipality"
    lines = [header, "-" * len(header)]
    for row in sorted(data, key=lambda r: (r["status"] != "ok", r["id"])):
        lines.append(
            f"{row['id']:<22} {row['status']:<18} {row['open_listings']:>4}  "
            f"{(row['last_success'] or '-'):<26} {row['municipality']}"
        )
    counts: dict[str, int] = {}
    for row in data:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    lines.append("")
    lines.append("  ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    return "\n".join(lines)
