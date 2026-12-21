import json

from zuricoop.store import Store


def test_save_omits_personal_fields(tmp_path, listing):
    store = Store(tmp_path / "data")
    store.listings["l1"] = listing(eligible=True, reasons=["warn: x"], user_state="skipped", rooms=3)
    store.save()
    line = json.loads((tmp_path / "data" / "listings.jsonl").read_text().splitlines()[0])
    assert "eligible" not in line and "reasons" not in line and "user_state" not in line
    assert line["rooms"] == 3
    assert not (tmp_path / "private").exists()


def test_roundtrip_with_private_dir(tmp_path, listing):
    store = Store(tmp_path / "data", tmp_path / "private")
    store.listings["l1"] = listing(user_state="applied")
    store.listings["l2"] = listing(id="l2")
    store.source("a:vacancy").error_count = 2
    store.meta["telegram_offset"] = 5
    store.save()
    private = json.loads((tmp_path / "private" / "user_state.json").read_text())
    assert private == {"listings": {"l1": "applied"}}
    again = Store(tmp_path / "data", tmp_path / "private")
    assert again.listings["l1"].user_state == "applied"
    assert again.listings["l2"].user_state == "new"
    assert again.state["a:vacancy"].error_count == 2
    assert again.meta["telegram_offset"] == 5


def test_without_private_dir_state_is_lost(tmp_path, listing):
    store = Store(tmp_path / "data")
    store.listings["l1"] = listing(user_state="applied")
    store.save()
    assert Store(tmp_path / "data").listings["l1"].user_state == "new"
