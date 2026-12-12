"""Addresses inside text the harvesters take from a project's own files.

An address can stand anywhere a harvester reads text: a README link's label
as well as its destination, the README's first heading (the name, and so a
companion's label on its parent), the description's paragraphs, and the
keys of a package manifest's dependencies (the stack and the tags). Any of
them can carry an address with credentials in it, and every one reaches the
state file, the recorded defaults, the live reads, and, for a public
project, the feed. One rule cleans all of them where the text is read: an
address loses its user information, and an address that carries a query or
a parameter-shaped fragment, or that cannot be read as an address, is
dropped from the text. Each test harvests real projects, refreshes them,
and emits the projections, then looks for the secret in everything keisaku
wrote or served.
"""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from conftest import make_project
from keisaku.aggregate import full_envelope
from keisaku.cli import app
from keisaku.editorial import write_editorial
from keisaku.emit import emit_projections
from keisaku.ingest.addresses import without_secret_addresses
from keisaku.ingest.description import parse_description
from keisaku.ingest.repo import derive_repo_fields
from keisaku.live import compose_focused, compose_live
from keisaku.manifest import load_manifest, projections_dir
from keisaku.models import Link
from keisaku.refresh import refresh_all

SECRET = "s3cret-zq"


@pytest.mark.parametrize(
    ("written", "kept"),
    [
        # User information goes; the rest of the address stays.
        (f"see https://ci:{SECRET}@demo.example/app now", "see https://demo.example/app now"),
        (f"https://{SECRET}@demo.example", "https://demo.example"),
        (f"git+ssh://deploy:{SECRET}@git.example.org/x.git", "git+ssh://git.example.org/x.git"),
        (f"ftp://a:{SECRET}@b@files.example/x", "ftp://files.example/x"),  # the last @ ends it
        # In a Markdown link, the label and the destination are each cleaned.
        (
            f"[https://u:{SECRET}@demo.example/](https://u:{SECRET}@demo.example/)",
            "[https://demo.example/](https://demo.example/)",
        ),
        # Brackets in the user information do not hide it.
        (f"[https://u[x]:{SECRET}@demo.example](x)", "[https://demo.example](x)"),
        # A query, a bare `?`, or a parameter-shaped fragment: the address goes.
        (f"see https://demo.example/app?token={SECRET} now", "see  now"),
        ("see https://demo.example/app? now", "see  now"),
        (f"see https://demo.example/#access_token={SECRET}.", "see "),
        (f"[https://demo.example/?k={SECRET}](https://demo.example/)", "[](https://demo.example/)"),
        # An address that cannot be read as one goes.
        ("[demo](https://[unclosed/app)", "[demo]()"),
        # Ordinary text and addresses are left exactly as written.
        ("https://demo.example/app#usage", "https://demo.example/app#usage"),
        ("http://demo.example:8080/", "http://demo.example:8080/"),
        ("a post at https://blog.example/@name/post", "a post at https://blog.example/@name/post"),
        ("write to someone@example.org", "write to someone@example.org"),
        ("[Live](https://demo.example/app)", "[Live](https://demo.example/app)"),
        ("no address here", "no address here"),
    ],
)
def test_the_rule_on_text(written: str, kept: str) -> None:
    assert without_secret_addresses(written) == kept
    assert SECRET not in without_secret_addresses(written)


# ── at each harvester ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("line", "links"),
    [
        # The address as its own label: both sides lose the credentials.
        (
            f"Live: [https://u:{SECRET}@demo.example/x](https://u:{SECRET}@demo.example/x)",
            [Link(label="https://demo.example/x", url="https://demo.example/x")],
        ),
        # A label holding an address among words.
        (
            f"Live: [demo at https://u:{SECRET}@demo.example](https://demo.example/)",
            [Link(label="demo at https://demo.example", url="https://demo.example/")],
        ),
        # A label holding an address with a query: the label is nothing
        # once that address goes, so no link is derived.
        (f"Live: [https://demo.example/?k={SECRET}](https://demo.example/)", []),
        # The link pattern reads a destination past a `]`, where the text
        # rule ends an address; the destination is checked again whole.
        (f"Live: [demo](https://demo.example/a]?k={SECRET})", []),
        ("Live: [demo](https://demo.example]x/)", []),  # cannot be read as an address
        ("Live: [demo](https:///no-host)", []),
        # An ordinary marked link is unchanged.
        (
            "Live: [demo](https://demo.example/x)",
            [Link(label="demo", url="https://demo.example/x")],
        ),
    ],
)
def test_a_readme_link_label_carries_no_credentials(
    tmp_path: Path, line: str, links: list[Link]
) -> None:
    (tmp_path / "README.md").write_text(f"# Lamp\n\n{line}\n", "utf-8")
    assert derive_repo_fields(tmp_path)["links"] == links


def test_the_readme_heading_carries_no_credentials(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        f"# Lamp [https://u:{SECRET}@demo.example](https://u:{SECRET}@demo.example)\n", "utf-8"
    )
    assert derive_repo_fields(tmp_path)["name"] == "Lamp https://demo.example"


