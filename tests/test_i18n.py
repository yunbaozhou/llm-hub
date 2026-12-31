"""The English interface under /en, beside the Chinese one at the root."""

import importlib.util
import json
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from llm_hub import web
from llm_hub.catalog.provider_metadata import PROVIDER_METADATA
from llm_hub.config import PACKAGE_ROOT, get_settings
from llm_hub.domain.strengths import AGENT_ROLES, DIMENSIONS, PRIORITY_TEXT
from llm_hub.i18n import CJK, ENGLISH, provider_description, translator

TEMPLATES = PACKAGE_ROOT / "templates"
STATIC = PACKAGE_ROOT / "static"
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_pages_demo.py"
spec = importlib.util.spec_from_file_location("build_pages_demo_i18n", SCRIPT)
assert spec and spec.loader
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)

MODEL = "openai-gpt-6-2-sol"
# Every public page, as a path below the language root.
PAGES = [
    "/",
    "/cost",
    "/team",
    "/route",
    "/watch",
    "/lifecycle",
    "/models",
    f"/models/{MODEL}",
    "/compare",
    "/compare?models=gpt-6.2-sol,claude-fable-5-2",
    "/providers",
    "/providers/openai",
    "/developers",
    "/changes",
    "/pricing",
]
# The one place an English page may carry Chinese: the link to the Chinese page.
SWITCH = re.compile(r'<a class="lang" id="lang-switch"[^>]*>[^<]*</a>')
PLACEHOLDER = re.compile(r"\{(\w+)\}")
TEMPLATE_CALL = re.compile(r'(?<![\w.])t\(\s*"((?:[^"\\]|\\.)*)"(?:\s*,\s*context="(\w+)")?')
SCRIPT_CALL = re.compile(r'\bT\(\s*"((?:[^"\\]|\\.)*)"(?:\s*,\s*null\s*,\s*"(\w+)"\s*\))?')


def english(path: str) -> str:
    return "/en/" if path == "/" else f"/en{path}"


def without_switch(html: str) -> str:
    assert SWITCH.search(html), "the page has no language switch"
    return SWITCH.sub("", html)


def local_links(html: str) -> list[str]:
    return [
        target
        for target in re.findall(r'(?:src|href|action)="([^"#]+)', html)
        if not target.startswith(("https://", "http://"))
    ]


def browser_texts() -> dict[str, str | list[str]]:
    """The English table in texts.js, which is kept as plain JSON for this purpose."""
    source = (STATIC / "texts.js").read_text(encoding="utf-8")
    body = source[source.index("const EN = {") + len("const EN = ") : source.index("\n  };") + 4]
    return json.loads(body)


def key_of(match: re.Match[str]) -> str:
    return f"{match.group(1)}|{match.group(2)}" if match.group(2) else match.group(1)


def variants(entry: str | tuple[str, str] | list[str]) -> list[str]:
    return [entry] if isinstance(entry, str) else list(entry)


def test_every_public_page_is_served_in_english(client: TestClient) -> None:
    for path in PAGES:
        chinese = client.get(path, headers={"Accept": "text/html"})
        page = client.get(english(path), headers={"Accept": "text/html"})
        assert chinese.status_code == 200 and page.status_code == 200, path
        assert '<html lang="zh-Hans">' in chinese.text, path
        assert '<html lang="en">' in page.text, path
        assert 'data-prefix="/en"' in page.text and 'data-prefix=""' in chinese.text, path
        # Assets are shared by both languages; the service gives each page a query token.
        assert 'data-base=""' in page.text and 'data-token="' in page.text, path
        assert 'src="/static/texts.js' in page.text and "/en/static/" not in page.text, path
        assert "style=" not in page.text, path  # the page CSP forbids inline styles

    assert client.get("/en", follow_redirects=False).headers["location"].endswith("/en/")
    by_api_id = client.get("/en/models/claude-opus-5-6", follow_redirects=False)
    assert by_api_id.status_code == 307
    assert by_api_id.headers["location"] == "/en/models/anthropic-claude-opus-5-6"

    missing = client.get("/en/models/not-a-model", headers={"Accept": "text/html"})
    assert missing.status_code == 404 and '<html lang="en">' in missing.text
    assert "Page not found" in missing.text and 'href="/en/models"' in missing.text
    assert not CJK.search(without_switch(missing.text))
    assert '<link rel="alternate" hreflang=' not in missing.text
    # Machine endpoints are not pages and have no English twin.
    for path in ("/en/llms.txt", "/en/feed.xml", "/en/admin", "/en/api", "/en/v1/health"):
        assert client.get(path, follow_redirects=False).status_code == 404, path


