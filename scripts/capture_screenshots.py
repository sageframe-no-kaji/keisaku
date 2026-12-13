"""Photograph keisaku's dashboard over the demo workspace, and check its layout.

    uv run --group screenshots python scripts/capture_screenshots.py [--out docs/images]

The script builds the demo workspace (`scripts/make_demo.py`) in a temporary
folder, starts `keisaku serve` over it on a free port on 127.0.0.1 with the
demo's fixed clock, drives the installed Google Chrome through Playwright,
writes one PNG per view, and stops the server. It never downloads a browser:
when Playwright or Chrome is missing it says so and exits with status 2.

Every image is taken at a fixed viewport with a device scale factor of 2.
It also writes the output of `keisaku status` for the workspace to
`status.txt` beside the images.

While it is there it checks the layout, and exits with status 1, listing
each problem, when one fails:

- No column heading or stage on the Projects page is cut off, at 1400 and
  at 1100 pixels wide, with the chain pane closed and open.
- At 390 and at 768 pixels wide, no page is wider than the screen
  (`document.documentElement.scrollWidth` against the viewport), no element
  scrolls sideways or reaches past the right edge, and no two cells of a
  project's line overlap.
- A blocked holdup shows the word "blocked" once.
- Every page carries the same navigation.
"""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from keisaku.clock import NOW_ENV
from make_demo import DEMO_NOW, build_demo

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "docs" / "images"

# Another program on the machine this was written on listens here; a free
# port is always asked of the system, and this one is never used.
AVOID_PORTS = frozenset({8730})

# Exit statuses.
OK, LAYOUT_FAILED, NO_BROWSER = 0, 1, 2

# The pages every width check visits: a path, and a short name for messages.
PAGES = (
    ("/", "Projects"),
    ("/?mode=edit", "Projects in Edit"),
    ("/work/coop-pantry", "detail"),
    ("/desk", "Bulk edit"),
    ("/families", "Families"),
)

# The navigation every page carries, in order.
NAVIGATION = ["Projects", "Bulk edit", "Families"]

# Measures the page from inside the browser. Returns a list of problems.
_WIDTH_PROBE = """
() => {
  const problems = [];
  const width = window.innerWidth;
  const root = document.documentElement;
  if (root.scrollWidth > width) {
    problems.push(`the page is ${root.scrollWidth}px wide in a ${width}px window`);
  }
  const name = el => {
    const id = el.id ? '#' + el.id : '';
    const cls = typeof el.className === 'string' && el.className.trim()
      ? '.' + el.className.trim().split(/\\s+/).join('.') : '';
    return el.tagName.toLowerCase() + id + cls;
  };
  for (const el of document.body.querySelectorAll('*')) {
    if (!el.checkVisibility({visibilityProperty: true, opacityProperty: true})) continue;
    const style = getComputedStyle(el);
    if (['auto', 'scroll'].includes(style.overflowX) && el.scrollWidth > el.clientWidth + 1) {
      problems.push(`${name(el)} scrolls sideways (${el.scrollWidth}px in ${el.clientWidth}px)`);
    }
    const box = el.getBoundingClientRect();
    if (box.width > 0 && box.right > width + 1 && !el.closest('[inert]')) {
      let clipped = false;
      for (let up = el.parentElement; up; up = up.parentElement) {
        const ox = getComputedStyle(up).overflowX;
        if (ox !== 'visible' && up.getBoundingClientRect().right <= width + 1) {
          clipped = true;
          break;
        }
      }
      if (!clipped) problems.push(`${name(el)} reaches ${Math.round(box.right)}px`);
    }
  }
  for (const line of document.querySelectorAll('.line')) {
    if (!line.checkVisibility()) continue;
    const cells = [...line.children].filter(c => c.checkVisibility());
    for (let i = 0; i < cells.length; i += 1) {
      for (let j = i + 1; j < cells.length; j += 1) {
        const a = cells[i].firstElementChild || cells[i];
        const b = cells[j].firstElementChild || cells[j];
        const p = a.getBoundingClientRect();
        const q = b.getBoundingClientRect();
        if (!p.width || !q.width) continue;
        const across = p.left < q.right - 1 && q.left < p.right - 1;
        if (across && p.top < q.bottom - 1 && q.top < p.bottom - 1) {
          const id = line.closest('details').dataset.id;
          problems.push(`${id}: ${name(cells[i])} overlaps ${name(cells[j])}`);
        }
      }
    }
  }
  return [...new Set(problems)];
}
"""

