"""Fetch explicitly registered first-party sources; never infer model identifiers."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx


class VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hidden = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "svg"}:
            self.hidden += 1
        if not self.hidden and tag in {"tr", "p", "div", "h1", "h2", "h3", "li", "br"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data + " ")

    def text(self) -> str:
        return "\n".join(
            line for part in "".join(self.parts).splitlines()
            if (line := re.sub(r"\s+", " ", unescape(part)).strip())
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--proxy")
    parser.add_argument("--keys", nargs="*")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    sources = json.loads((root / "sources.json").read_text(encoding="utf-8"))
    sources += json.loads((root / "extra-sources.json").read_text(encoding="utf-8"))
    round_three = root / "official-round3-sources.json"
    if round_three.exists():
        sources += json.loads(round_three.read_text(encoding="utf-8"))
    discoveries = json.loads((root / "discovered-cards.json").read_text(encoding="utf-8"))
    sources += [
        {"key": "card-" + model, "provider": provider,
         "url": "https://huggingface.co/" + repository + "/raw/main/README.md"}
        for provider, model, repository in discoveries
    ]
    codes = json.loads((root.parent / "api-model-codes/official-codes.json").read_text(encoding="utf-8"))
    sources += [
        {"key": "openai-" + item["model_external_id"], "provider": "openai",
         "url": "https://developers.openai.com/api/docs/models/" + item["model_external_id"]}
        for item in codes["records"] if item["provider"] == "openai"
    ]
    destination = root / "raw" / datetime.now(UTC).strftime("%Y-%m-%d")
    destination.mkdir(parents=True, exist_ok=True)

    def fetch(item: dict[str, object]) -> dict[str, object]:
        result = dict(item)
        url = str(item["url"])
        allowed = set(item.get("domains", [urlsplit(url).hostname]))
        try:
            with httpx.Client(proxy=args.proxy, timeout=35, follow_redirects=False) as client:
                for _ in range(6):
                    parsed = urlsplit(url)
                    if parsed.scheme != "https" or parsed.hostname not in allowed:
                        raise ValueError(f"Unregistered redirect: {url}")
                    response = client.get(url)
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        continue
                    response.raise_for_status()
                    break
                else:
                    raise ValueError("Too many redirects")
            result.update(final_url=url, status=response.status_code,
                          fetched_at=datetime.now(UTC).isoformat(),
                          sha256=hashlib.sha256(response.content).hexdigest())
            name = str(item["key"])
            (destination / f"{name}.raw").write_bytes(response.content)
            if "html" in response.headers.get("content-type", ""):
                visible = VisibleText()
                visible.feed(response.text)
                text = visible.text()
            else:
                text = response.text
            (destination / f"{name}.txt").write_text(text, encoding="utf-8")
            result["file"] = f"{name}.raw"
        except Exception as exc:
            result["error"] = str(exc)
        print(str(item["key"]), result.get("status", result.get("error")), flush=True)
        return result

    selected = [item for item in sources if not args.keys or item["key"] in args.keys]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(fetch, selected))
    manifest = destination / "manifest.json"
    previous = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else []
    by_key = {item["key"]: item for item in previous}
    by_key.update({item["key"]: item for item in results})
    (destination / "manifest.json").write_text(
        json.dumps(list(by_key.values()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
