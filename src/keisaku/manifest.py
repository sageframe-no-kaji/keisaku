"""The manifest: `keisaku.yaml`, the one file a person keeps by hand.

Which folders are projects is a judgment no artifact carries, so it lives
here, as explicit paths and never a directory scan. Beside the projects sit
the optional tag levels (types, themes, doors, families) and the `labels`
that rename them for display. An empty manifest is valid and gives a working
dashboard.

Paths are plain. `~` expands, and a relative path resolves against the
manifest's own folder. For a second machine reading a synced copy,
`KEISAKU_ROOT_MAP=<from>=<to>` rewrites a leading path prefix. The
environment is read at call time, so a process can be pointed elsewhere
without a reload.
"""

import os
import re
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, PrivateAttr, ValidationError, model_validator

from keisaku.ingest.repo import kebab
from keisaku.models import ROLES, Role

# The manifest format version.
MANIFEST_VERSION = 1

# The manifest's filename, wherever it lives.
MANIFEST_FILENAME = "keisaku.yaml"

# The environment variable that names a manifest when `--manifest` does not.
MANIFEST_ENV = "KEISAKU_MANIFEST"

# The per-user fallback location, under the home folder.
USER_MANIFEST = Path(".config") / "keisaku" / MANIFEST_FILENAME

# The folder, beside the manifest, that the projections are written to.
PROJECTIONS_DIRNAME = "aggregate"

# The prefix rewrite for a synced copy: `<from>=<to>`.
ROOT_MAP_ENV = "KEISAKU_ROOT_MAP"

# Most entries a type or theme list may hold.
MAX_TAGS = 3

# A manifest id (a family's, a door's, a vocabulary entry's, a companion's
# target) is kebab-case: lowercase letters and digits in hyphen-joined runs.
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# A companion's target names a family with this prefix.
FAMILY_TARGET = "family:"

# The words `labels:` may replace, keyed by the job they name, with the word
# shown when the manifest gives none. These keys are fixed: the dashboard
# reads exactly these, and the feed carries the block for a reader site.
LABEL_DEFAULTS: dict[str, str] = {
    "type": "Type",
    "theme": "Theme",
    "door": "Door",
    "family": "Family",
    "lead": "Lead",
    "attached": "Attached",
    "companion": "Companion",
}
LABEL_KEYS = tuple(LABEL_DEFAULTS)


def label_words(labels: dict[str, str]) -> dict[str, str]:
    """Every label key with the word to show: the manifest's word where it
    gives one, the default otherwise."""
    return {key: labels.get(key, default).strip() for key, default in LABEL_DEFAULTS.items()}


# ── Locating the manifest and resolving its paths ───────────────────────────


def locate_manifest(
    explicit: Path | None = None, *, cwd: Path | None = None, home: Path | None = None
) -> Path | None:
    """The manifest to use: `explicit` (the `--manifest` option), then
    `KEISAKU_MANIFEST`, then `./keisaku.yaml`, then
    `~/.config/keisaku/keisaku.yaml`.

    A path named explicitly or by the environment is returned as named, even
    when no file is there, so loading it reports the missing file by name.
    The two default locations are returned only when a file exists. None
    means no manifest was named and none was found.
    """
    if explicit is not None:
        return explicit.expanduser()
    named = os.environ.get(MANIFEST_ENV)
    if named:
        return Path(named).expanduser()
    for candidate in (
        (cwd or Path.cwd()) / MANIFEST_FILENAME,
        (home or Path.home()) / USER_MANIFEST,
    ):
        if candidate.is_file():
            return candidate
    return None


def no_manifest_message(*, cwd: Path | None = None, home: Path | None = None) -> str:
    """What to tell a person when `locate_manifest` found nothing: the four
    places it looked, in order, and how to make a manifest."""
    here = cwd or Path.cwd()
    return (
        "no manifest found. keisaku looked in four places, in this order:\n"
        "  1. the --manifest option (not given)\n"
        f"  2. the {MANIFEST_ENV} environment variable (not set)\n"
        f"  3. {here / MANIFEST_FILENAME}\n"
        f"  4. {(home or Path.home()) / USER_MANIFEST}\n"
        "Run `keisaku init` to write a starter manifest in this folder, or "
        "`keisaku init ~/.config/keisaku` to keep one that every folder finds."
    )


def projections_dir(manifest_path: Path) -> Path:
    """Where the projections are written: `aggregate/` beside the manifest."""
    return manifest_path.parent / PROJECTIONS_DIRNAME


