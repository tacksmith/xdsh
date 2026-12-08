import hashlib
import io
import json
import tarfile
from collections.abc import Sequence
from pathlib import Path

import pytest

from scripts import prepare_paper_submission as builder
from scripts.prepare_paper_submission import (
    archive_bytes,
    frozen_snapshot,
    prepare,
    read_local,
    safe_name,
    scan_text,
)


def make_snapshot(path: Path, entries: Sequence[tarfile.TarInfo | tuple[str, bytes]]) -> str:
    with tarfile.open(path, "w:gz") as archive:
        for entry in entries:
            if isinstance(entry, tarfile.TarInfo):
                archive.addfile(entry)
            else:
                name, data = entry
                info = tarfile.TarInfo(name)
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_snapshot_keeps_frozen_bytes_but_excludes_mac_metadata(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.tgz"
    entries = [("src/file.py", b"pass\n"), ("src/._file.py", b"\xffmetadata"),
               ("pyproject.toml", b"not-in-recorded-manifest")]
    digest = make_snapshot(path, entries)
    expected = {name: hashlib.sha256(data).hexdigest() for name, data in entries[:2]}
    files, excluded = frozen_snapshot(path, expected, digest)
    assert files == {"src/file.py": b"pass\n"}
    assert set(excluded) == {"src/._file.py", "pyproject.toml"}
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("problem", ["checksum", "missing", "duplicate", "symlink", "path"])
def test_snapshot_rejects_unsafe_or_incomplete_inputs(tmp_path: Path, problem: str) -> None:
    path = tmp_path / "snapshot.tgz"
    entries: list[tarfile.TarInfo | tuple[str, bytes]] = [("src/file.py", b"pass\n")]
    expected = {"src/file.py": hashlib.sha256(b"pass\n").hexdigest()}
    if problem == "duplicate":
        entries *= 2
    elif problem == "symlink":
        link = tarfile.TarInfo("src/link.py")
        link.type = tarfile.SYMTYPE
        link.linkname = "file.py"
        entries.append(link)
    elif problem == "path":
        entries.append(("../escape", b"bad"))
    elif problem == "missing":
        expected["src/absent.py"] = "0" * 64
    digest = make_snapshot(path, entries)
    if problem == "checksum":
        expected["src/file.py"] = "0" * 64
    with pytest.raises(ValueError):
        frozen_snapshot(path, expected, digest)


def test_candidate_archive_is_reproducible_and_has_no_owner_metadata() -> None:
    files = {"z.json": b"{}", "a/file.py": b"pass\n"}
    one = archive_bytes(files)
    assert one == archive_bytes(dict(reversed(list(files.items()))))
    with tarfile.open(fileobj=io.BytesIO(one), mode="r:gz") as archive:
        assert archive.getnames() == sorted(files)
        for member in archive:
            assert member.uid == member.gid == member.mtime == 0
            assert member.uname == member.gname == ""
            assert member.isfile()


@pytest.mark.parametrize("name", ["../escape", "/absolute", "a/../b", "a//b", "a\\b"])
def test_noncanonical_paths_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        safe_name(name)


def test_scan_does_not_echo_credentials() -> None:
    synthetic = str(123456789) + ":" + "A" * 35
    with pytest.raises(ValueError) as error:
        scan_text("config.txt", synthetic.encode())
    assert synthetic not in str(error.value)
    scan_text("example.py", b'key = os.environ["PROVIDER_API_KEY"]')
    scan_text("redaction.py", b"https://***:***@")
    scan_text("preset.py", b"https://example.org/my-token-plan-configuration-docs")
    scan_text("paper.md", b"Each run has new workspace/home/session state.")
    with pytest.raises(ValueError):
        scan_text("private.txt", ("api_key=" + "sk-" + "x" * 35).encode())


def test_local_input_symlinks_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "original").write_text("safe")
    (tmp_path / "link").symlink_to("original")
    with pytest.raises(ValueError, match="symlink"):
        read_local(tmp_path, "link")


def test_builder_never_overwrites_or_writes_outside_artifacts(tmp_path: Path) -> None:
    existing = tmp_path / "artifacts/existing"
    existing.mkdir(parents=True)
    (existing / "keep").write_text("old evidence")
    with pytest.raises(ValueError, match="already exists"):
        prepare(tmp_path, existing)
    assert (existing / "keep").read_text() == "old evidence"
    with pytest.raises(ValueError, match="artifacts directory"):
        prepare(tmp_path, tmp_path / "elsewhere")


def test_preflight_leaves_author_license_and_publication_unapproved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    paper = tmp_path / "docs/launch/paper"
    paper.mkdir(parents=True)
    (paper / "draft.md").write_text(
        "# Title\n\n## Abstract\nSome research.\n\n**Keywords:** agent\n"
    )
    (paper / "draft.tex").write_text("\\documentclass{article}\n")
    monkeypatch.setattr(builder, "collect", lambda root: (
        {"README.md": b"local"}, {"tables": {"runs": 40}, "provenance": {}}
    ))
    output = tmp_path / "artifacts/new"
    report = prepare(tmp_path, output)
    assert report["local_preflight_passed"] is True
    assert report["ready_to_submit"] is False
    assert report["publication_authorized"] is False
    metadata = json.loads((output / "metadata-pending.json").read_text())
    assert metadata["authors"] == []
    assert metadata["license"] is None
    assert metadata["public_release_authorized"] is False
    assert (output / "DO-NOT-UPLOAD.md").is_file()
