"""The manifest: its shape, its validation, and where its paths point."""

import re
from pathlib import Path

import pytest

from keisaku.manifest import (
    LABEL_KEYS,
    MANIFEST_ENV,
    ROOT_MAP_ENV,
    FamilyEntry,
    KeisakuManifest,
    ProjectEntry,
    check_tag_ids,
    label_words,
    load_manifest,
    locate_manifest,
    parse_manifest,
    projections_dir,
    resolve_path,
)


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "keisaku.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _load(tmp_path: Path, body: str) -> KeisakuManifest:
    return load_manifest(_write(tmp_path, "version: 1\n" + body))


@pytest.fixture(autouse=True)
def _no_root_map(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ROOT_MAP_ENV, raising=False)
    monkeypatch.delenv(MANIFEST_ENV, raising=False)


# ── loading ──────────────────────────────────────────────────────────────────


def test_manifest_loads_projects_and_their_keys(tmp_path: Path) -> None:
    manifest = _load(
        tmp_path,
        "projects:\n"
        "  - path: ~/code/lantern\n"
        "  - path: /abs/orchard\n"
        "    id: the-orchard\n"
        "    contract_path: docs/state.md\n"
        "    read_only: true\n",
    )
    assert manifest.version == 1
    lantern, orchard = manifest.projects
    assert (lantern.read_only, lantern.id, lantern.contract_path) == (False, None, None)
    assert orchard.contract_path == Path("docs/state.md")
    assert orchard.read_only is True
    assert orchard.registered_id() == "the-orchard"
    assert lantern.registered_id() == "lantern"


def test_a_manifest_with_only_projects_loads(tmp_path: Path) -> None:
    manifest = load_manifest(_write(tmp_path, "projects:\n  - path: /abs/lantern\n"))
    assert len(manifest.projects) == 1
    assert manifest.labels == {} and manifest.families == [] and manifest.doors == []
    assert manifest.types == {} and manifest.themes == {}


def test_the_full_shape_loads(tmp_path: Path) -> None:
    manifest = _load(
        tmp_path,
        "projects:\n  - path: /p/lantern\n"
        "labels:\n  door: Section\n  family: Range\n  lead: Anchor\n"
        "families:\n"
        "  - id: lights\n    name: Lights\n    closeness: kin\n    lead: lantern\n"
        "    members: [lantern, beacon]\n    attached: [wick]\n"
        "doors:\n  - {id: tools, number: 1, name: Tools, intro: Things that help.}\n"
        "types:\n  instrument: Instrument\n"
        "themes:\n  light: {label: Light, description: On seeing.}\n  dark: {label: Dark}\n",
    )
    assert manifest.labels == {"door": "Section", "family": "Range", "lead": "Anchor"}
    (family,) = manifest.families
    assert family.closeness == "kin"
    assert manifest.types == {"instrument": "Instrument"}
    assert manifest.themes["light"].description == "On seeing."
    assert manifest.themes["dark"].description is None
    assert manifest.door_ids() == ["tools"]


def test_missing_manifest_names_the_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="manifest not found"):
        load_manifest(tmp_path / "keisaku.yaml")


def test_unparseable_yaml_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not valid YAML"):
        load_manifest(_write(tmp_path, "projects: [unclosed\n  - nonsense: ["))


@pytest.mark.parametrize(
    "text",
    [
        "projects:\n  - path: /a\n    shiny: true\n",
        "shiny: true\n",
        "families:\n  - {id: f, name: F, chief: a, members: [a]}\n",
        "families:\n  - {id: f, name: F, satellites: [a]}\n",
        "projects:\n  - path: /a\n    work_id: a\n",
    ],
)
def test_unknown_keys_are_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValueError, match="invalid"):
        load_manifest(_write(tmp_path, text))


@pytest.mark.parametrize(
    "key",
    [
        "writings",
        "works_source",
        "portfolio_overlay",
        "catalog_visibility",
        "catalog_doors",
        "repo_doors",
        "writing_visibility",
        "portfolio_assignments",
        "repos",
    ],
)
def test_keys_that_left_the_manifest_are_rejected(tmp_path: Path, key: str) -> None:
    with pytest.raises(ValueError, match="invalid"):
        load_manifest(_write(tmp_path, f"{key}: {{}}\n"))


def test_empty_file_is_an_empty_manifest(tmp_path: Path) -> None:
    assert load_manifest(_write(tmp_path, "")).model_dump() == KeisakuManifest().model_dump()


# ── paths ────────────────────────────────────────────────────────────────────


def test_tilde_expands_at_root() -> None:
    entry = ProjectEntry(path=Path("~/code/lantern"))
    assert entry.root() == Path.home() / "code" / "lantern"


