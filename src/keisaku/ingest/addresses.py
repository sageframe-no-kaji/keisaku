"""Addresses inside harvested text, and what of them may be kept.

Every harvester that reads a project's own files (the README, the package
manifests, the licence, the description) takes the text through
`without_secret_addresses` before deriving anything from it, the same way
it takes out a state-summary block. So no field derived from that text (a
name, a link and its label, a description, a dependency's name in the stack
and the tags) can carry an address with credentials into a state file,
its recorded defaults, a projection, or a live read.

The rule, for every address written with a scheme (`https://`, `ssh://`,
`git+https://`, ...):

- User information is credentials by definition: everything from the
  scheme's `//` through the last `@` before the first `/`, `?`, `#`, space
  or quote goes, and the host and the rest of the address stay.
- A query (or a bare `?`) or a parameter-shaped fragment (`#token=...`)
  cannot be told apart from a key, so an address carrying one goes
  entirely, as does an address that cannot be read as one. Keeping it
  without the query would publish a different address than the one
  written, which is worse than none.

An address ends at a space, a quote, an angle bracket, a backtick, or a
closing parenthesis or bracket (the end of a Markdown link or label).
Everything else in the text is left exactly as written.
"""

import re
from urllib.parse import urlsplit

# The user information: from a scheme's `//` up to the last `@` before the
# authority ends. Brackets and parentheses do not end it, so a label or a
# link around the address cannot hide an `@`.
_USERINFO = re.compile(r"(?<=://)[^/?#\s<>\"'`]*@")

# A whole address, for the query rule.
_ADDRESS = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"'`)\]]*")


def _kept(match: re.Match[str]) -> str:
    address = match.group(0)
    try:
        parts = urlsplit(address)
    except ValueError:
        return ""
    if "?" in address or "=" in parts.fragment:
        return ""
    return address


def without_secret_addresses(text: str) -> str:
    """`text` with every address's user information removed, and every
    address that carries a query or a parameter-shaped fragment, or cannot
    be read, removed whole. Text with no such address comes back as is."""
    return _ADDRESS.sub(_kept, _USERINFO.sub("", text))
