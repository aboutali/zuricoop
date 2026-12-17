"""Command line: zuricoop run | newsletter | telegram-poll | discover | health | site."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .config import ROOT, Profile, Settings, load_orgs
from .enrich import Geocoder
from .extract import Extractor
from .http import Fetcher
from .runner import Runner, RunReport
from .store import Store

log = logging.getLogger("zuricoop")


def _store(settings: Settings) -> Store:
    private = os.environ.get("ZURICOOP_PRIVATE_DIR")
    return Store(settings.data_dir, Path(private) if private else None)


def _extractor(settings: Settings, no_llm: bool) -> Extractor | None:
    if no_llm:
        return None
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        log.warning("no Anthropic credentials: changed pages are reported, not parsed")
        return None
    return Extractor(settings.llm_model, settings.llm_budget)


def _deliver(report: RunReport, dry_run: bool) -> None:
    from .notify.telegram import Telegram, dump_alert

    telegram = None if dry_run else Telegram.from_env()
    for alert in report.alerts:
        if telegram is None:
            print(dump_alert(alert))
            continue
        try:
            telegram.send_alert(alert)
        except Exception as exc:  # noqa: BLE001 - keep delivering the rest
            log.error("telegram: %s", exc)


def cmd_run(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    orgs = load_orgs(settings.registry_dir)
    store = _store(settings)
    fetcher = Fetcher(settings.user_agent)
    geocoder = None if args.no_geocode else Geocoder(fetcher, settings.data_dir / "geocode.json")
    runner = Runner(settings, store, Profile.load(), fetcher, _extractor(settings, args.no_llm), geocoder)
    only = set(args.org) if args.org else None
    report = runner.run(orgs, args.lane, only)
    if args.lane in ("hot", "all") and not args.org:
        report_nl = _newsletters(runner, orgs, args.dry_run)
        report.alerts += report_nl.alerts
        report.errors += report_nl.errors
    _deliver(report, args.dry_run)
    if not args.dry_run:
        store.save()
        if geocoder:
            geocoder.save()
    fetcher.close()
    log.info(report.summary())
    for err in report.errors:
        log.info("error: %s", err)
    return 0


def _newsletters(runner: Runner, orgs, dry_run: bool) -> RunReport:
    from .adapters.newsletter import fetch_unseen

    report = RunReport()
    try:
        mails = fetch_unseen(orgs, mark_seen=not dry_run)
    except Exception as exc:  # noqa: BLE001
        report.errors.append(f"newsletter: {exc}")
        return report
    for org, msg_id, subject, text in mails:
        key = f"{org.id}:newsletter"
        runner.ingest_text(org, key, f"mailto:newsletter/{msg_id}", f"Subject: {subject}\n\n{text}", report)
    return report


def cmd_telegram_poll(args: argparse.Namespace) -> int:
    from .notify.telegram import Telegram

    settings = Settings.from_env()
    telegram = Telegram.from_env()
    if telegram is None:
        log.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")
        return 0
    store = _store(settings)
    actions = telegram.poll_callbacks(store)
    for action, listing_id in actions:
        print(f"{action}\t{listing_id}")
    store.save()
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    from .health import render_table, rows

    settings = Settings.from_env()
    data = rows(load_orgs(settings.registry_dir), _store(settings))
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
    else:
        print(render_table(data))
    return 0


def cmd_site(args: argparse.Namespace) -> int:
    from .site.build import build

    settings = Settings.from_env()
    path = build(load_orgs(settings.registry_dir), _store(settings), Path(args.out))
    print(path)
    return 0


def cmd_discover(args: argparse.Namespace) -> int:
    from .discover import discover, dump, load_excluded

    settings = Settings.from_env()
    fetcher = Fetcher(settings.user_agent, min_host_interval=1.0, timeout=20)
    entries = discover(fetcher, load_orgs(settings.registry_dir), limit=args.limit,
                       extra_directories=args.directory, excluded=load_excluded(settings.registry_dir))
    fetcher.close()
    text = dump(entries)
    if args.out == "-":
        sys.stdout.write(text)
    else:
        Path(args.out).write_text(text)
        print(f"{len(entries)} candidates -> {args.out}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    from .probe import default_fetcher, probe, render_markdown, suggestions_yaml

    settings = Settings.from_env()
    fetcher = default_fetcher(settings)
    only = set(args.org) if args.org else None
    rows = probe(fetcher, load_orgs(settings.registry_dir), only)
    fetcher.close()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "probe.md").write_text(render_markdown(rows))
    (out / "probe.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    (out / "suggestions.yaml").write_text(suggestions_yaml(rows))
    print(render_markdown(rows))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    settings = Settings.from_env()
    orgs = load_orgs(settings.registry_dir)
    missing = [o.id for o in orgs if o.active and not o.vacancy_url]
    print(f"{len(orgs)} organisations, {len(orgs) - len(missing)} with a vacancy page")
    if missing:
        print("without vacancy page: " + ", ".join(missing))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zuricoop")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="check organisation pages and alert on new flats")
    run.add_argument("--lane", choices=["hot", "normal", "daily", "all"], default="all")
    run.add_argument("--org", action="append", help="only this org id (repeatable)")
    run.add_argument("--dry-run", action="store_true", help="print alerts, do not save or send")
    run.add_argument("--no-llm", action="store_true", help="report page changes without parsing")
    run.add_argument("--no-geocode", action="store_true")
    run.set_defaults(func=cmd_run)

    poll = sub.add_parser("telegram-poll", help="read Apply/Skip button presses")
    poll.set_defaults(func=cmd_telegram_poll)

    health = sub.add_parser("health", help="coverage and failure report")
    health.add_argument("--json", action="store_true")
    health.set_defaults(func=cmd_health)

    site = sub.add_parser("site", help="build the static dashboard")
    site.add_argument("--out", default=str(ROOT / "site-build"))
    site.set_defaults(func=cmd_site)

    disc = sub.add_parser("discover", help="find organisations and their vacancy pages")
    disc.add_argument("--limit", type=int)
    disc.add_argument("--directory", action="append", help="extra directory URL (repeatable)")
    disc.add_argument("--out", default=str(ROOT / "registry" / "candidates.yaml"))
    disc.set_defaults(func=cmd_discover)

    prb = sub.add_parser("probe", help="check registry URLs live and suggest fixes")
    prb.add_argument("--org", action="append", help="only this org id (repeatable)")
    prb.add_argument("--out", default=str(ROOT / "probe-out"))
    prb.set_defaults(func=cmd_probe)

    val = sub.add_parser("validate", help="load the registry and list gaps")
    val.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