def test_english_pages_contain_no_chinese(client: TestClient) -> None:
    paths = [*PAGES, "/?strength=coding&strength=agentic", "/models/openai-gpt-4-1"]
    paths += ["/models/anthropic-claude-3-7-sonnet-20250219", "/models/cohere-command-a-03-2025"]
    paths += ["/models?q=zzzz", "/compare?models=gpt-6.2-sol,nope", "/providers/cohere"]
    for path in paths:
        page = client.get(english(path), headers={"Accept": "text/html"})
        assert page.status_code == 200, path
        text = without_switch(page.text)
        left = sorted({match.group(0) for match in re.finditer(rf"[^<>\n]*{CJK.pattern}", text)})
        assert not left, (path, left[:5])
        assert ">中文</a>" in page.text and ">English</a>" not in page.text


def test_english_pages_keep_their_links_in_english(client: TestClient) -> None:
    for path in [*PAGES, "/?strength=coding", "/models/openai-gpt-4-1", "/models?q=gpt"]:
        page = client.get(english(path), headers={"Accept": "text/html"}).text
        for target in local_links(without_switch(page)):
            shared = target.startswith(("/static/", "/v1/")) or target in {"/llms.txt", "/feed.xml"}
            assert shared or target.startswith("/en/"), (path, target)
        chinese = client.get(path, headers={"Accept": "text/html"}).text
        assert not [link for link in local_links(without_switch(chinese)) if link.startswith("/en")]


def test_pages_name_each_other_across_languages(client: TestClient) -> None:
    site = get_settings().public_base_url.rstrip("/")
    for path, zh, en in [("/", "/", "/en/"), ("/cost", "/cost", "/en/cost")]:
        for page in (client.get(zh).text, client.get(en).text):
            assert f'<link rel="alternate" hreflang="zh-Hans" href="{site}{zh}">' in page, path
            assert f'<link rel="alternate" hreflang="en" href="{site}{en}">' in page, path
            assert f'<link rel="alternate" hreflang="x-default" href="{site}{zh}">' in page, path
    chinese = client.get("/cost").text
    assert (
        '<a class="lang" id="lang-switch" href="/en/cost" lang="en" hreflang="en">English</a>'
        in (chinese)
    )
    page = client.get("/en/cost").text
    assert (
        '<a class="lang" id="lang-switch" href="/cost" lang="zh-Hans" hreflang="zh-Hans">' in page
    )
    # Without scripts the query still crosses; with them hub.js keeps the link current.
    compare = client.get("/en/compare", params={"models": "gpt-6.2-sol,grok-4.7"}).text
    assert 'id="lang-switch" href="/compare?models=gpt-6.2-sol%2Cgrok-4.7"' in compare
    assert 'id="lang-switch" href="/en/?strength=coding"' in client.get("/?strength=coding").text
    hub = (STATIC / "hub.js").read_text(encoding="utf-8")
    assert "#lang-switch" in hub and "location.search" in hub


def test_catalog_data_follows_the_language(client: TestClient) -> None:
    home = client.get("/en/", params={"strength": ["coding", "agentic"]}).text
    assert "Which model to use," in home and "answered." in home
    assert f"{DIMENSIONS['coding'].en} + {DIMENSIONS['agentic'].en}" in home
    assert DIMENSIONS["coding"].description_en in home
    for priority in PRIORITY_TEXT.values():
        assert priority["label"]["en"] in home
    assert PRIORITY_TEXT["balanced"]["rule"]["en"] in home
    assert 'aria-label="Measured"' in home or 'aria-label="Provider statement"' in home

    team = client.get("/en/team").text
    for role in AGENT_ROLES.values():
        assert role.en in team and role.description_en.replace("'", "&#39;") in team

    profile = client.get(f"/v1/models/{MODEL}/profile", params={"lang": "en"}).json()
    page = client.get(f"/en/models/{MODEL}").text
    assert profile["summary"].replace("'", "&#39;") in page
    for strength in profile["strengths"]:
        assert strength["label"] in page
    assert "Measured" in page and "Derived from specs" in page
    assert "Available" in page and "Fixed version" in page and "Provider API" in page
    # Token counts: 万 in Chinese, K and M in English.
    assert "1.05M tokens" in page and "128K tokens" in page
    assert "105 万 tokens" in client.get(f"/models/{MODEL}").text
    assert ">200K tokens</option>" in home and ">1M tokens</option>" in home
    assert ">20 万 tokens</option>" in client.get("/").text

    providers = client.get("/en/providers").text
    assert "Developer of ChatGPT and the GPT models." in providers
    developers = client.get("/en/developers").text
    assert DIMENSIONS["long_context"].description_en in developers
    assert "lang=en" in developers and "lang=zh" not in developers