_CLIPPED = """
() => [
  ...[...document.querySelectorAll('#head button, .line .chip')]
    .filter(b => b.checkVisibility() && b.scrollWidth > b.clientWidth)
    .map(b => b.textContent.trim()),
  ...[...document.querySelectorAll('.line .nm')]
    .filter(n => n.checkVisibility() && n.getBoundingClientRect().width < 40)
    .map(n => `the name ${n.textContent.trim()}`),
]
"""

_NAVIGATION = """
() => [...document.querySelectorAll('.app-nav a')]
  .filter(a => a.checkVisibility())
  .map(a => a.textContent.trim())
"""


@dataclass(frozen=True)
class Shot:
    """One image: its file name, the page, the viewport, the colour scheme,
    and what to do on the page before taking it."""

    name: str
    path: str
    width: int
    height: int
    dark: bool = False
    full_page: bool = False
    prepare: Callable[["Page"], None] | None = None


def _open_line(work_id: str) -> Callable[["Page"], None]:
    def prepare(page: "Page") -> None:
        page.click(f"#w-{work_id} > summary")

    return prepare


def _open_chain(work_id: str) -> Callable[["Page"], None]:
    def prepare(page: "Page") -> None:
        page.click(f"#w-{work_id} + .chain-button")
        page.wait_for_selector("#chain-pane .ho")

    return prepare


def _open_chain_at_full_chain(work_id: str) -> Callable[["Page"], None]:
    """The chain pane open, scrolled to its full chain: the Kamae documents
    and every ho, the one in progress open on its agent tasks."""

    def prepare(page: "Page") -> None:
        _open_chain(work_id)(page)
        page.evaluate(
            """() => {
              const content = document.querySelector('#chain-pane .pane-content');
              const heading = [...content.querySelectorAll('h3')]
                .find(h => h.textContent === 'Full chain');
              content.scrollTop = heading.parentElement.offsetTop - content.offsetTop;
            }"""
        )

    return prepare


SHOTS = (
    Shot("projects-light.png", "/", 1400, 640),
    Shot("projects-dark.png", "/", 1400, 640, dark=True),
    Shot("projects-expanded.png", "/", 1400, 940, prepare=_open_line("coop-pantry")),
    Shot("projects-edit.png", "/?mode=edit", 1400, 1000, prepare=_open_line("trackfold")),
    Shot("project-detail.png", "/work/coop-pantry", 1280, 800, full_page=True),
    Shot("chain-pane.png", "/", 1400, 900, prepare=_open_chain_at_full_chain("trackfold")),
    Shot("desk.png", "/desk", 1400, 800, full_page=True),
    Shot("families.png", "/families", 1280, 800, full_page=True),
    Shot("projects-phone.png", "/", 390, 844),
)


def free_port() -> int:
    """A port on 127.0.0.1 that nothing listens on, never one in
    `AVOID_PORTS`."""
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port: int = probe.getsockname()[1]
        if port not in AVOID_PORTS:
            return port


def demo_environment() -> dict[str, str]:
    """This process's environment with keisaku's clock fixed at the demo's
    moment."""
    return {**os.environ, NOW_ENV: DEMO_NOW}


