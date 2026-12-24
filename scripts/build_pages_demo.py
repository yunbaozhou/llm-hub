"""Render the read-only Pages catalog using only the bundled seed data."""

import shutil
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from llm_hub.catalog.service import CatalogService
from llm_hub.database import Base
from llm_hub.models import ModelVersion
from llm_hub.seed import VERIFIED_AT, seed_catalog

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src" / "llm_hub" / "static"
OUTPUT = ROOT / "dist" / "pages"


def main() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_catalog(session)
        catalog = CatalogService(session)
        ids = session.scalars(
            select(ModelVersion.id)
            .where(ModelVersion.is_active.is_(True))
            .order_by(ModelVersion.release_date.desc(), ModelVersion.display_name)
        )
        models = [catalog.version_detail(model_id) for model_id in ids]
    if not models or None in models:
        raise ValueError("Incomplete bootstrap catalog")

    template = Environment(
        loader=FileSystemLoader(ROOT / "site"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    ).get_template("index.html")
    html = template.render(models=models, verified=VERIFIED_AT.date())
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "index.html").write_text(html, encoding="utf-8")
    for path in [
        STATIC / "app.css",
        STATIC / "favicon.svg",
        ROOT / "site" / "demo.js",
        ROOT / "site" / "demo.css",
        ROOT / "LICENSE",
        ROOT / "THIRD_PARTY_NOTICES.md",
    ]:
        shutil.copyfile(path, OUTPUT / path.name)
    logos = OUTPUT / "provider-logos"
    logos.mkdir(exist_ok=True)
    for logo in (STATIC / "provider-logos").iterdir():
        if logo.suffix in {".svg", ".png"}:
            shutil.copyfile(logo, logos / logo.name)
    print(f"Rendered {len(models)} releases in {OUTPUT}")


if __name__ == "__main__":
    main()
