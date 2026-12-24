import argparse
from pathlib import Path

from sqlalchemy import select

from llm_hub.catalog.strength_rules import refresh_derived_strengths
from llm_hub.database import SessionLocal, create_schema
from llm_hub.mcp_server import build_mcp
from llm_hub.models import ModelVersion, Source
from llm_hub.pipeline.airelease_import import import_snapshot
from llm_hub.pipeline.api_code_import import import_api_codes
from llm_hub.seed import seed_catalog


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
    args = parser.parse_args()
    create_schema()
    if args.command == "mcp":
        # stdout carries the protocol, so this branch must not print.
        with SessionLocal() as session:
            if not session.scalar(select(ModelVersion.id).limit(1)):
                seed_catalog(session)
        build_mcp().run("stdio")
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

