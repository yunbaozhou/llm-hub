"""The collector: what it reads, how it checks a recorded number, and what it refuses.

Pages and the provider below are invented, so a correction to the real catalog
never changes what these tests assert.
"""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest

from llm_hub import cli
from llm_hub.connectors.pages import PageFetcher, PageUnavailable, to_lines
from llm_hub.connectors.security import UnsafeSourceUrl
from llm_hub.pipeline import collect
from llm_hub.pipeline.snapshot import FileSnapshotStore

FIXTURES = Path(__file__).parent / "fixtures" / "collect"
PRICING = "https://docs.acme.example/pricing"
MINI = "https://docs.acme.example/models/acme-2-mini"
DEPRECATIONS = "https://docs.acme.example/deprecations"
NOW = datetime(2026, 12, 29, tzinfo=UTC)


def document() -> dict[str, object]:
    return {
        "provider": {"slug": "acme", "name": "Acme", "website": "https://acme.example"},
        "verified_at": "2026-12-01",
        "sources": {
            "docs": {"name": "Acme pricing", "url": PRICING, "kind": "official"},
            "board": {"name": "A board", "url": "https://board.example/", "kind": "independent"},
        },
        "models": [
            {
                "id": "acme-2-pro", "name": "Acme 2 Pro", "family": "Acme 2",
                "context_window": 1000000,
                "pricing": {"currency": "USD", "tiers": [
                    {"name": "standard", "input": 3, "cached_input": 0.3, "output": 15},
                    {"name": "long_context", "input": 6, "cached_input": 0.6, "output": 22.5},
                ]},
            },
            {
                "id": "acme-2", "name": "Acme 2", "family": "Acme 2",
                "context_window": 400000,
                "pricing": {"currency": "USD", "tiers": [
                    {"name": "standard", "input": 1, "cached_input": 0.1, "output": 4},
                ]},
            },
            {
                "id": "acme-2-mini", "name": "Acme 2 Mini", "family": "Acme 2", "doc_url": MINI,
                "context_window": 128000, "max_output_tokens": 16384,
                "pricing": {"currency": "USD", "tiers": [
                    {"name": "standard", "input": 0.2, "output": 0.8},
                ]},
            },
            {
                "id": "acme-2-nano", "name": "Acme 2 Nano", "family": "Acme 2",
                "pricing": {"currency": "USD", "tiers": [
                    {"name": "standard", "input": 0.05, "output": 0.2},
                ]},
            },
        ],
    }  # fmt: skip


LIFECYCLE = {
    "provider": "acme",
    "verified_at": "2026-12-01",
    "source": {"name": "Acme deprecations", "url": DEPRECATIONS},
    "notices": [
        {"model": "acme-1", "status": "deprecated", "deprecated_at": "2026-10-01",
         "retirement_at": "2027-01-14", "replaced_by": "acme-2"},
    ],
}  # fmt: skip


def pages() -> dict[str, bytes]:
    return {
        PRICING: (FIXTURES / "pricing.md").read_bytes(),
        MINI: (FIXTURES / "model.html").read_bytes(),
        DEPRECATIONS: (FIXTURES / "deprecations.html").read_bytes(),
    }


def run(supplied: dict[str, bytes] | None = None) -> dict[str, object]:
    plan = collect.build_plan(document(), LIFECYCLE)
    report = collect.collect([plan], supplied=pages() if supplied is None else supplied, now=NOW)
    return report.as_dict()["providers"][0]


def facts(provider: dict[str, object], model: str) -> dict[str, dict[str, object]]:
    found = next(item for item in provider["models"] if item["id"] == model)  # type: ignore[union-attr]
    return {fact["field"]: fact for fact in found["facts"]}


# --- pages become lines ---------------------------------------------------------------------


def test_html_keeps_table_cells_and_drops_scripts_and_styles() -> None:
    lines = to_lines((FIXTURES / "deprecations.html").read_bytes(), "text/html")
    row = next(line for line in lines if line.cells and line.cells[0] == "acme-1")
    assert row.headers == ("Model", "Deprecated", "Shutdown date", "Recommended replacement")
    assert row.cells[2] == "January 14, 2027"
    text = "\n".join(line.text for line in to_lines((FIXTURES / "model.html").read_bytes()))
    assert "acme-9-hidden" not in text and "color: red" not in text
    assert "128,000 context window" in text


