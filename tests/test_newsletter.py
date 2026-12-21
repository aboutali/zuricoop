from zuricoop.adapters.newsletter import match_org, message_text, org_domains
from zuricoop.models import Org


def test_match_org():
    a = Org(id="a", name="A", website="https://www.coop-a.ch/", newsletter_domains=["news.coop-a.ch"])
    b = Org(id="b", name="B", website="coop-b.ch")
    domains = org_domains([a, b])
    assert match_org("Coop A <info@coop-a.ch>", domains) is a
    assert match_org("x@mail.news.coop-a.ch", domains) is a  # subdomain
    assert match_org("x@news.coop-a.ch", domains) is a
    assert match_org("B <x@coop-b.ch>", domains) is b
    assert match_org("spam@evil.com", domains) is None
    assert match_org("x@notcoop-a.ch", domains) is None
    assert match_org("garbage", domains) is None


def test_message_text():
    import email

    msg = email.message_from_string(
        "From: a@b.ch\nContent-Type: text/plain; charset=utf-8\n\nHallo Wohnung")
    assert "Hallo Wohnung" in message_text(msg)