def test_dependency_names_carry_no_credentials(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    f"https://u:{SECRET}@registry.example/pkg.tgz": "1",
                    f"https://registry.example/other.tgz?token={SECRET}": "1",
                    "left-pad": "1",
                }
            }
        ),
        "utf-8",
    )
    (tmp_path / "Cargo.toml").write_text(
        f'[dependencies]\n"https://u:{SECRET}@crates.example/c" = "1"\nserde = "1"\n', "utf-8"
    )
    fields = derive_repo_fields(tmp_path)
    assert fields["tech_stack"] == (
        "JavaScript (https://registry.example/pkg.tgz, left-pad); "
        "Rust (https://crates.example/c, serde)"
    )
    tags = fields["tags"]
    assert isinstance(tags, list)
    # Tags are kebab-case, so the secret would survive with its hyphen moved.
    assert SECRET.replace("-", "") not in "".join(tags).replace("-", "")
    assert "left-pad" in tags and "serde" in tags


def test_the_description_carries_no_credentials(tmp_path: Path) -> None:
    (tmp_path / "metadata").mkdir()
    (tmp_path / "metadata" / "description.md").write_text(
        f"A lamp, hosted at https://u:{SECRET}@demo.example/lamp.\n\n"
        f"Signed copies at https://demo.example/get?sig={SECRET} for now.\n",
        "utf-8",
    )
    parsed = parse_description(tmp_path)
    assert parsed.short == "A lamp, hosted at https://demo.example/lamp."
    assert parsed.substantive == ["Signed copies at  for now."]


# ── through refresh, the state file, every projection, and every face ────────

MANIFEST = """\
version: 1
projects:
  - path: lantern
  - path: lantern-site
    companion_of: lantern
    role: sales
"""


@pytest.fixture
def body(tmp_path: Path) -> Path:
    lantern = make_project(tmp_path, "lantern")
    (lantern / "README.md").write_text(
        f"# Lantern [https://u:{SECRET}@lantern.example](https://lantern.example)\n\n"
        f"Live: [https://deploy:{SECRET}@demo.example/x](https://deploy:{SECRET}@demo.example/x)\n"
        f"Try it: [https://demo.example/?key={SECRET}](https://demo.example/try)\n",
        "utf-8",
    )
    (lantern / "metadata").mkdir()
    (lantern / "metadata" / "description.md").write_text(
        f"A lantern at https://u:{SECRET}@lantern.example/.\n\n"
        f"Mirror: https://mirror.example/?t={SECRET}\n",
        "utf-8",
    )
    (lantern / "package.json").write_text(
        json.dumps({"dependencies": {f"https://u:{SECRET}@registry.example/p.tgz": "1"}}),
        "utf-8",
    )
    site = make_project(tmp_path, "lantern-site")
    (site / "README.md").write_text(
        f"# Shop https://u:{SECRET}@shop.example\n\nLive: [shop](https://shop.example)\n", "utf-8"
    )
    path = tmp_path / "keisaku.yaml"
    path.write_text(MANIFEST, "utf-8")
    manifest = load_manifest(path)
    assert not refresh_all(manifest).failed
    write_editorial(manifest, "lantern", "visibility", "public")
    emit_projections(load_manifest(path), projections_dir(path))
    return tmp_path


def test_no_credential_reaches_a_state_file_or_a_projection(body: Path) -> None:
    out = projections_dir(body / "keisaku.yaml")
    for path in [
        body / "lantern" / ".keisaku.json",
        body / "lantern-site" / ".keisaku.json",
        *(out / f"{name}.json" for name in ("full", "public", "status")),
    ]:
        assert SECRET not in path.read_text("utf-8"), path


def test_the_cleaned_text_still_reaches_the_feed(body: Path) -> None:
    public = json.loads((projections_dir(body / "keisaku.yaml") / "public.json").read_text())
    (lantern,) = public["works"]
    assert lantern["name"] == "Lantern https://lantern.example"
    assert lantern["short_description"] == "A lantern at https://lantern.example/."
    assert lantern["substantive_description"] == ["Mirror:"]
    assert lantern["links"] == [
        {"label": "https://demo.example/x", "url": "https://demo.example/x"},
        {"label": "Shop https://shop.example", "url": "https://shop.example", "role": "sales"},
    ]
    assert lantern["tags"] == ["javascript", "https-registry-example-p-tgz"]


def test_the_recorded_defaults_carry_no_credentials(body: Path) -> None:
    state = json.loads((body / "lantern" / ".keisaku.json").read_text("utf-8"))
    defaults = state["works"][0]["_keisaku"]["derived_defaults"]
    assert defaults["name"] == "Lantern https://lantern.example"
    assert defaults["links"] == [
        {"label": "https://demo.example/x", "url": "https://demo.example/x"}
    ]


def test_no_credential_reaches_a_live_read(body: Path) -> None:
    manifest = load_manifest(body / "keisaku.yaml")
    assert SECRET not in json.dumps(full_envelope(compose_live(manifest)))
    assert SECRET not in json.dumps(full_envelope(compose_focused(manifest, "lantern")))


def test_no_credential_reaches_the_command_line(body: Path) -> None:
    manifest = str(body / "keisaku.yaml")
    runner = CliRunner()
    for args in (["refresh"], ["aggregate"], ["status"]):
        result = runner.invoke(app, [*args, "--manifest", manifest])
        assert result.exit_code == 0, result.output
        assert SECRET not in result.output
    public = projections_dir(body / "keisaku.yaml") / "public.json"
    assert SECRET not in public.read_text("utf-8")