def test_markdown_table_rows_carry_their_headers() -> None:
    lines = to_lines((FIXTURES / "pricing.md").read_bytes(), "text/markdown")
    row = next(line for line in lines if line.cells and line.cells[0] == "acme-2")
    assert row.headers == ("Model", "Context", "Input", "Cached input", "Output")
    assert row.cells == ("acme-2", "400K", "$1.00", "$0.10", "$5.00")


# --- what is read ---------------------------------------------------------------------------


def test_plan_reads_official_pages_only_and_knows_a_models_own_page() -> None:
    plan = collect.build_plan(document(), LIFECYCLE)
    urls = {target.url: target for target in plan.targets}
    assert set(urls) == {PRICING, MINI, DEPRECATIONS}
    assert urls[MINI].own_model == "acme-2-mini" and urls[PRICING].own_model is None
    # Hosts come from the data files; an independent source's host is not one of them.
    assert plan.domains == ["acme.example", "docs.acme.example"]
    # A model that only a lifecycle notice mentions is checked as well.
    assert "acme-1" in {model.id for model in plan.models}


def test_every_real_data_file_yields_a_plan_of_https_pages() -> None:
    plans = collect.load_plans()
    assert plans
    for plan in plans:
        assert plan.targets and plan.domains
        assert all(target.url.startswith("https://") for target in plan.targets)


def test_unknown_provider_is_an_error() -> None:
    with pytest.raises(ValueError, match="no data file"):
        collect.load_plans(providers=["no-such-provider"])


# --- checking recorded numbers --------------------------------------------------------------


def test_a_number_under_the_matching_column_is_confirmed_with_its_line() -> None:
    pro = facts(run(), "acme-2-pro")
    for name in ("price.standard.input", "price.long_context.cached_input", "context_window"):
        assert pro[name]["status"] == "confirmed" and pro[name]["basis"] == "column"
    assert pro["price.long_context.output"]["quote"].startswith("acme-2-pro (over 200K input)")
    assert pro["price.standard.input"]["url"] == PRICING


def test_another_number_in_the_models_row_is_a_mismatch() -> None:
    plain = facts(run(), "acme-2")
    assert plain["price.standard.output"]["status"] == "mismatch"
    assert "$5.00" in plain["price.standard.output"]["quote"]
    # The neighbouring cells of the same row still confirm their own fields.
    assert plain["price.standard.input"]["status"] == "confirmed"


def test_a_row_about_another_tier_does_not_count_against_this_tier() -> None:
    page = b"""| Model | Input | Output |
| --- | --- | --- |
| acme-2-pro | $3.00 | $15.00 |
"""
    pro = facts(run({PRICING: page}), "acme-2-pro")
    assert pro["price.standard.input"]["status"] == "confirmed"
    assert pro["price.long_context.input"]["status"] == "unseen"


def test_a_shorter_id_is_not_read_out_of_a_longer_one() -> None:
    page = b"""| Model | Input | Output |
| --- | --- | --- |
| acme-2-pro | $1.00 | $4.00 |
| Acme 2 Pro | $1.00 | $4.00 |
"""
    # acme-2 costs exactly this, but both rows are about acme-2-pro.
    plain = facts(run({PRICING: page}), "acme-2")
    assert plain["price.standard.input"]["status"] == "unseen"


def test_a_price_in_another_currency_does_not_confirm() -> None:
    page = "| Model | Input | Output |\n| --- | --- | --- |\n| acme-2 | ¥1.00 | ¥4.00 |\n"
    plain = facts(run({PRICING: page.encode()}), "acme-2")
    assert plain["price.standard.input"]["status"] == "mismatch"


