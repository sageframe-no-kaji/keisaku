"""The dashboard's shell: the detail page and its edits, the served script
library, the guards every request passes, and `keisaku serve`."""

import hashlib
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from dashboard_kit import BASE, client, on_disk, project
from keisaku import cli
from keisaku.web import HTMX, create_app, mentions
from keisaku.web.common import editor_hosts, parse_value, short_error, trusted_authority

HTMX_SHA256 = "e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447"
# The htmx.org 2.0.4 package's own LICENSE file, byte for byte, as the notice
# beside the library quotes it from its first line to the end.
HTMX_LICENSE_SHA256 = "d3d2456f76414f2456104660ebd65aff1c04cd7966b942bdabd63f3cdb316a38"


@pytest.fixture
def app_client(tmp_path: Path) -> TestClient:
    """Two projects: lantern (shipped, used by others, dev: in production;
    blocked; a relationship to wick) and wick (no usage: not in production)."""
    lantern = project(
        tmp_path,
        "lantern",
        {
            "availability": "shipped",
            "usage": "others",
            "relationships": [
                {"edge_class": "narrative", "target": "wick", "type": "companion_to"}
            ],
        },
        holdup="BLOCKED: waiting on wick",
    )
    wick = project(tmp_path, "wick", {"usage": "none"})
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(f"version: 1\nprojects:\n  - path: {lantern}\n  - path: {wick}\n")
    (tmp_path / "missing-state").mkdir()
    return client(manifest)


def test_the_index_renders_the_projects_and_the_shell(app_client: TestClient) -> None:
    r = app_client.get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "Lantern" in r.text and "Wick" in r.text
    assert "警策 keisaku" in r.text
    assert "Drift report" in r.text


def test_detail_renders_facts_relationships_and_the_holdup(app_client: TestClient) -> None:
    r = app_client.get("/work/lantern")
    assert r.status_code == 200
    assert "shipped" in r.text and "others" in r.text
    assert "BLOCKED: waiting on wick" in r.text
    holdup = r.text.split('<p class="prose blocked"', 1)[1].split("</p>", 1)[0]
    assert holdup.lower().count("blocked") == 1  # the holdup's own BLOCKED:, once
    assert "blocked:</b>" not in r.text  # the word is not repeated as a label
    assert 'href="/work/wick"' in r.text
    assert "pill-live" in r.text  # shipped, used by others, in dev: in production
    assert 'href="/work/lantern/stop-tracking"' in r.text


def test_an_unknown_project_is_404(app_client: TestClient) -> None:
    assert app_client.get("/work/ghost").status_code == 404


def test_an_edit_writes_and_the_fragment_shows_it(app_client: TestClient, tmp_path: Path) -> None:
    r = app_client.post("/work/wick/edit", data={"field": "importance", "value": "6"})
    assert r.status_code == 200 and 'value="6"' in r.text and "saved ✓" in r.text
    assert on_disk(tmp_path / "wick")["importance"] == 6


def test_an_edit_recomputes_the_in_production_default(app_client: TestClient) -> None:
    r = app_client.post("/work/wick/edit", data={"field": "usage", "value": "none"})
    assert "pill-live" not in r.text
    r = app_client.post("/work/wick/edit", data={"field": "usage", "value": "me"})
    assert r.status_code == 200 and "pill-live" in r.text
    r = app_client.post("/work/wick/edit", data={"field": "in_production", "value": "false"})
    assert r.status_code == 200 and "pill-live" not in r.text  # the judgment beats the default


def _in_production_options(page: str) -> list[str]:
    """The detail page's in-production choices, each as its opening tag."""
    select = page.split('id="f-inprod"', 1)[1].split("</select>", 1)[0]
    return [part.split(">", 1)[0] for part in select.split("<option")[1:]]


def test_an_unknown_in_production_shows_automatic_not_a_value(tmp_path: Path) -> None:
    """With no usage judged the default is unknown; the choice must not show
    the first option, `in production`, as if it were the answer."""
    lamp = project(tmp_path, "lamp")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(f"version: 1\nprojects:\n  - path: {lamp}\n")
    options = _in_production_options(client(manifest).get("/work/lamp").text)
    assert [("selected" in option) for option in options] == [False, False, True]


