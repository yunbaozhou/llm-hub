"""Render the read-only GitHub Pages site from the bundled catalog.

The site is the real server-rendered UI, crawled page by page. Anything that
needs a running service (multi-select, filters, compare, the API) is hidden.

Every build starts from an empty database, so the change history is kept in the
published site itself: the build reads the catalog and the history that are already
public, records what differs in the new catalog, and publishes both again.

Every page is written twice: Chinese at the root and English under ``en/``.
Static assets and the data files under ``api/`` exist once and serve both.
"""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "dist" / "pages"
BASE_PATH = "/llm-hub"
SAMPLE_COMPARISON = "gpt-6.2-sol,claude-sonnet-5-6,gemini-3.8-flash"
# The address this site is already published at, for example https://yunbaozhou.github.io/llm-hub.
PREVIOUS_SITE_ENV = "LLM_HUB_PREVIOUS_SITE"
# Set once the service is live, for example https://hub.example.com: the static site then
# only redirects there and publishes no data files.
SERVICE_ENV = "LLM_HUB_SERVICE_URL"
FETCH_SECONDS = 20.0
FETCH_ATTEMPTS = 2
MAX_FETCH_BYTES = 20_000_000
MAX_REDIRECTS = 3


def fetch_json(url: str, transport: httpx.BaseTransport | None = None) -> Any:
    """Read one JSON document over https in at most 20 seconds, never leaving its host."""
    deadline = time.monotonic() + FETCH_SECONDS
    with httpx.Client(timeout=FETCH_SECONDS, follow_redirects=False, transport=transport) as http:
        for _ in range(MAX_REDIRECTS + 1):
            target = httpx.URL(url)
            if target.scheme != "https" or not target.host:
                raise ValueError("only https addresses are read")
            with http.stream("GET", target, headers={"Accept": "application/json"}) as response:
                if response.has_redirect_location:
                    following = target.join(response.headers["location"])
                    if (following.scheme, following.host, following.port) != (
                        target.scheme,
                        target.host,
                        target.port,
                    ):
                        raise ValueError(f"refused a redirect to {following.host or following}")
                    url = str(following)
                    continue
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_FETCH_BYTES:
                        raise ValueError(f"larger than {MAX_FETCH_BYTES} bytes")
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"not finished after {FETCH_SECONDS:.0f} seconds")
                return json.loads(body)
    raise ValueError(f"more than {MAX_REDIRECTS} redirects")


def warn(message: str) -> None:
    # On GitHub Actions the prefix turns the line into an annotation on the run.
    prefix = "::warning::" if os.environ.get("GITHUB_ACTIONS") == "true" else "Warning: "
    print(f"{prefix}{message}", file=sys.stderr)


class HistoryUnavailable(RuntimeError):
    """The recorded history exists but could not be read; publishing now would erase it."""


def read_published(url: str, required: bool = False) -> Any | None:
    """A document of the published site, or None when it is absent or unreadable.

    With ``required``, only a missing document (404) counts as absent: any other
    failure raises, because building on without it would publish a site that has
    lost what the document recorded.
    """
    error: Exception | None = None
    status = 0
    for _ in range(FETCH_ATTEMPTS):
        try:
            return fetch_json(url)
        except Exception as problem:
            error = problem
            status = getattr(getattr(problem, "response", None), "status_code", 0)
            if isinstance(problem, ValueError) or 400 <= status < 500:
                break  # Refused or absent: asking again gives the same answer.
    if required and status != 404:
        raise HistoryUnavailable(f"could not read {url}: {error}")
    warn(f"could not read {url}: {error}")
    return None


def history_document(catalog: dict[str, Any], default_site: str) -> dict[str, Any]:
    """This build's changes.json: the recorded events plus what differs from the published site.

    Without a published site the history is empty. If its catalog cannot be read, nothing
    is added and the events it has recorded are kept. If the recorded events themselves
    cannot be read (for any reason but "not there yet"), the build stops: deploying would
    replace the published history with an empty one for good.
    """
    from llm_hub.catalog import history

    site = os.environ.get(PREVIOUS_SITE_ENV, "").strip().rstrip("/")
    published = read_published(f"{site}/api/catalog.json") if site else None
    recorded = read_published(f"{site}/api/changes.json", required=True) if site else None
    try:
        found = history.diff_catalogs(published, catalog) if published else []
    except Exception as problem:
        warn(f"could not compare with the published catalog: {problem}")
        found = []
    events = history.merge_history(history.events_from(recorded), found)
    print(f"Change history: {len(found)} found in this build, {len(events)} published")
    return {
        "generated_at": catalog["generated_at"],
        "site": site or default_site,
        "events": events,
    }


def sitemap(pages: list[str], site: str) -> str:
    """Every page once per language, each naming its counterpart in the other language."""
    rows = []
    for directory in pages:
        chinese, english = f"{site}/{directory}", f"{site}/en/{directory}"
        links = "".join(
            f'<xhtml:link rel="alternate" hreflang="{code}" href="{escape(url)}"/>'
            for code, url in (("zh-Hans", chinese), ("en", english), ("x-default", chinese))
        )
        rows += [f"<url><loc>{escape(url)}</loc>{links}</url>" for url in (chinese, english)]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(rows) + "\n</urlset>\n"
    )


