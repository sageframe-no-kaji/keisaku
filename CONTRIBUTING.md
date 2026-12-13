# Contributing

## Setting up

Keisaku needs Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/sageframe-no-kaji/keisaku
cd keisaku
uv sync --all-groups --all-extras
uv run pre-commit install
```

`--all-extras` installs the dashboard (`server`) and the watch (`watch`), which the tests need. `--all-groups` adds the `screenshots` group (Playwright) beside the default `dev` group.

## The verification stack

Every commit passes four checks, in this order:

```sh
uv run ruff format .
uv run ruff check .
uv run mypy
uv run pytest
```

mypy runs in strict mode over `src`, `tests` and `scripts`. pytest enforces line and branch coverage of 90 percent over `src/keisaku`. The pre-commit hook runs all four, and the CI workflow (`.github/workflows/ci.yml`) runs them on every push and pull request on the oldest and newest supported Python. A type error that has to stay carries a comment naming the error code and why.

The browser tests in `tests/test_browser.py` are marked `slow` and left out of the default run. They need the installed Chrome and the `screenshots` group:

```sh
uv run --group screenshots pytest -m slow --no-cov
```

## Fixtures are invented

Every project in the tests, the demo workspace and the documentation is invented: Lantern, Orchard, Trackfold, Tillroll and the rest. Nothing private enters this repository. That means no real project names as fixtures, no personal paths, host names or account names, and no credentials or tokens, not even ones that look harmless. Test projects are built in temporary folders, and `tests/conftest.py` isolates git and clears every `KEISAKU_*` variable for each test.

## The screenshots

The images in `docs/images/` and `docs/images/status.txt` are generated, never taken by hand:

```sh
uv run --group screenshots python scripts/capture_screenshots.py
```

The script builds the demo workspace (`scripts/make_demo.py`) in a temporary folder, serves it with the clock fixed by `KEISAKU_NOW`, photographs each page with Playwright and the installed Chrome, and checks the layout at phone, tablet and desktop widths. It exits non-zero when a check fails. Regenerate the images whenever a change alters what a page shows, and commit them with that change.

## How the project is built

Keisaku is built under the [Ho System](https://github.com/sageframe-no-kaji/ho-system). Its planning chain is kept in the open in [ho-process/](ho-process/): the seed, the system design, the ho overview, one document per unit of work under `hos/`, and the state memory. [README.md](README.md) is the chain's third document. A change of substance starts from that chain: the system design says what is decided, and the current ho document says what is in scope.

[docs/architecture.md](docs/architecture.md) is the map of the code.