def test_a_models_own_page_confirms_lines_that_name_the_field() -> None:
    mini = facts(run(), "acme-2-mini")
    assert mini["max_output_tokens"]["status"] == "confirmed"
    assert mini["max_output_tokens"]["basis"] == "page"
    # The pricing table wins over the model page where both speak, and both are consulted.
    assert mini["price.standard.input"]["basis"] == "column"
    assert mini["price.standard.output"]["status"] == "confirmed"
    assert mini["price.standard.output"]["url"] == MINI


def test_a_model_no_page_mentions_stays_unseen() -> None:
    nano = facts(run(), "acme-2-nano")
    assert {fact["status"] for fact in nano.values()} == {"unseen"}


def test_token_counts_and_dates_are_read_in_the_ways_pages_print_them() -> None:
    assert collect.token_values("up to 128K tokens") == {128_000, 131_072}
    assert 1_048_576 in collect.token_values("1M context") and 1_000_000 in collect.token_values(
        "支持 100 万 token"
    )
    assert collect.token_values("1,048,576 tokens") == {1_048_576}
    assert collect.money_values("输入 2 元，输出 ¥8.00") == [(2.0, "CNY"), (8.0, "CNY")]
    spellings = collect.date_spellings(date(2027, 1, 4))
    assert {"2027-01-04", "january 4, 2027", "2027年1月4日"} <= set(spellings)


# --- leads ----------------------------------------------------------------------------------


def test_ids_the_catalog_lacks_and_unrecorded_deprecations_are_reported() -> None:
    provider = run()
    assert [item["id"] for item in provider["unknown_ids"]] == ["acme-3-preview"]  # type: ignore[union-attr]
    signals = {item["model"]: item for item in provider["lifecycle_signals"]}  # type: ignore[union-attr]
    # acme-2 sits in the first cell of a deprecation row; acme-2-pro is only its replacement.
    assert signals["acme-2"]["recorded"] is False and "acme-2-pro" not in signals
    assert signals["acme-2-mini"]["recorded"] is False
    assert signals["acme-1"]["recorded"] is True


def test_a_recorded_notice_date_is_confirmed_on_the_models_row() -> None:
    old = facts(run(), "acme-1")
    assert old["notice.retirement_at"]["status"] == "confirmed"
    assert old["notice.deprecated_at"]["status"] == "confirmed"


def test_only_a_disagreement_is_a_finding() -> None:
    plan = collect.build_plan(document(), LIFECYCLE)
    quiet = b"| Model | Input | Output |\n| --- | --- | --- |\n| acme-2 | $1.00 | $4.00 |\n"
    assert not collect.collect([plan], supplied={PRICING: quiet}, now=NOW).has_findings
    report = collect.collect([plan], supplied=pages(), now=NOW)
    assert report.has_findings
    markdown = report.as_markdown()
    assert "acme-3-preview" in markdown and "price.standard.output" in markdown


# --- fetching -------------------------------------------------------------------------------


def fetcher(handler: object, calls: list[str] | None = None) -> PageFetcher:
    def record(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        return handler(request)  # type: ignore[operator, no-any-return]

    def validate(url: str, domains: list[str]) -> str:
        host = httpx.URL(url).host
        if not url.startswith("https://") or host not in domains:
            raise UnsafeSourceUrl("Source hostname is not registered for this provider.")
        return url

    return PageFetcher(
        client=httpx.Client(transport=httpx.MockTransport(record)),
        validator=validate,
        pause_seconds=0,
    )


def site(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/robots.txt":
        return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
    if path == "/pricing":
        return httpx.Response(
            200,
            content=(FIXTURES / "pricing.md").read_bytes(),
            headers={"content-type": "text/markdown"},
        )
    if path == "/moved":
        return httpx.Response(302, headers={"location": "/pricing"})
    if path == "/away":
        return httpx.Response(302, headers={"location": "https://elsewhere.example/pricing"})
    if path == "/file.pdf":
        return httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})
    return httpx.Response(404, text="gone")


DOMAINS = ["docs.acme.example"]


