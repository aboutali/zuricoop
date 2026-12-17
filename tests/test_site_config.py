import json

import pytest
import yaml

from zuricoop.config import ROOT, load_orgs
from zuricoop.site.build import build
from zuricoop.store import Store


def test_build(tmp_path, listing, org):
    store = Store(tmp_path / "data")
    store.listings["l1"] = listing(eligible=True, reasons=["r"], user_state="applied", rooms=3)
    out = build([org], store, tmp_path / "site")
    assert out.name == "index.html" and out.exists()
    assert (tmp_path / "site" / "index.html").read_text().strip()
    data = json.loads((tmp_path / "site" / "data.json").read_text())
    assert data["listings"][0]["rooms"] == 3
    for key in ("eligible", "reasons", "user_state"):
        assert key not in data["listings"][0]
    assert data["orgs"][0]["id"] == "testcoop"


def test_load_real_registry():
    orgs = load_orgs(ROOT / "registry")
    assert len(orgs) >= 60
    assert len({o.id for o in orgs}) == len(orgs)


def test_duplicate_ids_rejected(tmp_path):
    (tmp_path / "orgs.yaml").write_text(yaml.safe_dump([{"id": "a", "name": "A"}]))
    (tmp_path / "orgs_more.yaml").write_text(yaml.safe_dump([{"id": "a", "name": "A2"}]))
    with pytest.raises(ValueError, match="duplicate"):
        load_orgs(tmp_path)


def test_load_orgs_ok(tmp_path):
    (tmp_path / "orgs.yaml").write_text(yaml.safe_dump([{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]))
    assert [o.id for o in load_orgs(tmp_path)] == ["a", "b"]