def test_token_counts_and_translator() -> None:
    assert web.token_count(1_000_000, "en") == "1M"
    assert web.token_count(256_000, "en") == "256K"
    assert web.token_count(1_050_000, "en") == "1.05M"
    assert web.token_count(1_047_576, "en") == "1.05M"
    assert web.token_count(16_384, "en") == "16.4K"
    assert web.token_count(999_960, "en") == "1M"
    assert web.token_count(8_192, "en") == "8,192"
    assert web.token_count(None, "en") == "Not recorded"
    assert web.token_count(1_050_000, "zh") == "105 万"
    assert web.token_count(256_000, "zh") == "25.6 万"
    assert web.token_count(None, "zh") == "未收录"

    zh, en = translator("zh"), translator("en")
    assert zh("选型") == "选型" and en("选型") == "Decide"
    assert zh("模型", context="column") == "模型" and en("模型", context="column") == "Model"
    assert (
        en("{count} 个模型", count=1) == "1 model" and en("{count} 个模型", count=3) == "3 models"
    )
    assert zh("{count} 个模型", count=3) == "3 个模型"
    # A missing entry falls back to the source instead of breaking the page.
    assert en("没有收录的句子 {n}", n=2) == "没有收录的句子 2"
    # Values are escaped unless the template built them as markup.
    assert en("移除 {name}", name="<b>") == "Remove &lt;b&gt;"

    for item in PROVIDER_METADATA.values():
        described = provider_description(item["description"], "X", "en")
        assert described and not CJK.search(described), item["description"]
        assert provider_description(item["description"], "X", "zh") == item["description"]
    assert provider_description("自定义的中文介绍。", "Acme", "en") == (
        "Official model catalog and version metadata for Acme."
    )
    assert provider_description("Written in English.", "Acme", "en") == "Written in English."


def test_every_template_string_has_an_english_entry() -> None:
    used: dict[str, str] = {}
    for template in sorted(TEMPLATES.glob("*.html")):
        if template.name == "admin.html":
            continue
        source = template.read_text(encoding="utf-8")
        calls = list(TEMPLATE_CALL.finditer(source))
        # Every call passes its source as a literal, so this scan sees all of them.
        assert len(calls) == len(re.findall(r"(?<![\w.])t\(", source)), template.name
        for call in calls:
            used.setdefault(key_of(call), template.name)
        # What is left outside the calls is markup and data, not Chinese copy.
        rest = TEMPLATE_CALL.sub("", source).replace(">中文</a>", "")
        assert not CJK.search(rest), (template.name, CJK.findall(rest)[:10])
    assert len(used) > 250
    missing = {key: name for key, name in used.items() if key not in ENGLISH}
    assert not missing, missing


def test_every_script_string_has_an_english_entry() -> None:
    table = browser_texts()
    used: dict[str, str] = {}
    for name in ("hub.js", "desk.js"):
        source = (STATIC / name).read_text(encoding="utf-8")
        calls = list(SCRIPT_CALL.finditer(source))
        assert len(calls) == len(re.findall(r"\bT\(", source)), name
        assert "window.LLMHubT" in source, name
        for call in calls:
            used.setdefault(key_of(call), name)
    assert len(used) > 150
    missing = {key: name for key, name in used.items() if key not in table}
    assert not missing, missing
    unused = sorted(set(table) - set(used))
    assert not unused, unused
    base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert (
        base.index("static/texts.js") < base.index("static/hub.js") < base.index("static/desk.js")
    )


def test_english_tables_are_consistent() -> None:
    table = browser_texts()
    for name, entries in (("i18n.py", ENGLISH), ("texts.js", table)):
        for source, entry in entries.items():
            wanted = set(PLACEHOLDER.findall(source.split("|")[0] if "|" in source else source))
            for text in variants(entry):
                assert set(PLACEHOLDER.findall(text)) == wanted, (name, source)
                assert not CJK.search(text), (name, source)
                assert "!" not in text, (name, source)
    # A string used on both sides reads the same in both.
    shared = set(ENGLISH) & set(table)
    assert len(shared) > 20
    for source in shared:
        assert variants(ENGLISH[source]) == variants(table[source]), source
    # Labels kept in web.py and repeated in desk.js agree as well.
    for labels in web.LABELS.values():
        for text in labels.values():
            assert set(text) == {"zh", "en"} and not CJK.search(text["en"])
            if text["zh"] in table:
                assert table[text["zh"]] == text["en"], text
    for source in ("基准实测", "厂商声明", "规格推导"):
        assert source in table
    for item in PROVIDER_METADATA.values():
        assert item["description"] in ENGLISH, item["description"]


