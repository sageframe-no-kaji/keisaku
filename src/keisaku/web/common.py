"""What the dashboard's screens share: the template environment, the guards
every request passes, the editable surface and its form parsing, and the
manifest the app reads.

The guards. The dashboard shows private text (every project's next step and
holdup) and writes judgments, so it answers only on the names it was started
for. Every request must name a trusted host: the loopback names, and the
`--host` it was started with unless that is a wildcard. A page in another
site that resolves its own name to this machine (DNS rebinding) is refused,
reading or writing. A write must also come from the dashboard's own origin:
a browser's `Origin` header, when sent, must be exactly this origin, and a
`Sec-Fetch-Site` of `cross-site` or `same-site` is refused.
"""

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates

from keisaku.editorial import write_editorial
from keisaku.live import answering_entries
from keisaku.manifest import KeisakuManifest, parse_manifest
from keisaku.models import Availability, Usage, WorkRecord
from keisaku.statefile import state_file_path
from keisaku.status_page import EditHome, PageLevels

# Two template folders: the dashboard's own, then the Projects page's, whose
# header, tokens and fragments every screen shares. The dependency points one
# way: the web package reaches into the page, never the reverse.
TEMPLATES = Jinja2Templates(
    directory=[Path(__file__).parent / "templates", Path(__file__).parent.parent / "templates"]
)

# The fields the dashboard offers controls for. The write path refuses derived
# fields on its own; this list keeps the editable surface intentional.
EDITABLE = {
    "importance",
    "hero",
    "availability",
    "usage",
    "visibility",
    "prominent",
    "types",
    "themes",
    "in_production",
    "door",
    "featured",
}
AVAILABILITY = [a.value for a in Availability]
USAGE = [u.value for u in Usage]

# The names that always reach the dashboard on this machine.
LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})


def editor_hosts(bind_host: str) -> frozenset[str]:
    """The host names the dashboard answers on. Listening on every interface
    adds no name: only the loopback names and an explicitly named host."""
    hosts = set(LOOPBACK)
    configured = bind_host.lower().removesuffix(".")
    if configured not in {"", "*", "0.0.0.0", "::"}:
        hosts.add(configured)
    return frozenset(hosts)


def trusted_authority(authority: str, hosts: frozenset[str]) -> bool:
    """Whether a Host header names one of `hosts` exactly, with an optional
    port and nothing else (brackets around an IPv6 address)."""
    try:
        parsed = urlsplit("//" + authority)
        name, port = parsed.hostname, parsed.port
    except ValueError:
        return False
    if name is None or name.removesuffix(".") not in hosts:
        return False
    expected = f"[{name}]" if ":" in name else name
    if port is not None:
        expected += f":{port}"
    return authority.lower() == expected


async def require_trusted_request(request: Request) -> None:
    """Every request names a trusted host; a write also comes from this
    dashboard's own origin."""
    hosts = request.headers.getlist("host")
    if len(hosts) != 1 or not trusted_authority(hosts[0], request.app.state.editor_hosts):
        raise HTTPException(
            status_code=403,
            detail="Open the dashboard at the address it was started on: 127.0.0.1 and its "
            "port, unless keisaku serve was given another --host.",
        )
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    url = request.url
    default_port = ":443" if url.scheme == "https" else ":80"
    expected = f"{url.scheme}://{url.netloc.removesuffix(default_port)}"
    origins = request.headers.getlist("origin")
    if (origins and origins != [expected]) or request.headers.get("sec-fetch-site") in {
        "cross-site",
        "same-site",
    }:
        raise HTTPException(
            status_code=403, detail="Changes can only be made from the dashboard's own pages."
        )


def edit_home(manifest: KeisakuManifest, record: WorkRecord, root: Path | None = None) -> EditHome:
    """Where a project's judgments are written: its state file, or nowhere
    when the project lies inside a read-only folder. `root` is the project's
    folder when the caller knows it; otherwise it is looked up by id."""
    if root is None:
        homes = answering_entries(manifest, record.id)
        if not homes:
            return "source"
        root = homes[0].root()
    return "read-only" if manifest.read_only_source(state_file_path(root)) else "source"


def parse_value(field: str, raw: str) -> Any:
    """A form's string as the value the record expects. Empty withdraws the
    judgment (absent until judged again); for `in_production` that means
    automatic. A tick posts a value only when ticked: `featured` ticked is
    true and unticked false; `prominent` ticked withdraws the judgment
    (prominent unless said otherwise) and unticked writes false."""
    raw = raw.strip()
    if field == "visibility":
        return raw  # an empty visibility is invalid, not a withdrawal
    if field in ("featured", "prominent"):
        if raw not in ("on", "true", "false", ""):
            raise ValueError(f"{field} expects a tick")
        ticked = raw in ("on", "true")
        if field == "prominent":
            return None if ticked else False
        return ticked
    if raw == "":
        return None
    if field == "importance":
        return int(raw)  # a non-number raises ValueError: a 422, never a silent write
    if field == "in_production":
        return {"true": True, "false": False}.get(raw)
    if field in ("types", "themes"):
        return [part.strip() for part in raw.split(",") if part.strip()]
    return raw  # hero, availability, usage, door: checked by the write path


def short_error(exc: Exception) -> str:
    """One readable sentence from a refusal. pydantic's report runs to
    several lines with a link; a person needs the field and the rule."""
    lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
    head = lines[0] if lines else type(exc).__name__
    for line in lines[1:]:
        if line.startswith(("Input should", "Value error")):
            return f"{head.split(':')[0]}: {line.split(' [type=')[0]}"
    return head


class ManifestHolder:
    """The manifest the dashboard reads, always the file as it is now.

    The families editor, the role controls and stop-tracking write the
    manifest, several requests can be in flight at once, and a person may
    edit it by hand while the dashboard runs. So `current` reads the file's
    bytes on every call and returns the manifest parsed from exactly those
    bytes. The cache is keyed by the content it was parsed from, never by
    the order in which edits finished: an edit that completes after a newer
    one cannot install its older manifest, and a file replaced within one
    tick of the clock is still seen. Nothing hands the holder a manifest;
    the file is the one source.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._parsed: tuple[bytes, KeisakuManifest] | None = None
        self.current()  # a missing or broken manifest fails at startup

    def write_judgment(self, work_id: str, field: str, value: Any) -> None:
        """Write one judgment through the one editorial write path."""
        write_editorial(self.current(), work_id, field, value)

    def current(self) -> KeisakuManifest:
        """The manifest parsed from the file's bytes as they are now. The
        cache is one tuple, replaced whole, so a request running beside
        another never pairs one revision's bytes with another's manifest."""
        if not self.path.exists():
            raise ValueError(f"manifest not found: {self.path}")
        data = self.path.read_bytes()
        cached = self._parsed
        if cached is not None and cached[0] == data:
            return cached[1]
        manifest = parse_manifest(data.decode("utf-8"), self.path)
        self._parsed = (data, manifest)
        return manifest

    def levels(self) -> PageLevels:
        return PageLevels.from_manifest(self.current())
