"""Read organisation newsletters from a dedicated IMAP mailbox.

Only mail from sender domains that belong to a registry organisation is processed.
Environment: IMAP_HOST, IMAP_USER, IMAP_PASSWORD, optional IMAP_FOLDER (default INBOX).
"""

from __future__ import annotations

import email
import imaplib
import logging
import os
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parseaddr
from urllib.parse import urlsplit

from ..models import Org
from ..textify import html_to_text

log = logging.getLogger(__name__)


def org_domains(orgs: list[Org]) -> dict[str, Org]:
    out: dict[str, Org] = {}
    for org in orgs:
        domains = list(org.newsletter_domains)
        if org.website:
            host = urlsplit(org.website if "//" in org.website else f"https://{org.website}").netloc
            if host:
                domains.append(host.removeprefix("www."))
        for domain in domains:
            out[domain.lower()] = org
    return out


def match_org(sender: str, domains: dict[str, Org]) -> Org | None:
    addr = parseaddr(sender)[1].lower()
    host = addr.rpartition("@")[2]
    while host:
        if host in domains:
            return domains[host]
        if "." not in host:
            break
        host = host.split(".", 1)[1]
    return None


def message_text(msg: Message) -> str:
    plain, html_part = None, None
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = part.get_content_type()
        if part.get_content_disposition() == "attachment":
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        charset = part.get_content_charset() or "utf-8"
        text = payload.decode(charset, errors="replace")
        if ctype == "text/plain" and plain is None:
            plain = text
        elif ctype == "text/html" and html_part is None:
            html_part = text
    if html_part:
        return html_to_text(html_part, "")
    return plain or ""


def fetch_unseen(orgs: list[Org], mark_seen: bool = True) -> list[tuple[Org, str, str, str]]:
    """Return (org, message_id, subject, text) for unseen mails from registry domains."""
    host, user, password = (os.environ.get(k) for k in ("IMAP_HOST", "IMAP_USER", "IMAP_PASSWORD"))
    if not (host and user and password):
        log.info("IMAP not configured; skipping newsletters")
        return []
    domains = org_domains(orgs)
    out: list[tuple[Org, str, str, str]] = []
    with imaplib.IMAP4_SSL(host) as imap:
        imap.login(user, password)
        imap.select(os.environ.get("IMAP_FOLDER", "INBOX"))
        _, data = imap.search(None, "UNSEEN")
        for num in data[0].split():
            _, parts = imap.fetch(num, "(BODY.PEEK[])")
            msg = email.message_from_bytes(parts[0][1])
            org = match_org(msg.get("From", ""), domains)
            if org is None:
                continue  # leave unknown senders unread for the user
            subject = str(make_header(decode_header(msg.get("Subject", ""))))
            msg_id = (msg.get("Message-ID") or num.decode()).strip("<>")
            out.append((org, msg_id, subject, message_text(msg)))
            if mark_seen:
                imap.store(num, "+FLAGS", "\\Seen")
    return out