def _root_map() -> tuple[Path, Path] | None:
    """The `KEISAKU_ROOT_MAP` rewrite, or None when unset or empty. A value
    that is not `<from>=<to>` is a configuration error."""
    value = os.environ.get(ROOT_MAP_ENV)
    if not value:
        return None
    source, sep, target = value.partition("=")
    if not sep or not source.strip() or not target.strip():
        raise ValueError(f"{ROOT_MAP_ENV} must be <from>=<to>, got {value!r}")
    return Path(source.strip()), Path(target.strip())


def _rewrite(path: Path, source: Path, target: Path) -> Path | None:
    prefix = source.parts
    if path.parts[: len(prefix)] == prefix:
        return target.expanduser().joinpath(*path.parts[len(prefix) :])
    return None


def resolve_path(path: Path, base: Path | None = None) -> Path:
    """A manifest path made concrete.

    `~` expands, and a relative path joins `base` (the manifest's folder).
    When `KEISAKU_ROOT_MAP` is set, a path that begins with its `<from>`
    prefix has that prefix replaced by `<to>`. The prefix is compared first
    with the path as written (so `~/code=/mnt/code` matches `~/code/x`), then
    with the path made absolute (so `/home/a/code=/mnt/code` matches it too).
    """
    rewrite = _root_map()
    if rewrite is not None:
        mapped = _rewrite(path, *rewrite)
        if mapped is not None:
            return mapped
    concrete = path.expanduser()
    if not concrete.is_absolute() and base is not None:
        concrete = base / concrete
    if rewrite is not None:
        source, target = rewrite
        mapped = _rewrite(concrete, source.expanduser(), target)
        if mapped is not None:
            return mapped
    return concrete


# ── The entries ─────────────────────────────────────────────────────────────


def folder_id(root: Path) -> str:
    """The id a derivation gives a project from its folder: the folder's
    name in kebab-case, the path resolved first (so `.` and a link name the
    folder itself), or the name as it is when nothing of it survives."""
    return kebab(root.resolve().name) or root.name


# What `root_problem` says of a folder that is not there at all.
MISSING = "missing"


def root_problem(root: Path) -> str | None:
    """Why a project's folder cannot be read, or None when it can: `MISSING`
    when nothing is there (a dangling link included), "not a folder" when a
    file stands in its place, else the reason it cannot be listed or entered
    (no permission). A project is read only through a folder that can be."""
    try:
        if not root.exists():
            return MISSING
        if not root.is_dir():
            return "not a folder"
        with os.scandir(root):
            pass
    except OSError as exc:
        return exc.strerror or type(exc).__name__
    if not os.access(root, os.R_OK | os.X_OK):
        return "permission denied"
    return None


class ProjectEntry(BaseModel):
    """One project keisaku reads.

    `id` names the project when it should differ from the one derived from
    its folder. `contract_path` (relative to the project root) says where the
    state-summary block lives when it is not in the project's Kamae 6.

    `companion_of` and `role` make the project a companion: a site that
    sells, demos, or explains another project (`<id>`) or a family
    (`family:<family-id>`). The manifest is the one home of the relation, and
    the two keys come together or not at all. `companion_url` names the link
    the companion puts on its parent when its own record does not say.

    `read_only` means keisaku never writes into the project's folder: its
    record is derived fresh at every read and carries no judgments.
    """

    model_config = ConfigDict(extra="forbid")

    path: Path
    id: str | None = None
    contract_path: Path | None = None
    companion_of: str | None = None
    role: Role | None = None
    companion_url: str | None = None
    read_only: bool = False

    # The manifest's folder, against which a relative `path` resolves. Set
    # when the manifest is loaded from a file; None resolves against the
    # process's working folder.
    _base: Path | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _companion_is_whole(self) -> "ProjectEntry":
        if self.companion_url is not None:
            url = urlsplit(self.companion_url)
            if (
                not self.companion_of
                or url.scheme not in {"http", "https"}
                or not url.hostname
                or url.username is not None
                or url.password is not None
                or any(c.isspace() or ord(c) < 32 for c in self.companion_url)
            ):
                raise ValueError("companion_url needs a companion and an absolute HTTP(S) URL")
        if self.role is not None and self.companion_of is None:
            raise ValueError(
                f"project {self.path}: role needs companion_of — a role types a companion's "
                "link to its parent"
            )
        if self.companion_of is None:
            return self
        if self.role is None:
            raise ValueError(f"project {self.path}: companion_of needs a role ({', '.join(ROLES)})")
        if not KEBAB.match(self.companion_of.removeprefix(FAMILY_TARGET)):
            raise ValueError(
                f"project {self.path}: companion_of must be a project id or "
                f"{FAMILY_TARGET}<family-id>"
            )
        return self

    def registered_id(self) -> str:
        """The project's id as registered: the declared `id`, else its
        folder's (`folder_id`). This is the id a fresh derivation gives the
        project's record, which seats the declared id, so a project with no
        readable record answers to the id it will carry once refreshed."""
        return self.id or folder_id(self.root())

    def companion_family(self) -> str | None:
        """The family a companion belongs to, when its target is one."""
        target = self.companion_of
        if target is None or not target.startswith(FAMILY_TARGET):
            return None
        return target.removeprefix(FAMILY_TARGET)

    def root(self) -> Path:
        """The project's folder made concrete (`resolve_path`): the path the
        harvesters walk."""
        return resolve_path(self.path, self._base)

    def root_problem(self) -> str | None:
        """Why this project's folder cannot be read, or None (`root_problem`)."""
        return root_problem(self.root())