def test_an_edit_outside_the_surface_is_refused(app_client: TestClient) -> None:
    r = app_client.post("/work/wick/edit", data={"field": "tech_stack", "value": "Rust"})
    assert r.status_code == 422


def test_an_invalid_value_is_refused_and_nothing_lands(
    app_client: TestClient, tmp_path: Path
) -> None:
    before = (tmp_path / "wick" / ".keisaku.json").read_bytes()
    r = app_client.post("/work/wick/edit", data={"field": "importance", "value": "99"})
    assert r.status_code == 422 and "less than or equal to 10" in r.text
    assert (tmp_path / "wick" / ".keisaku.json").read_bytes() == before


def test_visibility_prominent_hero_and_withdrawal(app_client: TestClient, tmp_path: Path) -> None:
    r = app_client.post("/work/wick/edit", data={"field": "visibility", "value": "public"})
    assert r.status_code == 200 and 'value="public" selected' in r.text
    assert 'name="value" value="true" checked' in r.text  # prominent unless said otherwise
    r = app_client.post("/work/wick/edit", data={"field": "prominent"})  # unticked
    assert on_disk(tmp_path / "wick")["prominent"] is False
    assert 'aria-label="Wick prominent"' in r.text and "checked hx-post" not in r.text
    app_client.post("/work/wick/edit", data={"field": "prominent", "value": "true"})
    assert "prominent" not in on_disk(tmp_path / "wick")  # ticked withdraws
    app_client.post("/work/wick/edit", data={"field": "hero", "value": "A wick."})
    assert on_disk(tmp_path / "wick")["hero"] == "A wick."
    app_client.post("/work/wick/edit", data={"field": "importance", "value": "5"})
    r = app_client.post("/work/wick/edit", data={"field": "importance", "value": ""})
    assert r.status_code == 200 and "importance" not in on_disk(tmp_path / "wick")
    r = app_client.post("/work/wick/edit", data={"field": "visibility", "value": "private"})
    assert "prominent" not in r.text.split("Judgments", 1)[1].split("Availability", 1)[0]


def test_types_and_themes_through_the_edit_route(tmp_path: Path) -> None:
    lantern = project(tmp_path, "lantern")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(
        f"projects:\n  - path: {lantern}\ntypes: {{tool: Tool, lamp: Lamp}}\n"
        "themes: {light: {label: Light}}\n"
    )
    c = client(manifest)
    r = c.post("/work/lantern/edit", data={"field": "types", "value": ["lamp", "tool"]})
    assert r.status_code == 200 and on_disk(lantern)["types"] == ["lamp", "tool"]
    r = c.post("/work/lantern/edit", data={"field": "themes", "value": "light"})
    assert on_disk(lantern)["themes"] == ["light"]
    r = c.post("/work/lantern/edit", data={"field": "types", "value": "nope"})
    assert r.status_code == 422 and "unknown types id" in r.text


def test_a_drift_line_mentions_a_project_only_by_its_whole_id() -> None:
    assert mentions("stale: lamp (as_of 2026-07-01)", "lamp")
    assert not mentions("stale: lamp-docs (as_of ...)", "lamp")
    assert not mentions("duplicate-id: xyz", "x")


def test_parse_value_reads_each_kind_of_control() -> None:
    assert parse_value("importance", " 4 ") == 4
    assert parse_value("featured", "on") is True and parse_value("featured", "") is False
    assert parse_value("prominent", "true") is None and parse_value("prominent", "") is False
    assert parse_value("in_production", "true") is True
    assert parse_value("in_production", "") is None
    assert parse_value("themes", "a, b,") == ["a", "b"]
    assert parse_value("visibility", "") == ""
    with pytest.raises(ValueError, match="featured expects a tick"):
        parse_value("featured", "maybe")