def test_fetch_follows_a_redirect_that_stays_on_a_registered_host() -> None:
    page = fetcher(site).fetch("https://docs.acme.example/moved", DOMAINS)
    assert page.final_url == "https://docs.acme.example/pricing"
    assert page.content_type == "text/markdown" and b"acme-2-pro" in page.body


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("/away", "not_registered"),
        ("/private/prices", "robots"),
        ("/missing", "http_status"),
        ("/file.pdf", "content_type"),
    ],
)
def test_fetch_refuses_what_it_should_not_read(path: str, reason: str) -> None:
    with pytest.raises(PageUnavailable) as caught:
        fetcher(site).fetch(f"https://docs.acme.example{path}", DOMAINS)
    assert caught.value.reason == reason


def test_a_redirect_to_an_unregistered_host_is_never_requested() -> None:
    calls: list[str] = []
    with pytest.raises(PageUnavailable):
        fetcher(site, calls).fetch("https://docs.acme.example/away", DOMAINS)
    assert not any("elsewhere.example" in url for url in calls)


def test_an_unreachable_host_is_tried_once_and_fails_nothing_else() -> None:
    calls: list[str] = []

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    plan = collect.build_plan(document(), LIFECYCLE)
    report = collect.collect([plan], fetcher(down, calls), now=NOW)
    provider = report.providers[0]
    assert [page.status for page in provider.pages] == ["failed"] * 3
    assert {page.reason for page in provider.pages} == {"network"}
    # One attempt for the host (its robots.txt), not one per page.
    assert len(calls) == 1
    # Nothing was read, so nothing is contradicted: a missing fetch is not evidence.
    assert provider.count("mismatch") == 0 and not report.has_findings


def test_collecting_over_http_matches_collecting_from_saved_pages() -> None:
    plan = collect.build_plan(document(), LIFECYCLE)
    report = collect.collect([plan], fetcher(site), now=NOW)
    provider = report.as_dict()["providers"][0]
    assert facts(provider, "acme-2")["price.standard.output"]["status"] == "mismatch"
    failed = {page["url"]: page["reason"] for page in provider["pages"] if page["status"] != "ok"}
    assert failed == {MINI: "http_status", DEPRECATIONS: "http_status"}


# --- between runs ---------------------------------------------------------------------------


def test_state_reports_first_sight_no_change_and_the_lines_that_changed(tmp_path: Path) -> None:
    plan = collect.build_plan(document(), LIFECYCLE)

    def read(body: bytes) -> collect.PageResult:
        state = collect.PageState(tmp_path / "pages.json", FileSnapshotStore(tmp_path / "snap"))
        report = collect.collect([plan], supplied={PRICING: body}, state=state, now=NOW)
        return report.providers[0].pages[0]

    original = (FIXTURES / "pricing.md").read_bytes()
    assert read(original).change == "first_seen"
    assert read(original).change == "unchanged"
    changed = read(original.replace(b"$5.00", b"$4.00"))
    assert changed.change == "changed"
    assert any("$4.00" in line for line in changed.added)
    assert any("$5.00" in line for line in changed.removed)


# --- command line ---------------------------------------------------------------------------


def test_command_checks_a_saved_page_and_writes_both_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plan = collect.load_plans()[0]
    saved = tmp_path / "page.md"
    saved.write_text("# A page that names no model\n", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["llm-hub", "collect", "--no-state", "--page", f"{plan.targets[0].url}={saved}",
         "--json", str(tmp_path / "out.json"), "--markdown", str(tmp_path / "out.md")],
    )  # fmt: skip
    cli.main()
    assert "has_findings=false" in capsys.readouterr().out
    written = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    # A host that two providers register is checked against both.
    assert written["summary"]["pages"]["read"] >= 1 and written["summary"]["pages"]["failed"] == 0
    assert (tmp_path / "out.md").read_text(encoding="utf-8").startswith("Official pages read")


def test_command_rejects_a_page_from_an_unregistered_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / "page.md"
    saved.write_text("x", encoding="utf-8")
    monkeypatch.setattr(
        sys, "argv", ["llm-hub", "collect", "--page", f"https://unregistered.example/p={saved}"]
    )
    with pytest.raises(SystemExit, match="registered"):
        cli.main()
