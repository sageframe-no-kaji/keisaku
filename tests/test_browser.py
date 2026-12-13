"""The dashboard in a real browser: the installed Google Chrome, driven by
Playwright, over the demo workspace.

These tests are marked `slow` and the default run leaves them out. Run them
with the screenshots dependency group:

    uv run --group screenshots pytest -m slow --no-cov

`--no-cov` because they exercise the page, not the engine, so the coverage
floor does not apply to them alone. Without Playwright, or without Chrome,
every test here is skipped.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.slow

# Any failure to import it (absent, or present but broken) skips the module.
sync_api = pytest.importorskip(
    "playwright.sync_api", reason="needs the screenshots group", exc_type=ImportError
)

from capture_screenshots import dashboard, layout_problems, open_page  # noqa: E402
from make_demo import build_demo  # noqa: E402


@pytest.fixture(scope="module")
def browser() -> Iterator[Any]:
    """The installed Google Chrome, headless; skips the module without it."""
    with sync_api.sync_playwright() as playwright:
        try:
            chrome = playwright.chromium.launch(channel="chrome", headless=True)
        except sync_api.Error as exc:
            pytest.skip(f"Google Chrome could not be started: {exc}")
        yield chrome
        chrome.close()


def _served(directory: Path) -> Iterator[tuple[str, Path]]:
    manifest = build_demo(directory)
    with dashboard(manifest) as base:
        yield base, manifest.parent


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path]]:
    """The demo workspace, served, for the tests that only read."""
    yield from _served(tmp_path_factory.mktemp("demo") / "workspace")


@pytest.fixture
def own_site(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    """A demo workspace of its own, for a test that writes."""
    yield from _served(tmp_path / "workspace")


def test_every_layout_check_passes(browser: Any, site: tuple[str, Path]) -> None:
    base, _ = site
    assert layout_problems(browser, base) == []


def test_the_page_opens_in_the_order_of_attention(browser: Any, site: tuple[str, Path]) -> None:
    base, _ = site
    page = open_page(browser, base + "/", 1400, 900, dark=False)
    order = page.eval_on_selector_all("details.shade", "els => els.map(e => e.dataset.id)")
    # Blocked, then stale, then the newest state memory; the companion after
    # its parent.
    assert order == [
        "coop-pantry",
        "routecut",
        "birdtally",
        "trackfold",
        "trackfold-docs",
        "tillroll",
    ]
    page.context.close()


def test_the_filter_hides_what_it_misses_and_opens_what_it_matches(
    browser: Any, site: tuple[str, Path]
) -> None:
    base, _ = site
    page = open_page(browser, base + "/", 1400, 900, dark=False)
    page.fill("#q", "board")  # a word only in Co-op Pantry's hot text
    assert page.inner_text("#count") == "1 of 6"
    assert page.is_visible("#w-coop-pantry") and not page.is_visible("#w-tillroll")
    assert page.eval_on_selector("#w-coop-pantry", "el => el.open")
    page.press("#q", "Escape")
    assert page.inner_text("#count") == "6 projects"
    assert not page.eval_on_selector("#w-coop-pantry", "el => el.open")
    page.context.close()


def test_view_and_edit_switch_in_place_with_one_navigation(
    browser: Any, site: tuple[str, Path]
) -> None:
    base, _ = site
    page = open_page(browser, base + "/", 1400, 900, dark=False)
    page.click("#w-trackfold > summary")
    assert not page.is_visible("#judge-trackfold")
    navigation = "() => [...document.querySelectorAll('.app-nav a')].map(a => a.checkVisibility())"
    assert page.evaluate(navigation) == [True, True, True]
    page.click("#project-mode button[value=edit]")
    assert page.is_visible("#judge-trackfold")
    assert page.url.endswith("/?mode=edit")
    assert page.evaluate(navigation) == [True, True, True]
    page.context.close()


def test_the_chain_pane_opens_on_a_project_and_closes_on_escape(
    browser: Any, site: tuple[str, Path]
) -> None:
    base, _ = site
    page = open_page(browser, base + "/", 1400, 900, dark=False)
    page.click("#w-trackfold + .chain-button")
    page.wait_for_selector("#chain-pane .ho")
    assert page.inner_text("#chain-name") == "Trackfold"
    in_progress = page.locator('#chain-pane .ho[data-status="in-progress"]')
    assert in_progress.count() == 1 and in_progress.get_attribute("data-id") == "06"
    assert "AT-02 · Two failing samples" in in_progress.inner_text()
    page.keyboard.press("Escape")
    assert page.get_attribute("#w-trackfold + .chain-button", "aria-expanded") == "false"
    page.context.close()


def test_a_classification_saved_in_the_browser_lands_in_the_state_file(
    browser: Any, own_site: tuple[str, Path]
) -> None:
    base, workspace = own_site
    page = open_page(browser, base + "/?mode=edit", 1400, 900, dark=False)
    page.click("#w-coop-pantry > summary")
    panel = page.locator("#classification-coop-pantry")
    panel.locator('select[name="themes"]').nth(1).select_option("money")
    panel.locator("button[type=submit]").click()
    page.wait_for_selector("#classification-coop-pantry .flash")
    assert "Household money" in page.inner_text("#classification-coop-pantry")
    state = json.loads((workspace / "coop-pantry" / ".keisaku.json").read_text("utf-8"))
    assert state["works"][0]["themes"] == ["community", "money"]
    page.context.close()


def test_a_companion_takes_its_classification_from_its_parent(
    browser: Any, site: tuple[str, Path]
) -> None:
    base, _ = site
    page = open_page(browser, base + "/?mode=edit", 1400, 900, dark=False)
    page.click("#w-trackfold-docs > summary")
    panel = page.locator("#classification-trackfold-docs")
    assert "Taken from trackfold." in panel.inner_text()
    assert panel.locator("form").count() == 0
    page.context.close()
