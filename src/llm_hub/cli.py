import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from llm_hub import subscriptions, watchlists
from llm_hub.catalog.intel import IntelService
from llm_hub.catalog.lifecycle import apply_lifecycle_notices, apply_lifecycle_policy
from llm_hub.catalog.strength_rules import refresh_derived_strengths
from llm_hub.database import SessionLocal, create_schema
from llm_hub.mcp_server import build_mcp
from llm_hub.models import ModelVersion, Source, Subscription
from llm_hub.pipeline import arena
from llm_hub.pipeline import collect as collector
from llm_hub.pipeline.airelease_import import import_snapshot
from llm_hub.pipeline.api_code_import import import_api_codes
from llm_hub.pipeline.measurements import (
    build_document,
    describe,
    fetch_archive,
    read_archive,
    write_document,
)
from llm_hub.pipeline.measurements import report as measurement_report
from llm_hub.pipeline.release_watch import run_watch
from llm_hub.seed import seed_catalog


def sync_arena(models: list[dict[str, Any]], show: bool, check: bool) -> None:
    """Refresh Arena's leaderboards. A failure here leaves the previous file in place."""
    try:
        tables = arena.fetch_tables()
    except arena.ArenaUnavailable as error:
        print(f"Arena leaderboards not refreshed: {error}")
        return
    if show:
        print(arena.describe(tables))
    document = arena.build_document(tables, models, datetime.now(UTC).date())
    print(arena.report(document))
    lost = arena.emptied(document)
    if lost:
        print(f"Arena leaderboards not written: no catalog model matched {', '.join(lost)} now.")
        return
    if not document["results"]:
        print("Arena leaderboards not written: no catalog model matched.")
        return
    changed = False if check else write_document(document, arena.OUTPUT)
    print(f"arena_changed={'true' if changed else 'false'}")


def collect_pages(args: argparse.Namespace) -> None:
    """Read the registered official pages and check the recorded numbers against them."""
    try:
        plans = collector.load_plans(providers=args.provider)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    state = None if args.no_state else collector.default_state()
    if args.page:
        supplied = {}
        for item in args.page:
            url, separator, path = item.rpartition("=")
            if not separator or not url.startswith("https://"):
                raise SystemExit(f"--page takes https://address=file, got {item!r}")
            supplied[url] = Path(path).read_bytes()
        report = collector.collect(plans, supplied=supplied, state=state)
        if not report.providers:
            raise SystemExit("None of the given addresses is on a host registered in a data file.")
    else:
        with httpx.Client(timeout=args.timeout) as client:
            report = collector.collect(plans, collector.default_fetcher(client), state=state)
    markdown = report.as_markdown(args.limit)
    for target in (args.markdown, args.json):
        if target:
            target.parent.mkdir(parents=True, exist_ok=True)
    if args.markdown:
        args.markdown.write_text(markdown, encoding="utf-8")
    if args.json:
        args.json.write_text(
            json.dumps(report.as_dict(), indent=1, ensure_ascii=False), encoding="utf-8"
        )
    print(markdown)
    print(f"has_findings={'true' if report.has_findings else 'false'}")


def manage_subscriptions(args: argparse.Namespace) -> None:
    """Record a payment taken elsewhere: start, extend or stop a year of access."""
    with SessionLocal() as session:
        if args.action == "create":
            created, raw_key = subscriptions.create(session, args.email, args.name, args.note)
            summary = subscriptions.describe(session, created)
            print(f"Subscription {summary['id']} for {summary['email']}")
            print(f"Runs until {summary['expires']}.")
            print(f"API key (shown only now): {raw_key}")
            return
        if args.action == "list":
            rows = session.scalars(
                select(Subscription).order_by(Subscription.created_at.desc())
            ).all()
            for row in rows:
                item = subscriptions.describe(session, row)
                print(
                    f"{item['id']}\t{item['email']}\t{item['state']}\tuntil {item['expires']}"
                    f"\t{item['requests_last_30_days']} requests in 30 days"
                )
            print(f"{len(rows)} subscription(s).")
            return
        found = subscriptions.find(session, args.subscription)
        if found is None:
            raise SystemExit(f"No subscription matches {args.subscription!r}.")
        if args.action == "renew":
            subscriptions.renew(session, found)
        elif args.action == "cancel":
            subscriptions.cancel(session, found)
        else:
            print(f"API key (shown only now): {subscriptions.replace_key(session, found)}")
        summary = subscriptions.describe(session, found)
        print(f"{summary['email']}: {summary['state']}, until {summary['expires']}.")


