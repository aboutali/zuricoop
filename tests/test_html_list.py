import pytest

from zuricoop.adapters import FetchContext
from zuricoop.adapters.html_list import _number, fetch_html_list, parse_items
from zuricoop.http import FetchError, FetchResult
from zuricoop.models import HtmlListConfig, Org

FIELDS = {"title": "h3", "address": ".address", "rooms": ".rooms", "rent_gross": ".rent",
          "apply_url": "a@href"}


@pytest.mark.parametrize("text,expected", [
    ("3½ Zimmer", 3.5), ("CHF 1'590.–", 1590), ("1’590.-", 1590), ("4,5", 4.5),
    ("2.5", 2.5), ("12 345", 12345), (None, None), ("", None), ("keine", None),
])
def test_number(text, expected):
    assert _number(text) == expected


def test_parse_items(fixtures):
    rows = parse_items((fixtures / "list.html").read_text(), "https://example.ch/frei", ".item", FIELDS)
    assert len(rows) == 2
    assert rows[0]["title"] == "Schöne Wohnung"
    assert rows[0]["apply_url"] == "https://example.ch/objekt/1"
    assert rows[1]["apply_url"] is None


class FakeFetcher:
    def __init__(self, html):
        self.html = html

    def get(self, url, etag=None, last_modified=None, **kw):
        return FetchResult(url=url, status=200, content=self.html.encode(), content_type="text/html")


def test_fetch_html_list(fixtures):
    org = Org(id="x", name="X", html_list=HtmlListConfig(item=".item", fields=FIELDS), adapter="html_list")
    ctx = FetchContext("ua")
    html = (fixtures / "list.html").read_text()
    src = fetch_html_list(org, "https://example.ch/frei", FakeFetcher(html), ctx)
    assert src.extraction.page_kind == "vacancies"
    first = src.extraction.listings[0]
    assert first.rooms == 3.5 and first.rent_gross == 1590
    assert first.municipality == "Zürich"
    assert not src.warnings


def test_fetch_html_list_no_match_warns():
    org = Org(id="x", name="X", html_list=HtmlListConfig(item=".nope", fields=FIELDS), adapter="html_list")
    fetcher = FakeFetcher("<html><body>hi</body></html>")
    src = fetch_html_list(org, "https://example.ch/", fetcher, FetchContext("ua"))
    assert src.extraction.page_kind == "no_vacancies"
    assert src.warnings


def test_fetch_html_list_needs_config():
    with pytest.raises(FetchError):
        fetch_html_list(Org(id="x", name="X"), "https://e.ch/", FakeFetcher(""), FetchContext("ua"))
