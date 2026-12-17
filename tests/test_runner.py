import pytest

from zuricoop.config import Profile
from zuricoop.extract import ExtractedListing, Extraction, ExtractionError
from zuricoop.http import FetchError, FetchResult
from zuricoop.models import Org
from zuricoop.runner import Runner
from zuricoop.store import Store


class FakeFetcher:
    def __init__(self, html="<main>Freie Wohnung</main>", error=None):
        self.html = html
        self.error = error
        self.calls = 0

    def get(self, url, etag=None, last_modified=None, **kw):
        self.calls += 1
        if self.error:
            raise self.error
        return FetchResult(url=url, status=200, content=self.html.encode(), content_type="text/html")


class FakeExtractor:
    def __init__(self, *extractions, budget=100):
        self.queue = list(extractions)
        self.calls = 0
        self.budget = budget

    @property
    def exhausted(self):
        return self.calls >= self.budget

    def extract(self, org_name, url, text, today):
        self.calls += 1
        item = self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]
        if isinstance(item, Exception):
            raise item
        return item


def flat(address="Teststrasse 1", rooms=3.5, **kw):
    kw.setdefault("subsidy", "freitragend")
    kw.setdefault("rent_gross", 1500)
    return ExtractedListing(category="flat", address=address, rooms=rooms, **kw)


def extraction(*listings):
    return Extraction(page_kind="vacancies", listings=list(listings))


def make(settings, tmp_path, fetcher, extractor, org=None):
    store = Store(tmp_path / "data")
    runner = Runner(settings, store, Profile(household_size=3), fetcher, extractor)
    return runner, store


def test_first_run_creates_listing_and_alert(settings, tmp_path, org):
    runner, store = make(settings, tmp_path, FakeFetcher(), FakeExtractor(extraction(flat())))
    report = runner.run([org], "all")
    assert report.new_listings == 1 and report.llm_calls == 1
    listing = next(iter(store.listings.values()))
    assert listing.eligible and listing.status == "open" and listing.score is not None
    assert listing.apply_url == org.vacancy_url
    assert [a.kind for a in report.alerts] == ["listing"]
    assert store.state["testcoop:vacancy"].page_kind == "vacancies"


def test_ineligible_listing_has_no_alert(settings, tmp_path, org):
    big = flat(rooms=6.5)
    runner, store = make(settings, tmp_path, FakeFetcher(), FakeExtractor(extraction(big)))
    report = runner.run([org], "all")
    assert report.new_listings == 1 and report.alerts == []
    assert next(iter(store.listings.values())).eligible is False


def test_unchanged_page_makes_no_llm_call(settings, tmp_path, org):
    extractor = FakeExtractor(extraction(flat()))
    runner, store = make(settings, tmp_path, FakeFetcher(), extractor)
    runner.run([org], "all")
    report = runner.run([org], "all")
    assert extractor.calls == 1
    assert report.unchanged == 1 and report.alerts == []


def test_missing_listing_becomes_gone(settings, tmp_path, org):
    fetcher = FakeFetcher()
    extractor = FakeExtractor(extraction(flat(), flat("Weg 2", 2.5)), extraction(flat()))
    runner, store = make(settings, tmp_path, fetcher, extractor)
    runner.run([org], "all")
    fetcher.html = "<main>Nur noch eine Wohnung</main>"
    report = runner.run([org], "all")
    assert report.gone == 1
    statuses = {listing.address: listing.status for listing in store.listings.values()}
    assert statuses == {"Teststrasse 1": "open", "Weg 2": "gone"}


def test_fetch_error_counts_and_health_alert(settings, tmp_path, org):
    fetcher = FakeFetcher(error=FetchError("boom"))
    runner, store = make(settings, tmp_path, fetcher, FakeExtractor(extraction()))
    for i in (1, 2, 3):
        report = runner.run([org], "all")
        assert store.state["testcoop:vacancy"].error_count == i
        assert len(report.errors) == 1
        assert any(a.kind == "health" for a in report.alerts) == (i == 3)


def test_extraction_error_counts(settings, tmp_path, org):
    runner, store = make(settings, tmp_path, FakeFetcher(), FakeExtractor(ExtractionError("nope")))
    report = runner.run([org], "all")
    assert store.state["testcoop:vacancy"].error_count == 1
    assert "extract" in report.errors[0]


def test_without_extractor_change_alert(settings, tmp_path, org):
    fetcher = FakeFetcher()
    runner, store = make(settings, tmp_path, fetcher, None)
    report = runner.run([org], "all")
    assert [a.kind for a in report.alerts] == ["changed"]
    assert report.llm_calls == 0 and not store.listings
    again = runner.run([org], "all")  # same text: remembered
    assert again.alerts == [] and again.unchanged == 1
    fetcher.html = "<main>Neue Wohnung</main>"
    assert [a.kind for a in runner.run([org], "all").alerts] == ["changed"]


def test_lanes_and_inactive(settings, tmp_path):
    runner, store = make(settings, tmp_path, FakeFetcher(), None)
    hot = Org(id="h", name="H", vacancy_url="https://h.ch/", hot=True)
    inactive = Org(id="i", name="I", vacancy_url="https://i.ch/", active=False)
    assert runner.run([hot, inactive], "normal").checked == 0
    assert runner.run([hot, inactive], "hot").checked == 1
    assert runner.run([hot, inactive], "all", only={"nope"}).checked == 0


def test_extraction_adapter_skips_llm(settings, tmp_path, org, monkeypatch):
    from zuricoop.adapters import ADAPTERS
    from zuricoop.adapters.base import SourceText

    monkeypatch.setitem(ADAPTERS, "page_watch",
                        lambda o, u, f, c: SourceText(url=u, text="x", extraction=extraction(flat())))
    extractor = FakeExtractor(extraction())
    runner, store = make(settings, tmp_path, FakeFetcher(), extractor)
    report = runner.run([org], "all")
    assert extractor.calls == 0 and report.new_listings == 1


def test_gone_listing_reappears_is_announced(settings, tmp_path, org):
    fetcher = FakeFetcher()
    extractor = FakeExtractor(extraction(flat()), extraction(), extraction(flat()))
    runner, store = make(settings, tmp_path, fetcher, extractor)
    runner.run([org], "all")
    fetcher.html = "<main>leer</main>"
    runner.run([org], "all")
    fetcher.html = "<main>wieder da</main>"
    report = runner.run([org], "all")
    assert [a.kind for a in report.alerts] == ["listing"]
    assert next(iter(store.listings.values())).status == "open"


@pytest.mark.parametrize("hot,minutes", [(False, 60), (True, 10)])
def test_llm_min_interval_defers(settings, tmp_path, hot, minutes):
    from dataclasses import replace

    s = replace(settings, llm_min_interval_min=60, llm_min_interval_hot_min=10)
    org = Org(id="o", name="O", vacancy_url="https://o.ch/", hot=hot)
    fetcher = FakeFetcher()
    extractor = FakeExtractor(extraction(flat()))
    runner, store = make(s, tmp_path, fetcher, extractor)
    runner.run([org], "all")
    fetcher.html = "<main>changed</main>"
    runner.run([org], "all")
    assert extractor.calls == 1  # second call deferred
