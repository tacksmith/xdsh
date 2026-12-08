import io
import tarfile
from pathlib import Path

from scripts.dsh_product_ab import digest
from scripts.summarize_dsh_product_control import verify_archive


def archive_at(path: Path, entries: list[tuple[str, bytes]]) -> None:
    with tarfile.open(path, "w:gz") as archive:
        for name, content in entries:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))


def test_archive_check_rejects_missing_changed_or_duplicate_frozen_source(tmp_path: Path) -> None:
    archive = tmp_path / "source.tgz"
    expected = {"src/control.py": digest(b"stable")}
    archive_at(archive, [("src/control.py", b"stable")])
    assert verify_archive(archive, expected)
    archive_at(archive, [("src/other.py", b"stable")])
    assert not verify_archive(archive, expected)
    archive_at(archive, [("src/control.py", b"changed")])
    assert not verify_archive(archive, expected)
    archive_at(archive, [("src/control.py", b"stable"), ("src/control.py", b"stable")])
    assert not verify_archive(archive, expected)