def test_an_absolute_path_is_used_as_written(tmp_path: Path) -> None:
    manifest = _load(tmp_path, "projects:\n  - path: /abs/lantern\n")
    assert manifest.projects[0].root() == Path("/abs/lantern")


def test_a_relative_path_resolves_against_the_manifests_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "config"
    home.mkdir()
    path = home / "keisaku.yaml"
    path.write_text("projects:\n  - path: lantern\n  - path: ../code/beacon\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)  # elsewhere: the working folder must not matter
    lantern, beacon = load_manifest(path).projects
    assert lantern.root() == home / "lantern"
    assert beacon.root() == home / ".." / "code" / "beacon"
    assert lantern.path == Path("lantern")  # the declaration itself is untouched


def test_a_relative_manifest_path_still_anchors_its_projects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, "projects:\n  - path: lantern\n")
    monkeypatch.chdir(tmp_path)
    manifest = load_manifest(Path("keisaku.yaml"))
    monkeypatch.chdir("/")
    assert manifest.projects[0].root() == tmp_path / "lantern"


def test_an_entry_built_in_code_resolves_against_the_working_folder() -> None:
    assert ProjectEntry(path=Path("lantern")).root() == Path("lantern")


def test_the_root_map_rewrites_a_declared_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ROOT_MAP_ENV, "~/code=/mnt/sync/code")
    assert ProjectEntry(path=Path("~/code/lantern")).root() == Path("/mnt/sync/code/lantern")
    assert ProjectEntry(path=Path("~/elsewhere/x")).root() == Path.home() / "elsewhere" / "x"
    assert ProjectEntry(path=Path("~/codex/x")).root() == Path.home() / "codex" / "x"


def test_the_root_map_matches_the_absolute_form_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ROOT_MAP_ENV, f"{Path.home()}/code=/mnt/code")
    assert ProjectEntry(path=Path("~/code/lantern")).root() == Path("/mnt/code/lantern")
    monkeypatch.setenv(ROOT_MAP_ENV, f"{tmp_path}=/mnt/synced")
    manifest = load_manifest(_write(tmp_path, "projects:\n  - path: lantern\n"))
    assert manifest.projects[0].root() == Path("/mnt/synced/lantern")


def test_the_root_map_target_may_use_a_tilde(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ROOT_MAP_ENV, "/srv/code=~/mirror")
    assert resolve_path(Path("/srv/code/lantern")) == Path.home() / "mirror" / "lantern"


def test_the_root_map_is_read_at_call_time(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = ProjectEntry(path=Path("/srv/code/lantern"), contract_path=Path("docs/state.md"))
    assert entry.root() == Path("/srv/code/lantern")
    monkeypatch.setenv(ROOT_MAP_ENV, "/srv/code=/a")
    assert entry.root() == Path("/a/lantern")
    monkeypatch.setenv(ROOT_MAP_ENV, "")  # empty means unset
    assert entry.root() == Path("/srv/code/lantern")
    assert entry.contract_path == Path("docs/state.md")  # project-relative, never mapped


@pytest.mark.parametrize("value", ["/no/equals", "=/to", "/from=", " = "])
def test_a_malformed_root_map_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv(ROOT_MAP_ENV, value)
    with pytest.raises(ValueError, match=f"{ROOT_MAP_ENV} must be <from>=<to>"):
        resolve_path(Path("/x"))


# ── locating the manifest ────────────────────────────────────────────────────


def test_locate_prefers_the_explicit_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MANIFEST_ENV, str(tmp_path / "env.yaml"))
    _write(tmp_path, "")
    assert locate_manifest(Path("~/m.yaml"), cwd=tmp_path) == Path.home() / "m.yaml"


def test_locate_then_reads_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(MANIFEST_ENV, str(tmp_path / "absent.yaml"))
    _write(tmp_path, "")
    # Named by the environment: returned even with no file, so a load names it.
    assert locate_manifest(cwd=tmp_path) == tmp_path / "absent.yaml"


def test_locate_then_the_working_folder_then_the_user_config(tmp_path: Path) -> None:
    cwd, home = tmp_path / "work", tmp_path / "home"
    cwd.mkdir()
    user = home / ".config" / "keisaku" / "keisaku.yaml"
    assert locate_manifest(cwd=cwd, home=home) is None
    user.parent.mkdir(parents=True)
    user.write_text("", encoding="utf-8")
    assert locate_manifest(cwd=cwd, home=home) == user
    _write(cwd, "")
    assert locate_manifest(cwd=cwd, home=home) == cwd / "keisaku.yaml"


def test_locate_defaults_to_the_process_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write(tmp_path, "")
    assert locate_manifest() == Path.cwd() / "keisaku.yaml"