FamilyRole = Literal["lead", "member", "attached"]


class FamilyEntry(BaseModel):
    """One family: a named set of projects that belong together.

    `members` are the family's projects. `lead`, when named, is one of them.
    `attached` are projects that hang on the lead rather than standing beside
    it, so they need one. A project is in one family at most. `closeness` is a
    free label for how tightly the family is bound.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    closeness: str | None = None
    lead: str | None = None
    members: list[str] = []
    attached: list[str] = []

    @model_validator(mode="after")
    def _structurally_sound(self) -> "FamilyEntry":
        if self.lead is not None and self.lead not in self.members:
            raise ValueError(f"family {self.id}: lead {self.lead!r} is not a member")
        if self.attached and self.lead is None:
            raise ValueError(f"family {self.id}: attached projects need a lead to attach to")
        return self

    def all_members(self) -> list[str]:
        """Every project id in the family: members, then attached."""
        return [*self.members, *self.attached]

    def role_of(self, project_id: str) -> FamilyRole | None:
        """The project's role in this family, or None when it is not in it."""
        if project_id == self.lead:
            return "lead"
        if project_id in self.members:
            return "member"
        if project_id in self.attached:
            return "attached"
        return None


class DoorEntry(BaseModel):
    """One door: a top-level section, ordered by `number`, named, and
    optionally introduced."""

    model_config = ConfigDict(extra="forbid")

    id: str
    number: int
    name: str
    intro: str | None = None


class ThemeEntry(BaseModel):
    """One theme: what a project is about."""

    model_config = ConfigDict(extra="forbid")

    label: str
    description: str | None = None


def check_tag_ids(values: object, vocabulary: dict[str, Any], axis: str) -> list[str]:
    """Validate a type or theme list: a list of at most three distinct ids,
    each in `vocabulary` when the manifest declares one. With no vocabulary
    declared, any ids are accepted. Returns the list in its authored order.
    """
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError(f"{axis} must be a list of ids")
    if len(values) > MAX_TAGS or len(set(values)) != len(values):
        raise ValueError(f"{axis} accepts at most {MAX_TAGS} distinct ids")
    if vocabulary:
        for value in values:
            if value not in vocabulary:
                raise ValueError(
                    f"unknown {axis} id {value!r}; the manifest declares: {', '.join(vocabulary)}"
                )
    return values


# ── The manifest ────────────────────────────────────────────────────────────