def test_browser_translator(tmp_path: Path) -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    script = tmp_path / "texts_check.js"
    script.write_text(
        """
const fs = require("fs");
const source = fs.readFileSync(process.argv[2], "utf8");
const run = (lang) => {
  const window = {};
  new Function("window", "document", source)(window, { documentElement: { lang } });
  const T = window.LLMHubT;
  return [
    T("对比"),
    T("模型", null, "column"),
    T("备用 {order}", { order: 2 }),
    T("{count} 个角色的配置", { count: 1 }),
    T("{count} 个角色的配置", { count: 3 }),
    T("没有收录的句子 {n}", { n: 2 }),
  ];
};
process.stdout.write(JSON.stringify({ zh: run("zh-Hans"), en: run("en") }));
""",
        encoding="utf-8",
    )
    done = subprocess.run(
        [node, str(script), str(STATIC / "texts.js")], capture_output=True, text=True, check=True
    )
    result = json.loads(done.stdout)
    assert result["zh"] == [
        "对比",
        "模型",
        "备用 2",
        "1 个角色的配置",
        "3 个角色的配置",
        "没有收录的句子 2",
    ]
    assert result["en"] == [
        "Compare",
        "Model",
        "Fallback 2",
        "Models for 1 role",
        "Models for 3 roles",
        "没有收录的句子 2",
    ]


@pytest.fixture(scope="module")
def site(client: TestClient, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    output = tmp_path_factory.mktemp("pages")
    previous, demo.OUTPUT = demo.OUTPUT, output
    try:
        demo.main()
        yield output
    finally:
        demo.OUTPUT = previous


def test_static_build_writes_both_languages(site: Path) -> None:
    base = demo.BASE_PATH
    for name in ("", "cost", "team", "route", "lifecycle", "models", "compare", "providers"):
        assert (site / "en" / name / "index.html").is_file(), name
        assert (site / name / "index.html").is_file(), name
    assert (site / "en" / "developers" / "index.html").is_file()
    assert (site / "en" / "models" / MODEL / "index.html").is_file()
    assert (site / "en" / "providers" / "openai" / "index.html").is_file()
    # Assets and data exist once, at the root.
    for shared in ("static", "api", "llms.txt", "feed.xml"):
        assert (site / shared).exists() and not (site / "en" / shared).exists(), shared
    assert (site / "static" / "texts.js").is_file()

    def resolves(target: str) -> bool:
        relative = target.removeprefix(base).split("?")[0].strip("/")
        return (site / relative).is_file() or (site / relative / "index.html").is_file()

    english_pages = sorted((site / "en").rglob("*.html"))
    chinese_pages = [page for page in site.rglob("*.html") if page not in english_pages]
    assert len(english_pages) == len(chinese_pages) > 100
    for page in english_pages:
        html = page.read_text(encoding="utf-8")
        assert '<html lang="en">' in html, page
        assert f'data-base="{base}" data-prefix="{base}/en"' in html, page
        assert f'data-catalog="{base}/api/catalog.json"' in html, page
        assert not CJK.search(without_switch(html)), page
        switch = re.search(r'id="lang-switch" href="([^"]+)"', html)
        assert switch and not switch.group(1).startswith(f"{base}/en") and resolves(switch.group(1))
        for target in local_links(without_switch(html)):
            assert target.startswith(base + "/") and resolves(target), (page, target)
            shared = target.startswith((f"{base}/static/", f"{base}/api/"))
            if shared or target in {f"{base}/llms.txt", f"{base}/feed.xml"}:
                continue
            assert target.startswith(f"{base}/en/"), (page, target)
    for page in chinese_pages:
        html = page.read_text(encoding="utf-8")
        assert '<html lang="zh-Hans">' in html, page
        assert f'data-base="{base}" data-prefix="{base}"' in html, page
        switch = re.search(r'id="lang-switch" href="([^"]+)"', html)
        assert switch and switch.group(1).startswith(f"{base}/en/") and resolves(switch.group(1))
        links = local_links(without_switch(html))
        assert not [link for link in links if link.startswith(f"{base}/en/")], page

    cost = (site / "en" / "cost" / "index.html").read_text(encoding="utf-8")
    public = web.PUBLIC_SITE
    assert f'<link rel="alternate" hreflang="zh-Hans" href="{public}/cost/">' in cost
    assert f'<link rel="alternate" hreflang="en" href="{public}/en/cost/">' in cost
    assert f'<link rel="alternate" hreflang="x-default" href="{public}/cost/">' in cost
    assert f'id="lang-switch" href="{base}/cost/"' in cost
    home = (site / "index.html").read_text(encoding="utf-8")
    assert "直接给你答案" in home and f'id="lang-switch" href="{base}/en/"' in home
    assert "answered." in (site / "en" / "index.html").read_text(encoding="utf-8")

    settings = get_settings()
    assert settings.base_path == "" and settings.static_site is False