def main() -> None:
    parser = argparse.ArgumentParser(prog="llm-hub")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init-db", help="Create tables and load the bootstrap catalog")
    subparsers.add_parser("sources", help="List registered official sources")
    tracker_parser = subparsers.add_parser(
        "import-airelease",
        help="Import an AI Release Tracker raw snapshot directly into the catalog",
    )
    tracker_parser.add_argument("snapshot", type=Path)
    api_code_parser = subparsers.add_parser(
        "import-api-codes",
        help="Import verified native API model codes and remove tracker slug placeholders",
    )
    api_code_parser.add_argument("records", type=Path)
    subparsers.add_parser(
        "derive-strengths", help="Rebuild rule-derived and benchmark-ranked strengths"
    )
    subparsers.add_parser("mcp", help="Serve the catalog to an MCP client over stdio")
    subparsers.add_parser(
        "lifecycle", help="Apply deprecation notices and retire models whose date has passed"
    )
    watch_parser = subparsers.add_parser(
        "watch", help="Report new releases, records due for re-verification and retirements"
    )
    watch_parser.add_argument("--offline", action="store_true", help="Skip the discovery index")
    watch_parser.add_argument("--markdown", type=Path, help="Write the report as Markdown")
    watch_parser.add_argument("--json", type=Path, help="Write the report as JSON")
    collect_parser = subparsers.add_parser(
        "collect",
        help="Read the registered official pages and check the recorded numbers against them",
    )
    collect_parser.add_argument(
        "--provider", action="append", help="Only this provider slug (repeatable)"
    )
    collect_parser.add_argument(
        "--page",
        action="append",
        metavar="URL=FILE",
        help="Check a page saved to a file instead of downloading (repeatable)",
    )
    collect_parser.add_argument("--markdown", type=Path, help="Write the report as Markdown")
    collect_parser.add_argument("--json", type=Path, help="Write the report as JSON")
    collect_parser.add_argument("--timeout", type=float, default=20.0, help="Seconds per request")
    collect_parser.add_argument(
        "--limit",
        type=int,
        default=collector.SECTION_LIMIT,
        help="Rows per section of the Markdown report (the JSON report is always complete)",
    )
    collect_parser.add_argument(
        "--no-state", action="store_true", help="Do not remember pages between runs"
    )
    measure_parser = subparsers.add_parser(
        "sync-measurements",
        help="Refresh independent measurements from Epoch AI's and Arena's open data",
    )
    measure_parser.add_argument("--archive", type=Path, help="Read a downloaded ZIP instead")
    measure_parser.add_argument("--describe", action="store_true", help="List archive files")
    measure_parser.add_argument("--check", action="store_true", help="Report without writing")
    subscription_parser = subparsers.add_parser(
        "subscription", help="Annual API and MCP subscriptions: create, list, renew, cancel"
    )
    actions = subscription_parser.add_subparsers(dest="action", required=True)
    create_parser = actions.add_parser("create", help="Start a year of access and print the key")
    create_parser.add_argument("email")
    create_parser.add_argument("--name", default="", help="Customer or organisation")
    create_parser.add_argument("--note", help="Anything to remember, such as an invoice number")
    actions.add_parser("list", help="Every subscription, its state and recent use")
    for action, text in (
        ("renew", "Add a year"),
        ("cancel", "Stop access now"),
        ("new-key", "Replace the key (the old one stops working)"),
    ):
        actions.add_parser(action, help=text).add_argument("subscription", help="Id or email")
    notify_parser = subparsers.add_parser(
        "notify", help="Send watchlist briefings that have news (run once a day)"
    )
    notify_parser.add_argument(
        "--dry-run", action="store_true", help="Report what would be sent without sending"
    )
    args = parser.parse_args()
    if args.command == "collect":
        # Reads the data files and the web only; no database is involved.
        collect_pages(args)
        return
    create_schema()
    if args.command == "subscription":
        manage_subscriptions(args)
        return
    if args.command == "notify":
        with SessionLocal() as session:
            reports = watchlists.notify(session, dry_run=args.dry_run)
        for report in reports:
            how = ", ".join(report["sent"]) or ("dry run" if args.dry_run else "not sent")
            problems = f" ({'; '.join(report['problems'])})" if report["problems"] else ""
            print(f"{report['email']}: {report['new']} new item(s), {how}{problems}")
        print(f"{len(reports)} watchlist(s) had news.")
        return
    if args.command == "sync-measurements":
        data = args.archive.read_bytes() if args.archive else fetch_archive()
        tables = read_archive(data)
        if args.describe:
            print(describe(tables))
        with SessionLocal() as session:
            if not session.scalar(select(ModelVersion.id).limit(1)):
                seed_catalog(session)
            models = IntelService(session).catalog()["models"]
        document = build_document(tables, models, datetime.now(UTC).date())
        print(measurement_report(document))
        if not document["results"]:
            raise SystemExit("No catalog model matched the archive; nothing written.")
        changed = False if args.check else write_document(document)
        print(f"changed={'true' if changed else 'false'}")
        if not args.archive:
            sync_arena(models, show=args.describe, check=args.check)
        return
    if args.command == "mcp":
        # stdout carries the protocol, so this branch must not print.
        with SessionLocal() as session:
            if not session.scalar(select(ModelVersion.id).limit(1)):
                seed_catalog(session)
        build_mcp().run("stdio")
        return
    if args.command in {"lifecycle", "watch"}:
        with SessionLocal() as session:
            if not session.scalar(select(ModelVersion.id).limit(1)):
                seed_catalog(session)
            if args.command == "lifecycle":
                changes = apply_lifecycle_notices(session) + apply_lifecycle_policy(session)
                refresh_derived_strengths(session)
                session.commit()
                for item in changes:
                    print(f"{item.provider}\t{item.model}\t{item.previous} -> {item.current}")
                print(f"{len(changes)} lifecycle change(s) applied.")
                return
            report = run_watch(session, offline=args.offline)
            session.commit()
        if args.markdown:
            args.markdown.write_text(report.as_markdown(), encoding="utf-8")
        if args.json:
            args.json.write_text(json.dumps(report.as_dict(), indent=1), encoding="utf-8")
        print(report.as_markdown())
        print(f"has_findings={'true' if report.has_findings else 'false'}")
        return
    with SessionLocal() as session:
        if args.command == "derive-strengths":
            written = refresh_derived_strengths(session)
            session.commit()
            print(f"Rebuilt {written} derived strengths.")
        elif args.command == "init-db":
            seed_catalog(session)
            print("Catalog schema and bootstrap data are ready.")
        elif args.command == "sources":
            for source in session.scalars(select(Source).order_by(Source.slug)):
                print(f"{source.slug}\t{source.adapter}\t{source.url}")
        elif args.command == "import-airelease":
            seed_catalog(session)
            tracker_stats = import_snapshot(session, args.snapshot)
            print(
                f"Imported {tracker_stats.created} new and "
                f"{tracker_stats.updated} existing models; loaded "
                f"{tracker_stats.prices} price schedules and "
                f"{tracker_stats.evidence} evidence rows."
            )
        elif args.command == "import-api-codes":
            seed_catalog(session)
            api_stats = import_api_codes(session, args.records)
            print(
                f"Created {api_stats.created} and updated "
                f"{api_stats.updated} API offerings; moved "
                f"{api_stats.prices_moved} prices, removed "
                f"{api_stats.removed_unverified} unverified placeholders, and "
                f"loaded {api_stats.evidence} evidence rows."
            )


if __name__ == "__main__":
    main()
