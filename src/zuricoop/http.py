"""Polite HTTP fetching: robots.txt, conditional requests, per-host pacing, retries."""

from __future__ import annotations

import logging
import time
import urllib.robotparser
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)


@dataclass
class FetchResult:
    url: str
    status: int
    content: bytes = b""
    content_type: str = ""
    etag: str | None = None
    last_modified: str | None = None

    @property
    def not_modified(self) -> bool:
        return self.status == 304

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


class FetchError(RuntimeError):
    pass


class Fetcher:
    def __init__(self, user_agent: str, min_host_interval: float = 2.0, timeout: float = 30.0):
        self.user_agent = user_agent
        self.min_host_interval = min_host_interval
        self.client = httpx.Client(
            headers={
                "User-Agent": user_agent,
                "Accept-Language": "de-CH,de;q=0.9,en;q=0.5",
            },
            timeout=timeout,
            follow_redirects=True,
            # IPv4 only: CI runners lack IPv6, and a dead IPv6 route ends in a connect timeout.
            transport=httpx.HTTPTransport(local_address="0.0.0.0"),
        )
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}

    def close(self) -> None:
        self.client.close()

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            parser: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                resp = self.client.get(f"{base}/robots.txt")
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                else:
                    parser = None  # no robots.txt: everything allowed
            except httpx.HTTPError:
                parser = None
            self._robots[base] = parser
        parser = self._robots[base]
        return parser is None or parser.can_fetch(self.user_agent, url)

    def _pace(self, url: str) -> None:
        host = urlsplit(url).netloc
        wait = self._last_hit.get(host, 0) + self.min_host_interval - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last_hit[host] = time.monotonic()

    def get(self, url: str, etag: str | None = None, last_modified: str | None = None,
            check_robots: bool = True, retries: int = 2) -> FetchResult:
        if check_robots and not self._allowed(url):
            raise FetchError(f"robots.txt disallows {url}")
        headers = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            self._pace(url)
            try:
                resp = self.client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                last_exc = exc
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(5 * (attempt + 1))
                continue
            if resp.status_code >= 400:
                raise FetchError(f"HTTP {resp.status_code} for {url}")
            return FetchResult(
                url=str(resp.url),
                status=resp.status_code,
                content=resp.content,
                content_type=resp.headers.get("content-type", ""),
                etag=resp.headers.get("etag"),
                last_modified=resp.headers.get("last-modified"),
            )
        raise FetchError(f"{type(last_exc).__name__} for {url}: {last_exc}")


def render(url: str, user_agent: str, wait_ms: int = 2500) -> FetchResult:
    """Render a JavaScript page with Playwright (optional dependency)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise FetchError("Playwright is not installed; install the 'render' extra") from exc
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(user_agent=user_agent, locale="de-CH")
            resp = page.goto(url, wait_until="networkidle", timeout=45_000)
            page.wait_for_timeout(wait_ms)
            html = page.content()
            status = resp.status if resp else 200
        finally:
            browser.close()
    if status >= 400:
        raise FetchError(f"HTTP {status} for {url}")
    return FetchResult(url=url, status=status, content=html.encode(), content_type="text/html")