def redirect_site(output: Path, service: str) -> int:
    """Turn the built site into signposts to the running service.

    Once the catalog is served by a service (pages free, API and MCP by subscription), the
    static copy must stop handing out the data files. Every page becomes a redirect to the
    same page on the service; everything else is removed.
    """
    service = service.rstrip("/")
    if not service.startswith("https://"):
        raise ValueError(f"{SERVICE_ENV} must be an https address")
    pages = sorted(path.relative_to(output).as_posix() for path in output.rglob("index.html"))
    shutil.rmtree(output)
    output.mkdir(parents=True)

    def signpost(target: str) -> str:
        address = escape(target, {'"': "&quot;"})
        return (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f"<title>LLM Hub has moved</title>\n"
            f'<link rel="canonical" href="{address}">\n'
            f'<meta http-equiv="refresh" content="0; url={address}">\n'
            '<meta name="robots" content="noindex">\n</head>\n<body>\n'
            f'<p>LLM Hub is now at <a href="{address}">{address}</a>.</p>\n</body>\n</html>\n'
        )

    for relative in pages:
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            signpost(f"{service}/{relative.removesuffix('index.html')}".rstrip("/") or service),
            encoding="utf-8",
        )
    (output / "404.html").write_text(signpost(service), encoding="utf-8")
    (output / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (output / "llms.txt").write_text(
        f"# LLM Hub\n\nLLM Hub is now served at {service}. Its index for agents is "
        f"{service}/llms.txt; the data files that used to be here are no longer published.\n",
        encoding="utf-8",
    )
    return len(pages)


def main() -> None:
    if "llm_hub.main" not in sys.modules:
        # Standalone run: build against a throwaway database, never a real one.
        scratch = Path(tempfile.mkdtemp(prefix="llm-hub-pages-")) / "catalog.db"
        os.environ["LLM_HUB_DATABASE_URL"] = f"sqlite:///{scratch.as_posix()}"
        os.environ["LLM_HUB_SEED_ON_STARTUP"] = "true"

    from fastapi.testclient import TestClient

    from llm_hub.catalog import history
    from llm_hub.catalog.answers import static_answers
    from llm_hub.config import PACKAGE_ROOT, get_settings
    from llm_hub.main import app
    from llm_hub.web import PUBLIC_SITE

    settings = get_settings()
    previous = (settings.base_path, settings.static_site, settings.history_path)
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
                listed.append(relative.removesuffix("index.html"))

            OUTPUT.mkdir(parents=True, exist_ok=True)
            # Directory of every page written, for the sitemap.
            listed: list[str] = []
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
            for name in ("cost", "team", "route", "watch", "lifecycle"):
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
            # The change history, worked out first so the catalog file can carry the recent
            # part of it: that is what tells a reader what changed for the models it uses.
            changes = history_document(catalog, PUBLIC_SITE)
            catalog["changes"] = history.recent(changes["events"], catalog["today"])
            write("api/catalog.json", json.dumps(catalog, ensure_ascii=False))
            write("api/strengths.json", get("/v1/strengths"))
            write("api/lifecycle.json", get("/v1/lifecycle"))
            for model in catalog["models"]:
                payload = json.dumps(model, ensure_ascii=False, indent=1)
                for name in {item["id"] for item in model["call"]} | {model["slug"]}:
                    if "/" not in name:
                        write(f"api/models/{name}.json", payload)

            # Answers worked out ahead of time, for readers that can fetch a URL but run no code.
            for path, payload in static_answers(catalog).items():
                write(f"api/{path}", json.dumps(payload, ensure_ascii=False))

            # The change history, as data, as a feed and as the page that reads the data file.
            write("api/changes.json", json.dumps(changes, ensure_ascii=False, indent=1))
            write(
                "feed.xml",
                history.atom_feed(changes["events"], changes["site"], changes["generated_at"]),
            )
            settings.history_path = str(OUTPUT / "api" / "changes.json")
            page("changes/index.html", "/changes")
            write("sitemap.xml", sitemap(listed, PUBLIC_SITE))
            write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {PUBLIC_SITE}/sitemap.xml\n")
    finally:
        settings.base_path, settings.static_site, settings.history_path = previous

    shutil.copytree(
        PACKAGE_ROOT / "static",
        OUTPUT / "static",
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns("admin.*", "README.md"),
    )
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copyfile(ROOT / name, OUTPUT / name)
    service = os.environ.get(SERVICE_ENV, "").strip()
    if service:
        moved = redirect_site(OUTPUT, service)
        (OUTPUT / ".nojekyll").write_text("", encoding="utf-8")
        print(f"Wrote {moved} redirects to {service} in {OUTPUT}; no data files are published")
        return
    (OUTPUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Rendered {pages} files in {OUTPUT}")


if __name__ == "__main__":
    main()
