from zuricoop.textify import html_to_text, json_to_text, stable_hash


def test_html_to_text(fixtures):
    text = html_to_text((fixtures / "page.html").read_text(), "https://example.ch/frei/")
    assert "Freie Wohnungen" in text
    assert "Teststrasse 1" in text
    for junk in ("SCRIPTJUNK", "NavMenuItem", "FooterText", "COOKIETEXT", "HeaderLink"):
        assert junk not in text
    assert "LINKS:" in text
    assert "https://example.ch/wohnung/1" in text
    assert "https://example.org/anmelden" in text
    assert "#top" not in text


def test_html_to_text_no_links(fixtures):
    text = html_to_text((fixtures / "page.html").read_text(), "https://example.ch/", keep_links=False)
    assert "LINKS:" not in text


def test_stable_hash_ignores_volatile():
    a = stable_hash("Wohnung frei\nStand 12:34\n© 2026 Coop")
    b = stable_hash("Wohnung  frei\nStand 23:59:10\n© 2027 Coop")
    assert a == b
    assert a != stable_hash("Wohnung vergeben\nStand 12:34\n© 2026 Coop")


def test_json_to_text(fixtures):
    import json

    data = json.loads((fixtures / "wp.json").read_text())
    text = json_to_text(data)
    assert "TITLE: Wohnung & Garten" in text
    assert "LINK: https://example.ch/wohnung/1" in text
    assert '"rooms": "3.5"' in text
    assert "EXCERPT: Helle Wohnung" in text
    assert "CONTENT: Beschreibung" in text
    assert "---" in text
    assert "Zweite" in text


def test_noise_class_on_root_elements_keeps_page():
    from zuricoop.textify import html_to_text

    html = ('<html class="cookie-consent-on"><body class="has-cookie-banner">'
            '<main class="cookie-wrapper"><p>3.5 Zimmer frei</p></main>'
            '<div class="cookie-banner">Akzeptieren</div></body></html>')
    text = html_to_text(html, "https://example.org/")
    assert "3.5 Zimmer frei" in text
    assert "Akzeptieren" not in text