def test_short_error_keeps_the_field_and_the_rule() -> None:
    report = (
        "invalid value for 'importance': 1 validation error for WorkRecord\n"
        "importance\n  Input should be less than or equal to 10 [type=less_than_equal, "
        "input_value=99, input_type=int]\n    For further information visit https://x"
    )
    assert short_error(ValueError(report)) == (
        "invalid value for 'importance': Input should be less than or equal to 10"
    )
    assert short_error(ValueError("no state file carries 'x'")) == "no state file carries 'x'"
    assert short_error(ValueError("")) == "ValueError"


def test_the_shell_carries_every_token_block(app_client: TestClient) -> None:
    style = app_client.get("/desk").text
    assert ":root {" in style and "--ground:#f6f7f4" in style
    assert "@media (prefers-color-scheme: dark)" in style
    assert ':root[data-theme="light"]' in style and ':root[data-theme="dark"]' in style
    assert style.count("--red-soft:") == 4
    assert "{%" not in style


# ── the script library ───────────────────────────────────────────────────────


def test_the_vendored_library_is_the_recorded_file() -> None:
    assert hashlib.sha256(HTMX.read_bytes()).hexdigest() == HTMX_SHA256
    assert b'version:"2.0.4"' in HTMX.read_bytes()
    notice = (HTMX.parent / "htmx-LICENSE.txt").read_bytes()
    assert b"htmx 2.0.4" in notice
    quoted = notice[notice.index(b"Zero-Clause BSD\n") :]
    assert hashlib.sha256(quoted).hexdigest() == HTMX_LICENSE_SHA256


def test_the_dashboard_serves_its_own_script_library(app_client: TestClient) -> None:
    r = app_client.get("/static/htmx.min.js")
    assert r.status_code == 200 and r.content == HTMX.read_bytes()
    assert r.headers["content-type"].startswith("text/javascript")
    for page in ("/", "/desk", "/families", "/work/lantern"):
        assert '<script src="/static/htmx.min.js"></script>' in app_client.get(page).text


def test_no_other_static_file_or_api_page_is_served(app_client: TestClient) -> None:
    for path in (
        "/static/htmx-LICENSE.txt",
        "/static/../web/__init__.py",
        "/docs",
        "/openapi.json",
    ):
        assert app_client.get(path).status_code == 404, path


# ── the guards ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("bind", ["127.0.0.1", "0.0.0.0", "::", ""])
def test_default_and_wildcard_listeners_grant_only_loopback_names(bind: str) -> None:
    assert editor_hosts(bind) == {"127.0.0.1", "localhost", "::1"}


def test_host_names_compare_exactly_with_an_optional_port() -> None:
    hosts = editor_hosts("Studio.local.")
    assert trusted_authority("studio.local:8730", hosts)
    assert trusted_authority("Studio.local.", hosts)
    assert trusted_authority("[::1]:8730", hosts)
    assert not trusted_authority("other.local:8730", hosts)
    assert not trusted_authority("testserver", hosts)
    assert not trusted_authority("studio.local:invalid", hosts)
    assert not trusted_authority("user@studio.local", hosts)


@pytest.mark.parametrize("host", ["testserver", "evil.example", "127.0.0.1.evil.example"])
def test_a_request_for_another_host_name_is_refused_even_to_read(
    app_client: TestClient, host: str
) -> None:
    """A page elsewhere that points its own name at this computer (DNS
    rebinding) must not read the private state."""
    for path in ("/", "/desk", "/work/lantern", "/families", "/static/htmx.min.js"):
        r = app_client.get(path, headers={"host": host})
        assert r.status_code == 403, path
        assert "Lantern" not in r.text and "the address it was started on" in r.text


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://another.invalid"},
        {"Origin": "http://127.0.0.1:8731"},
        {"Origin": "https://127.0.0.1:8765"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Host": "evil.example"},
    ],
)
def test_writes_must_come_from_the_dashboards_own_origin(
    app_client: TestClient, tmp_path: Path, headers: dict[str, str]
) -> None:
    before = on_disk(tmp_path / "lantern")
    for path, data in [
        ("/desk/lantern/edit", {"field": "visibility", "value": "public"}),
        ("/work/lantern/judge", {"field": "visibility", "visibility": "public"}),
        ("/work/lantern/edit", {"field": "hero", "value": "New title"}),
        ("/families", {"id": "new", "name": "New"}),
    ]:
        assert app_client.post(path, data=data, headers=headers).status_code == 403
    assert on_disk(tmp_path / "lantern") == before