def test_projections_sit_beside_the_manifest(tmp_path: Path) -> None:
    assert projections_dir(tmp_path / "keisaku.yaml") == tmp_path / "aggregate"


# ── families ─────────────────────────────────────────────────────────────────

_FAMILY = """families:
  - id: lights
    name: "Lights"
    closeness: bonded
    lead: lantern
    members: [lantern, beacon]
    attached: [wick]
"""


def test_families_load_and_project_roles(tmp_path: Path) -> None:
    (family,) = _load(tmp_path, _FAMILY).families
    assert family.all_members() == ["lantern", "beacon", "wick"]
    assert family.role_of("lantern") == "lead"
    assert family.role_of("beacon") == "member"
    assert family.role_of("wick") == "attached"
    assert family.role_of("stranger") is None


def test_a_family_of_peers_has_no_lead_and_closeness_is_optional() -> None:
    family = FamilyEntry(id="peers", name="Peers", members=["a", "b"])
    assert family.closeness is None
    assert family.role_of("a") == "member"


def test_family_lead_must_be_a_member(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a member"):
        _load(tmp_path, "families:\n  - {id: x, name: X, lead: ghost, members: [a]}\n")


def test_attached_projects_need_a_lead(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="need a lead"):
        _load(tmp_path, "families:\n  - {id: x, name: X, members: [a], attached: [b]}\n")


def test_a_family_id_names_one_declaration(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="family x: id is declared twice"):
        _load(
            tmp_path,
            "families:\n  - {id: x, name: X, members: [a]}\n  - {id: x, name: Y, members: [b]}\n",
        )


def test_a_project_belongs_to_at_most_one_family(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="two families"):
        _load(
            tmp_path,
            "families:\n"
            "  - {id: x, name: X, members: [a]}\n"
            "  - {id: y, name: Y, lead: b, members: [b], attached: [a]}\n",
        )


# ── companions ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("role: sales", "project /r/site: role needs companion_of — a role types a companion's"),
        ("companion_of: app", "project /r/site: companion_of needs a role (live, demo, sales, inf"),
        ("companion_of: app\n    role: production", "Input should be 'live', 'demo', 'sales'"),
        ("companion_of: App_X\n    role: sales", "project /r/site: companion_of must be a project"),
        (
            "companion_of: 'family:'\n    role: sales",
            "companion_of must be a project id or family:",
        ),
        (
            "companion_of: family:nope\n    role: sales",
            "project /r/site: companion_of names family nope, which the manifest does not declare",
        ),
        ("companion_url: https://a.example", "companion_url needs a companion"),
        (
            "companion_of: app\n    role: sales\n    companion_url: ftp://a.example",
            "absolute HTTP(S) URL",
        ),
        (
            "companion_of: app\n    role: sales\n    companion_url: https://u:p@a.example",
            "absolute HTTP(S) URL",
        ),
        (
            "companion_of: app\n    role: sales\n    companion_url: 'https://a.example/x y'",
            "absolute HTTP(S) URL",
        ),
    ],
)
def test_companion_keys_are_validated_at_load(tmp_path: Path, entry: str, message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)) as caught:
        _load(tmp_path, f"projects:\n  - path: /r/site\n    {entry}\n")
    assert str(tmp_path / "keisaku.yaml") in str(caught.value)  # the file is named


def test_a_companion_of_a_project_or_a_declared_family_loads(tmp_path: Path) -> None:
    manifest = _load(
        tmp_path,
        "projects:\n  - path: /r/site\n    companion_of: app\n    role: sales\n"
        "    companion_url: https://app.example/buy\n"
        "  - path: /r/about\n    companion_of: family:fam\n    role: informational\n"
        "families:\n  - id: fam\n    name: Fam\n",
    )
    site, about = manifest.projects
    assert (site.companion_of, site.role, site.companion_family()) == ("app", "sales", None)
    assert site.companion_url == "https://app.example/buy"
    assert about.companion_family() == "fam"
    assert ProjectEntry(path=Path("/r/x")).companion_family() is None


