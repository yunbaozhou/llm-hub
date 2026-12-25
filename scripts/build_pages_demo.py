"""Render the read-only GitHub Pages site from the bundled catalog.

The site is the real server-rendered UI, crawled page by page. Anything that
needs a running service (multi-select, filters, compare, the API) is hidden.
Every page is written twice: Chinese at the root and English under ``en/``.
Static assets and the data files under ``api/`` exist once and serve both.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist" / "pages"
BASE_PATH = "/llm-hub"
SAMPLE_COMPARISON = "gpt-6.2-sol,claude-sonnet-5-6,gemini-3.8-flash"


def main() -> None:
    if "llm_hub.main" not in sys.modules:
        # Standalone run: build against a throwaway database, never a real one.
        scratch = Path(tempfile.mkdtemp(prefix="llm-hub-pages-")) / "catalog.db"
        os.environ["LLM_HUB_DATABASE_URL"] = f"sqlite:///{scratch.as_posix()}"
        os.environ["LLM_HUB_SEED_ON_STARTUP"] = "true"

    from fastapi.testclient import TestClient

    from llm_hub.config import PACKAGE_ROOT, get_settings
    from llm_hub.main import app

    settings = get_settings()
    previous = (settings.base_path, settings.static_site)
    settings.base_path, settings.static_site = BASE_PATH, True
    pages = 0
    try:
        with TestClient(app) as client:

            def get(path: str) -> str:
                response = client.get(path, headers={"Accept": "text/html"})
                if response.status_code != 200:
                    raise ValueError(f"{path} returned {response.status_code}")
                return response.text

            def write(relative: str, content: str) -> None:
                nonlocal pages
                target = OUTPUT / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                pages += 1

            def page(relative: str, path: str) -> None:
                """One page in both languages: ``cost/index.html`` and ``en/cost/index.html``."""
                write(relative, get(path))
                english = "/en/" if path == "/" else f"/en{path}"
                write(f"en/{relative}", get(english))

            OUTPUT.mkdir(parents=True, exist_ok=True)
            cards = client.get("/v1/models?limit=50&include_stale=false").json()["data"]
            everything = json.loads(get("/v1/model-versions?limit=100&sort=display_name"))
            versions = everything["data"]
            while everything["page"]["next_cursor"]:
                cursor = everything["page"]["next_cursor"]
                everything = json.loads(
                    get(f"/v1/model-versions?limit=100&sort=display_name&cursor={cursor}")
                )
                versions += everything["data"]
            providers = client.get("/v1/providers?limit=100").json()["data"]
            if not cards or not versions or not providers:
                raise ValueError("Incomplete bootstrap catalog")

            page("index.html", "/")
            for name in ("cost", "team", "route", "lifecycle"):
                page(f"{name}/index.html", f"/{name}")
            page("models/index.html", "/models")
            for version in versions:
                page(f"models/{version['slug']}/index.html", f"/models/{version['slug']}")
            page("compare/index.html", f"/compare?models={SAMPLE_COMPARISON}")
            page("providers/index.html", "/providers")
            for provider in providers:
                slug = provider["slug"]
                page(f"providers/{slug}/index.html", f"/providers/{slug}")
            page("developers/index.html", "/developers")
            write("llms.txt", get("/llms.txt"))

            # A static, read-only data API: the whole catalog, one file per model id,
            # the lifecycle calendar and the strength taxonomy.
            catalog = client.get("/v1/catalog").json()
            write("api/catalog.json", json.dumps(catalog, ensure_ascii=False))
            write("api/strengths.json", get("/v1/strengths"))
            write("api/lifecycle.json", get("/v1/lifecycle"))
            for model in catalog["models"]:
                payload = json.dumps(model, ensure_ascii=False, indent=1)
                for name in {item["id"] for item in model["call"]} | {model["slug"]}:
                    if "/" not in name:
                        write(f"api/models/{name}.json", payload)
    finally:
        settings.base_path, settings.static_site = previous

    shutil.copytree(
        PACKAGE_ROOT / "static",
        OUTPUT / "static",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("admin.*", "README.md"),
    )
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(ROOT / name, OUTPUT / name)
    (OUTPUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Rendered {pages} files in {OUTPUT}")


if __name__ == "__main__":
    main()