@contextmanager
def dashboard(manifest: Path, timeout: float = 30.0) -> Iterator[str]:
    """`keisaku serve` over `manifest` on a free local port, for the
    duration; yields its address. The server is stopped on the way out,
    whatever happened."""
    port = free_port()
    command = [sys.executable, "-m", "keisaku.cli", "serve", "--manifest", str(manifest)]
    server = subprocess.Popen(
        [*command, "--port", str(port)],
        env=demo_environment(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    address = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + timeout
        while True:
            if server.poll() is not None:
                error = server.stderr.read().decode() if server.stderr else ""
                raise RuntimeError(f"the dashboard did not start: {error.strip()}")
            try:
                with urllib.request.urlopen(address + "/", timeout=2):
                    break
            except (urllib.error.URLError, ConnectionError):
                if time.monotonic() > deadline:
                    raise RuntimeError(f"the dashboard did not answer at {address}") from None
                time.sleep(0.2)
        yield address
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        if server.stderr:
            server.stderr.close()


def open_page(browser: "Browser", url: str, width: int, height: int, *, dark: bool) -> "Page":
    """A fresh page at `url`, at the viewport and colour scheme given, with
    the page's own script settled."""
    context = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2,
        color_scheme="dark" if dark else "light",
        reduced_motion="reduce",
    )
    page = context.new_page()
    page.goto(url)
    page.wait_for_load_state("networkidle")
    page.wait_for_function(
        "document.documentElement.classList.contains('js') || !document.getElementById('list')"
    )
    return page


def layout_problems(browser: "Browser", base: str) -> list[str]:
    """Every layout check over every page; an empty list when all pass."""
    problems: list[str] = []
    for width in (1400, 1100):
        page = open_page(browser, base + "/", width, 900, dark=False)
        clipped: list[str] = page.evaluate(_CLIPPED)
        problems += [f"at {width}px {text!r} is cut off" for text in clipped]
        _open_chain("trackfold")(page)
        clipped = page.evaluate(_CLIPPED)
        problems += [
            f"at {width}px with the chain pane open, {text!r} is cut off" for text in clipped
        ]
        page.context.close()
    for width in (390, 768):
        for path, label in PAGES:
            page = open_page(browser, base + path, width, 844, dark=False)
            found: list[str] = page.evaluate(_WIDTH_PROBE) + page.evaluate(_CLIPPED)
            problems += [f"{label} at {width}px: {problem}" for problem in found]
            page.context.close()
    for path, label in PAGES:
        page = open_page(browser, base + path, 1400, 900, dark=False)
        navigation: list[str] = page.evaluate(_NAVIGATION)
        if navigation != NAVIGATION:
            problems.append(f"{label} shows the navigation {navigation}, not {NAVIGATION}")
        page.context.close()
    page = open_page(browser, base + "/work/coop-pantry", 1280, 800, dark=False)
    holdup: str = page.inner_text("#work-detail .prose.blocked")
    if holdup.lower().count("blocked") != 1:
        problems.append(f"the detail page's holdup says 'blocked' more than once: {holdup!r}")
    page.context.close()
    return problems


def take(browser: "Browser", base: str, shot: Shot, out: Path) -> Path:
    """Take one image and return its path."""
    page = open_page(browser, base + shot.path, shot.width, shot.height, dark=shot.dark)
    if shot.prepare is not None:
        shot.prepare(page)
    page.wait_for_timeout(250)
    path = out / shot.name
    page.screenshot(path=str(path), full_page=shot.full_page)
    page.context.close()
    return path


def write_status(manifest: Path, out: Path) -> Path:
    """`keisaku status` over the workspace, as a terminal shows it."""
    done = subprocess.run(
        [sys.executable, "-m", "keisaku.cli", "status", "--manifest", str(manifest)],
        env=demo_environment(),
        check=True,
        capture_output=True,
        text=True,
    )
    path = out / "status.txt"
    path.write_text(done.stdout, encoding="utf-8")
    return path


def launch_chrome(playwright: Any) -> "Browser | None":
    """The installed Google Chrome, headless, or None when it cannot be
    started."""
    from playwright.sync_api import Error as PlaywrightError

    try:
        browser: Browser = playwright.chromium.launch(channel="chrome", headless=True)
    except PlaywrightError as exc:
        print(f"capture_screenshots: Google Chrome could not be started: {exc}", file=sys.stderr)
        return None
    return browser


def capture(out: Path) -> int:
    """Build the workspace, photograph it into `out`, and check the layout.
    Returns the exit status."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "capture_screenshots: Playwright is not installed. Run it as "
            "`uv run --group screenshots python scripts/capture_screenshots.py`.",
            file=sys.stderr,
        )
        return NO_BROWSER
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="keisaku-demo-") as scratch:
        manifest = build_demo(Path(scratch) / "workspace")
        print(f"wrote {write_status(manifest, out)}")
        with dashboard(manifest) as base, sync_playwright() as playwright:
            browser = launch_chrome(playwright)
            if browser is None:
                return NO_BROWSER
            try:
                for shot in SHOTS:
                    path = take(browser, base, shot, out)
                    print(f"wrote {path} ({path.stat().st_size // 1024} KB)")
                problems = layout_problems(browser, base)
            finally:
                browser.close()
    for problem in problems:
        print(f"layout: {problem}", file=sys.stderr)
    if problems:
        print(f"capture_screenshots: {len(problems)} layout problem(s)", file=sys.stderr)
        return LAYOUT_FAILED
    print("layout: every check passed")
    return OK


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Photograph keisaku's dashboard over the demo workspace and check its "
        "layout. Needs the screenshots dependency group and an installed Google Chrome.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        metavar="DIR",
        help=f"where to write the images (default: {DEFAULT_OUT.relative_to(ROOT)})",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    return capture(parse_args(argv).out)


if __name__ == "__main__":
    sys.exit(main())