# ── doors and vocabularies ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("doors", "message"),
    [
        ("  - {id: Mac, number: 1, name: M}\n", "door Mac: id must be kebab-case"),
        (
            "  - {id: a, number: 1, name: A}\n  - {id: a, number: 2, name: B}\n",
            "door a: id is declared twice",
        ),
        (
            "  - {id: a, number: 1, name: A}\n  - {id: b, number: 1, name: B}\n",
            "door b: number 1 is also a's",
        ),
    ],
)
def test_doors_are_validated_at_load(tmp_path: Path, doors: str, message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        _load(tmp_path, "doors:\n" + doors)


def test_doors_load_in_order(tmp_path: Path) -> None:
    manifest = _load(
        tmp_path,
        "doors:\n  - {id: b, number: 2, name: B, intro: Two.}\n  - {id: a, number: 1, name: A}\n",
    )
    assert manifest.door_ids() == ["b", "a"]
    assert manifest.doors[0].intro == "Two." and manifest.doors[1].intro is None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("types:\n  Bad_Id: Bad\n", "type 'Bad_Id': id must be kebab-case"),
        ("types:\n  tool: '  '\n", "type tool: label must not be blank"),
        ("themes:\n  Light: {label: L}\n", "theme 'Light': id must be kebab-case"),
        ("themes:\n  light: {label: ''}\n", "theme light: label must not be blank"),
        ("labels:\n  door: ' '\n", "label for 'door' must not be blank"),
        (
            "labels:\n  section: Section\n",
            "labels: 'section' is not a label keisaku shows; the keys are type, theme, door, "
            "family, lead, attached, companion",
        ),
    ],
)
def test_vocabularies_are_validated_at_load(tmp_path: Path, body: str, message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        _load(tmp_path, body)


def test_every_label_key_is_accepted_and_the_words_fall_back_to_defaults(tmp_path: Path) -> None:
    body = "labels:\n" + "".join(f"  {key}: Word {key}\n" for key in LABEL_KEYS)
    manifest = _load(tmp_path, body)
    assert label_words(manifest.labels) == {key: f"Word {key}" for key in LABEL_KEYS}
    assert label_words({"family": " Range "}) == {
        "type": "Type",
        "theme": "Theme",
        "door": "Door",
        "family": "Range",
        "lead": "Lead",
        "attached": "Attached",
        "companion": "Companion",
    }


def test_check_tag_ids_enforces_shape_count_and_vocabulary() -> None:
    vocabulary = {"a": "A", "b": "B", "c": "C", "d": "D"}
    assert check_tag_ids(["b", "a"], vocabulary, "types") == ["b", "a"]  # authored order
    assert check_tag_ids([], vocabulary, "types") == []
    with pytest.raises(ValueError, match="types must be a list of ids"):
        check_tag_ids("a", vocabulary, "types")
    with pytest.raises(ValueError, match="types must be a list of ids"):
        check_tag_ids([1], vocabulary, "types")
    with pytest.raises(ValueError, match="at most 3 distinct ids"):
        check_tag_ids(["a", "b", "c", "d"], vocabulary, "types")
    with pytest.raises(ValueError, match="at most 3 distinct ids"):
        check_tag_ids(["a", "a"], vocabulary, "types")
    with pytest.raises(ValueError, match="unknown themes id 'z'; the manifest declares: a, b"):
        check_tag_ids(["z"], vocabulary, "themes")


def test_with_no_vocabulary_any_ids_pass_but_the_count_still_holds() -> None:
    assert check_tag_ids(["anything"], {}, "types") == ["anything"]
    with pytest.raises(ValueError, match="at most 3"):
        check_tag_ids(["a", "b", "c", "d"], {}, "types")


# ── read-only projects ───────────────────────────────────────────────────────


def test_read_only_source_guards_the_folder_and_its_aliases(tmp_path: Path) -> None:
    vendored = tmp_path / "vendored"
    (vendored / "sub").mkdir(parents=True)
    writable = tmp_path / "mine"
    writable.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(vendored)
    manifest = KeisakuManifest(
        projects=[
            ProjectEntry(path=vendored, read_only=True),
            ProjectEntry(path=writable),
        ]
    )
    assert manifest.read_only_source(vendored / ".keisaku.json") is manifest.projects[0]
    assert manifest.read_only_source(vendored / "sub" / "x") is manifest.projects[0]
    assert manifest.read_only_source(alias / ".keisaku.json") is manifest.projects[0]
    assert manifest.read_only_source(writable / ".keisaku.json") is None
    with pytest.raises(ValueError, match="vendored is read-only"):
        manifest.require_writable_source(vendored / ".keisaku.json")
    manifest.require_writable_source(writable / ".keisaku.json")


def test_a_final_symlink_into_a_read_only_folder_is_guarded(tmp_path: Path) -> None:
    vendored = tmp_path / "vendored"
    vendored.mkdir()
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / ".keisaku.json").symlink_to(vendored / ".keisaku.json")
    manifest = KeisakuManifest(projects=[ProjectEntry(path=vendored, read_only=True)])
    assert manifest.read_only_source(mine / ".keisaku.json") is manifest.projects[0]


def test_parse_manifest_names_its_origin(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=re.escape(f"manifest invalid: {tmp_path}/x.yaml")):
        parse_manifest("shiny: 1\n", tmp_path / "x.yaml")
