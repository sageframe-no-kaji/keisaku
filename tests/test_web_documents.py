"""The chain pane opens a registered project's documents in their default
application, on this computer, after an explicit click, and never a file
outside the project's process folder and the chain's own documents."""

import re
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from dashboard_kit import BASE, client, project
from keisaku.web import create_app

ORIGIN = {"origin": BASE}


@pytest.fixture
def local(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Path, Path]:
    repo = project(tmp_path, "lantern")
    (repo / "README.md").write_text("A lamp.", encoding="utf-8")
    (repo / "ho-process" / "hos").mkdir()
    (repo / "ho-process" / "hos" / "ho-01-wick.md").write_text("# Wick\n", encoding="utf-8")
    (repo / "docs").mkdir()
    (repo / "docs" / "architecture.md").write_text("# Outside the process folder\n")
    (tmp_path / "secret.md").write_text("# Not a project file\n")
    manifest = tmp_path / "keisaku.yaml"
    manifest.write_text(f"projects:\n  - path: {repo}\n")
    monkeypatch.setattr("keisaku.web.judge.sys.platform", "darwin")
    return (
        TestClient(client(manifest).app, base_url=BASE, client=("127.0.0.1", 44444)),
        repo,
        manifest,
    )


def _links(client: TestClient) -> dict[str, str]:
    page = client.get("/")
    assert page.status_code == 200
    found = re.findall(r'"([^"]+\.md)"\s*:\s*"(/chain-doc/[a-f0-9]+)"', page.text)
    return dict(found)


def test_the_page_offers_the_chains_documents_and_nothing_else(
    local: tuple[TestClient, Path, Path],
) -> None:
    c, repo, _ = local
    links = _links(c)
    assert sorted(links) == [
        "README.md",
        "ho-process/hos/ho-01-wick.md",
        "ho-process/kamae-6-lantern-state-memory.md",
    ]
    assert str(repo) not in c.get("/").text.split('id="verified-links">', 1)[1]


def test_a_click_opens_the_document_and_an_old_link_checks_its_file_again(
    local: tuple[TestClient, Path, Path],
) -> None:
    c, repo, _ = local
    with patch("keisaku.web.judge.run") as launch:
        url = _links(c)["README.md"]
        assert c.get(url).status_code == 405
        launch.assert_not_called()
        assert c.post(url, headers=ORIGIN).status_code == 204
        assert launch.call_args.args[0] == ["/usr/bin/open", str(repo / "README.md")]
        launch.reset_mock()
        (repo / "README.md").unlink()
        assert c.post(url, headers=ORIGIN).status_code == 404
        launch.assert_not_called()


def test_linux_uses_its_own_opener(
    local: tuple[TestClient, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, repo, _ = local
    monkeypatch.setattr("keisaku.web.judge.sys.platform", "linux")
    with patch("keisaku.web.judge.run") as launch:
        assert c.post(_links(c)["README.md"], headers=ORIGIN).status_code == 204
    assert launch.call_args.args[0] == ["/usr/bin/xdg-open", str(repo / "README.md")]


def test_a_platform_without_an_opener_offers_no_links(
    local: tuple[TestClient, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _, _ = local
    monkeypatch.setattr("keisaku.web.judge.sys.platform", "win32")
    assert _links(c) == {}
    assert c.post("/chain-doc/anything", headers=ORIGIN).status_code == 403


def test_the_opener_checks_the_request_and_the_current_registration(
    local: tuple[TestClient, Path, Path],
) -> None:
    c, _, manifest = local
    url = _links(c)["README.md"]
    with patch("keisaku.web.judge.run") as launch:
        assert c.post(url).status_code == 403  # no origin: not from the page
        assert c.post(url, headers={"origin": "null"}).status_code == 403
        assert c.post(url, headers={**ORIGIN, "forwarded": "by=proxy"}).status_code == 403
        assert c.post(url, headers={**ORIGIN, "x-forwarded-for": "10.0.0.1"}).status_code == 403
        assert c.post("/chain-doc/missing", headers=ORIGIN).status_code == 404
        manifest.write_text("projects: []\n")
        assert c.post(url, headers=ORIGIN).status_code == 404
        launch.assert_not_called()


def test_a_failed_opener_reports_a_message(local: tuple[TestClient, Path, Path]) -> None:
    c, _, _ = local
    url = _links(c)["README.md"]
    with patch("keisaku.web.judge.run", side_effect=subprocess.SubprocessError):
        response = c.post(url, headers=ORIGIN)
    assert response.status_code == 503 and "could not open" in response.json()["detail"]


def test_other_machines_cannot_open_a_file_here(local: tuple[TestClient, Path, Path]) -> None:
    _, _, manifest = local
    for host, address in [("127.0.0.1", "192.0.2.1"), ("studio.test", "127.0.0.1")]:
        base = f"http://{host}"
        remote = TestClient(
            create_app(manifest, bind_host=host), base_url=base, client=(address, 1234)
        )
        assert remote.get("/").status_code == 200
        assert not re.findall(r'"/chain-doc/[a-f0-9]{64}"', remote.get("/").text)
        assert remote.post("/chain-doc/absent", headers={"origin": base}).status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        "/chain-doc/../README.md",
        "/chain-doc/..%2F..%2Fsecret.md",
        "/chain-doc/%2e%2e%2fsecret.md",
        "/chain-doc/" + "0" * 64,
        "/chain-doc/README.md",
    ],
)
def test_a_path_is_never_accepted_in_place_of_a_key(
    local: tuple[TestClient, Path, Path], path: str
) -> None:
    c, _, _ = local
    _links(c)
    with patch("keisaku.web.judge.run") as launch:
        response = c.post(path, headers=ORIGIN)
    assert response.status_code in (404, 405)
    launch.assert_not_called()


def test_names_that_climb_out_of_the_process_folder_get_no_link(
    local: tuple[TestClient, Path, Path],
) -> None:
    """A state-summary block naming files outside the process folder (or
    outside the project) gets no link, so the server never holds a key for
    them."""
    c, repo, _ = local
    from test_overlay import write_k6

    write_k6(
        repo,
        next_text="See `docs/architecture.md`, [up](../../secret.md), "
        "`ho-process/../docs/architecture.md`, `../secret.md` and [wick](hos/ho-01-wick.md).",
    )
    links = c.get("/").text.split('id="verified-links">', 1)[1].split("</script>", 1)[0]
    # The names stay plain text; none of them became a link.
    assert "docs/architecture.md" in links
    assert re.search(r'\["[^"]*(?:architecture|secret)[^"]*", "/chain-doc/', links) is None
    assert '["wick", "/chain-doc/' in links
    opened = MagicMock()
    with patch("keisaku.web.judge.run", opened):
        for key in re.findall(r"/chain-doc/([a-f0-9]{64})", links):
            assert c.post(f"/chain-doc/{key}", headers=ORIGIN).status_code == 204
    paths = {Path(call.args[0][1]).relative_to(repo).as_posix() for call in opened.call_args_list}
    assert paths <= {
        "README.md",
        "ho-process/hos/ho-01-wick.md",
        "ho-process/kamae-6-lantern-state-memory.md",
    }
