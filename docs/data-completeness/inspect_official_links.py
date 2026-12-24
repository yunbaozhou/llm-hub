"""Inspect links in preserved official pages without fetching or changing data."""

import argparse
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin


class Links(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            for name, value in attrs:
                if name == "href" and value:
                    self.links.add(value)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("key")
    parser.add_argument("pattern", nargs="?", default="")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / "raw/2026-10-22"
    links = Links()
    links.feed((root / f"{args.key}.raw").read_text(encoding="utf-8"))
    for link in sorted(links.links):
        if args.pattern in link:
            print(urljoin("https://docs.aws.amazon.com/nova/latest/userguide/", link))


if __name__ == "__main__":
    main()