class KeisakuManifest(BaseModel):
    """The manifest: the projects, and the optional tag levels.

    `types` maps an id to its label; `themes` maps an id to a label and a
    description; `doors` and `families` are ordered lists; `labels` maps one
    of `LABEL_KEYS` to the word to show for it.
    """

    model_config = ConfigDict(extra="forbid")

    version: int = MANIFEST_VERSION
    projects: list[ProjectEntry] = []
    labels: dict[str, str] = {}
    families: list[FamilyEntry] = []
    doors: list[DoorEntry] = []
    types: dict[str, str] = {}
    themes: dict[str, ThemeEntry] = {}

    @model_validator(mode="after")
    def _vocabularies_are_sound(self) -> "KeisakuManifest":
        for axis, labels in (
            ("type", self.types),
            ("theme", {k: v.label for k, v in self.themes.items()}),
        ):
            for key, label in labels.items():
                if not KEBAB.fullmatch(key):
                    raise ValueError(f"{axis} {key!r}: id must be kebab-case")
                if not label.strip():
                    raise ValueError(f"{axis} {key}: label must not be blank")
        for key, word in self.labels.items():
            if key not in LABEL_DEFAULTS:
                raise ValueError(
                    f"labels: {key!r} is not a label keisaku shows; the keys are "
                    f"{', '.join(LABEL_KEYS)}"
                )
            if not word.strip():
                raise ValueError(f"label for {key!r} must not be blank")
        return self

    @model_validator(mode="after")
    def _one_family_per_project(self) -> "KeisakuManifest":
        # A family's id names one declaration: the feed finds a family's
        # name and closeness by id, so a second declaration of the id would
        # publish its metadata on the strength of the first one's members.
        ids: set[str] = set()
        for family in self.families:
            if family.id in ids:
                raise ValueError(f"family {family.id}: id is declared twice")
            ids.add(family.id)
        seen: dict[str, str] = {}
        for family in self.families:
            for member in family.all_members():
                if member in seen:
                    raise ValueError(
                        f"project {member!r} is in two families: {seen[member]} and {family.id}"
                    )
                seen[member] = family.id
        return self

    @model_validator(mode="after")
    def _companions_name_declared_families(self) -> "KeisakuManifest":
        # A project-id target cannot be checked here: project ids derive from
        # the records, so the aggregate checks it.
        declared = {family.id for family in self.families}
        for entry in self.projects:
            family = entry.companion_family()
            if family is not None and family not in declared:
                raise ValueError(
                    f"project {entry.path}: companion_of names family {family}, "
                    "which the manifest does not declare"
                )
        return self

    @model_validator(mode="after")
    def _doors_are_sound(self) -> "KeisakuManifest":
        ids: set[str] = set()
        numbers: dict[int, str] = {}
        for door in self.doors:
            if not KEBAB.match(door.id):
                raise ValueError(f"door {door.id}: id must be kebab-case")
            if door.id in ids:
                raise ValueError(f"door {door.id}: id is declared twice")
            if door.number in numbers:
                raise ValueError(
                    f"door {door.id}: number {door.number} is also {numbers[door.number]}'s"
                )
            ids.add(door.id)
            numbers[door.number] = door.id
        return self

    # The file this manifest was read from, when it was read from one, so a
    # writer that must judge an id against the manifest as it stands on
    # disk can read it again under its lock.
    _origin: Path | None = PrivateAttr(default=None)

    def origin(self) -> Path | None:
        """The file this manifest was read from, or None for one built in
        memory."""
        return self._origin

    def set_base(self, base: Path) -> None:
        """Resolve every relative project path against `base` from now on."""
        for entry in self.projects:
            entry._base = base

    def door_ids(self) -> list[str]:
        """The declared door ids, in manifest order."""
        return [door.id for door in self.doors]

    def read_only_source(self, path: Path) -> ProjectEntry | None:
        """The read-only project whose folder contains `path`, or None.

        Compared resolved, and also with only the parent resolved, because
        an atomic writer replaces the directory entry itself, a final symlink
        included.
        """
        target = path.resolve()
        entry_path = path.parent.resolve() / path.name
        for entry in self.projects:
            if not entry.read_only:
                continue
            root = entry.root().resolve()
            if target.is_relative_to(root) or entry_path.is_relative_to(root):
                return entry
        return None

    def require_writable_source(self, path: Path) -> None:
        """Refuse a write into a read-only project's folder, whichever project
        or face asked for it."""
        protected = self.read_only_source(path)
        if protected is not None:
            raise ValueError(
                f"{protected.registered_id()} is read-only: keisaku never writes into its folder"
            )


class _UniqueKeyLoader(yaml.SafeLoader):
    """The safe loader, refusing a mapping that names a key twice: PyYAML
    would keep the last silently, while the manifest editor's round-trip
    reader refuses it, so the two would read different manifests."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        seen: set[Any] = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue  # `<<` brings keys an explicit one may override
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise yaml.constructor.ConstructorError(
                    None, None, f"the key {key!r} appears twice in one mapping", key_node.start_mark
                )
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def parse_manifest(text: str, origin: Path) -> KeisakuManifest:
    """Parse and validate manifest text. `origin` is the file it came from:
    errors name it, and relative project paths resolve against its folder.
    Raises ValueError on unparseable YAML or an entry that fails validation.
    """
    try:
        raw = yaml.load(text, Loader=_UniqueKeyLoader)  # a SafeLoader subclass
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        raise ValueError(f"manifest is not valid YAML: {origin} ({exc})") from exc
    if raw is None:
        raw = {}
    try:
        manifest = KeisakuManifest.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"manifest invalid: {origin}\n{exc}") from exc
    manifest.set_base(origin.expanduser().absolute().parent)
    manifest._origin = origin.expanduser().absolute()
    return manifest


def load_manifest(path: Path) -> KeisakuManifest:
    """Load and validate a manifest file. Raises ValueError naming the file
    when it is missing, is not valid YAML, or fails validation: a broken
    manifest is a configuration error, not a source to degrade around.
    """
    if not path.exists():
        raise ValueError(f"manifest not found: {path}")
    return parse_manifest(path.read_text(encoding="utf-8"), path)
