from zuricoop.discover import _best_link, _links, classify, parse_directory


def test_parse_directory(fixtures):
    cands = parse_directory((fixtures / "directory.html").read_text(), "https://www.wbg-zh.ch/mitglieder/")
    by_host = {c.website: c for c in cands}
    assert set(by_host) == {"https://www.baugenossenschaft-test.ch/", "https://wohnen-beispiel.ch/"}
    c = by_host["https://www.baugenossenschaft-test.ch/"]
    assert c.name == "Baugenossenschaft Test" and c.municipality == "Zürich"
    assert by_host["https://wohnen-beispiel.ch/"].municipality == "Winterthur"
    assert c.sources == ["https://www.wbg-zh.ch/mitglieder/"]


def test_best_link(fixtures):
    from zuricoop.discover import VACANCY_WORDS

    links = _links((fixtures / "home.html").read_text(), "https://coop.ch/")
    url, score = _best_link(links, VACANCY_WORDS, "coop.ch")
    assert url == "https://coop.ch/freie-wohnungen" and score > 0
    assert _best_link(links, ["newsletter"], "coop.ch") == (None, 0)


def test_classify():
    assert classify("Stiftung Alterswohnungen") == "foundation"
    assert classify("Stadt Uster") == "municipality"
    assert classify("Gemeinde Foo") == "municipality"
    assert classify("Baugenossenschaft X") == "coop"
