import json

from zuricoop.notify.telegram import dump_alert, format_listing
from zuricoop.runner import Alert


def test_format_listing(listing):
    item = listing(org_name="Bau <&> Coop", address="Weg 1", municipality="Zürich", rooms=3.5,
                   rent_gross=1590, score=71, notes="<script>", reasons=["warn: subsidy status unknown"],
                   deadline="2026-02-01")
    text, buttons = format_listing(item)
    assert "Bau &lt;&amp;&gt; Coop" in text
    assert "&lt;script&gt;" in text and "<script>" not in text
    assert "3.5 rooms" in text and "CHF 1'590 gross" in text
    assert "subsidy status unknown" in text and "2026-02-01" in text
    assert [b.get("callback_data") for b in buttons[0]][1:] == ["apply:l1", "skip:l1"]


def test_dump_alert(listing, org):
    out = json.loads(dump_alert(Alert("listing", org, "t", "u", listing=listing(rooms=2))))
    assert out["kind"] == "listing" and "2 rooms" in out["text"]
    out = json.loads(dump_alert(Alert("health", org, "failing", "https://x")))
    assert out == {"kind": "health", "text": "failing", "url": "https://x"}