@pytest.mark.parametrize(
    "headers", [{"Origin": BASE, "Sec-Fetch-Site": "same-origin"}, {"HX-Request": "true"}]
)
def test_normal_browser_and_local_edits_succeed(
    app_client: TestClient, tmp_path: Path, headers: dict[str, str]
) -> None:
    result = app_client.post(
        "/work/lantern/edit", data={"field": "hero", "value": "New title"}, headers=headers
    )
    assert result.status_code == 200 and on_disk(tmp_path / "lantern")["hero"] == "New title"


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("http://127.0.0.1:8730", "http://127.0.0.1:8730"),
        ("http://localhost:8730", "http://localhost:8730"),
        ("https://localhost:443", "https://localhost"),
        ("http://[::1]:8730", "http://[::1]:8730"),
    ],
)
def test_same_origin_includes_the_dashboards_port(tmp_path: Path, url: str, origin: str) -> None:
    lantern = project(tmp_path, "lantern")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(f"projects:\n  - path: {lantern}\n")
    c = TestClient(create_app(manifest), base_url=url)
    response = c.post(
        "/work/lantern/edit",
        data={"field": "visibility", "value": "public"},
        headers={"Origin": origin},
    )
    assert response.status_code == 200 and 'value="public" selected' in response.text


def test_a_named_host_is_trusted_only_when_the_dashboard_was_started_for_it(
    tmp_path: Path,
) -> None:
    lantern = project(tmp_path, "lantern")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(f"projects:\n  - path: {lantern}\n")
    named = client(manifest, bind_host="studio.local", base_url="http://studio.local:8765")
    assert named.get("/").status_code == 200
    wildcard = client(manifest, bind_host="0.0.0.0", base_url="http://192.0.2.7:8765")
    assert wildcard.get("/").status_code == 403


# ── keisaku serve ────────────────────────────────────────────────────────────


def test_serve_binds_to_this_computer_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text("projects: []\n")
    captured: dict[str, object] = {}

    def capture(app: FastAPI, **kw: object) -> None:
        captured.update(app=app, kw=kw)

    monkeypatch.setattr(uvicorn, "run", capture)
    result = CliRunner().invoke(cli.app, ["serve", "--manifest", str(manifest)])
    assert result.exit_code == 0, result.output
    assert "http://127.0.0.1:8730/" in result.stdout
    assert isinstance(captured["app"], FastAPI)
    assert captured["kw"] == {"host": "127.0.0.1", "port": 8730, "log_level": "warning"}


def test_serve_uses_the_same_host_for_the_listener_and_the_trusted_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text("projects: []\n")
    called: list[tuple[object, ...]] = []

    def capture(app: FastAPI, *, host: str, port: int, log_level: str) -> None:
        assert app.state.editor_hosts == editor_hosts(host)
        called.append((host, port))

    monkeypatch.setattr(uvicorn, "run", capture)
    result = CliRunner().invoke(
        cli.app, ["serve", "--manifest", str(manifest), "--host", "::1", "--port", "8799"]
    )
    assert result.exit_code == 0 and "http://[::1]:8799/" in result.stdout
    assert called == [("::1", 8799)]


def test_serve_without_a_manifest_says_where_it_looked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: pytest.fail("must not serve"))
    result = CliRunner().invoke(cli.app, ["serve"])
    assert result.exit_code == 1 and "no manifest found" in result.stderr
    broken = tmp_path / "keisaku.yaml"
    broken.write_text("projects: [\n")
    result = CliRunner().invoke(cli.app, ["serve", "--manifest", str(broken)])
    assert result.exit_code == 1 and "not valid YAML" in result.stderr
