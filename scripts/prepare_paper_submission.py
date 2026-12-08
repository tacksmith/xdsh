"""Build local-only paper preflight and evidence candidates, never upload them.

Explicit allowlists exclude deployments and traces. Frozen source snapshots are
read without extraction, matched to recorded hashes, and repacked without macOS
resource forks or archive owner metadata. Original evidence is never overwritten.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any

from scripts.reproduce_paper_tables import HISTORICAL, PRODUCT, RECOVERY, reproduce
from scripts.verify_paper_mirrors import verify

PAPER = "docs/launch/paper"
MAX_FILES = 2000
MAX_FILE_BYTES = 4_000_000
MAX_TOTAL_BYTES = 50_000_000
DATA_FILES = (
    *(f"docs/research/{HISTORICAL}-{suffix}.json" for suffix in ("results", "manifest")),
    *(f"docs/research/{stem}-{suffix}.json" for stem in (PRODUCT, RECOVERY)
      for suffix in ("results", "manifest", "summary")),
)
SUPPORT_FILES = (
    "LICENSE", "NOTICE", "scripts/full_task_ab.py", "scripts/summarize_full_task_ab.py",
    "scripts/dsh_product_mechanisms.py", "scripts/summarize_dsh_product_control.py",
    "scripts/summarize_dsh_recovery_control.py", "scripts/reproduce_paper_tables.py",
    "scripts/decision_live_probe.py", "tests/unit/test_reproduce_paper_tables.py",
    "docs/research/decision-active-ab-20260919.md",
    "docs/research/full-task-ab-20260919.md",
    "docs/research/dsh-product-control-20261007.md",
    "docs/research/dsh-recovery-control-20261007.md",
    "docs/research/dsh-product-control-plan-20261007.md",
    "docs/research/dsh-recovery-control-plan-20261007.md",
)
SNAPSHOTS = {
    "native-control": (PRODUCT, "dsh-product-control-20261007-main"),
    "continuation": (RECOVERY, "dsh-recovery-control-20261007-main-v2"),
}
BLOCKERS = (
    "approved author names, order, affiliations and contact details",
    "author-selected manuscript license",
    "final author approval of claims, references and AI-assistance disclosure",
    "explicit authorization of public manuscript and evidence scope",
    "submitting account, any required endorsement and arXiv server preview",
)
_HOME_PATH = re.compile(r"(?<![A-Za-z0-9_/])/(?:Users|home)/[A-Za-z0-9._-]+")
_SECRET_PATTERNS = (
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"(?<![\w/-])(?:sk|key|token)-[A-Za-z0-9._~+/=-]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"https?://(?!\*{3}:\*{3}@)[^\s/@]+:[^\s/@]+@"),
    _HOME_PATH,
    re.compile(r"(?i)(?:api[_-]?key|secret|password)\s*[:=]\s*['\"]?"
               r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"),
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encoded(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)
            + "\n").encode()


def safe_name(name: str) -> str:
    path = PurePosixPath(name)
    if (not name or name != path.as_posix() or path.is_absolute()
            or ".." in path.parts or "\\" in name or "\x00" in name):
        raise ValueError("non-canonical or unsafe package path")
    return name


def read_local(root: Path, name: str) -> bytes:
    """Reject symlinks even if their current target happens to be inside root."""
    path = root
    for part in PurePosixPath(safe_name(name)).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"symlink is not an artifact input: {name}")
    if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"missing or oversized artifact input: {name}")
    content = path.read_bytes()
    if len(content) > MAX_FILE_BYTES:
        raise ValueError(f"oversized artifact input: {name}")
    return content


def scan_text(name: str, data: bytes) -> None:
    """Heuristic fail-closed scan; errors never reveal matched secret values."""
    text = data.decode("utf-8")
    if any(pattern.search(text) for pattern in _SECRET_PATTERNS):
        raise ValueError(f"potential credential or private host path in {name}")


def metadata_file(name: str) -> bool:
    return any(part.startswith("._") or part in {".DS_Store", "__MACOSX"}
               for part in PurePosixPath(name).parts)


def frozen_snapshot(
    archive_path: Path, expected: dict[str, str], expected_archive_sha: str,
) -> tuple[dict[str, bytes], dict[str, str]]:
    """Return approved original file bytes and excluded metadata hashes only."""
    if archive_path.is_symlink() or archive_path.stat().st_size > MAX_TOTAL_BYTES:
        raise ValueError("invalid snapshot archive")
    if sha(archive_path.read_bytes()) != expected_archive_sha:
        raise ValueError("original snapshot checksum mismatch")
    files: dict[str, bytes] = {}
    excluded: dict[str, str] = {}
    seen: set[str] = set()
    found: set[str] = set()
    total = 0
    with tarfile.open(archive_path, "r|gz") as archive:
        for index, member in enumerate(archive):
            if index >= MAX_FILES:
                raise ValueError("snapshot member limit")
            name = safe_name(member.name)
            if name in seen:
                raise ValueError("duplicate snapshot member")
            seen.add(name)
            if member.isdir():
                continue
            if not member.isfile() or member.size > MAX_FILE_BYTES or member.size < 0:
                raise ValueError("snapshot links/special files/oversized entries rejected")
            total += member.size
            if total > MAX_TOTAL_BYTES:
                raise ValueError("snapshot expanded-byte limit")
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError("unreadable snapshot member")
            content = stream.read(MAX_FILE_BYTES + 1)
            if len(content) != member.size:
                raise ValueError("snapshot content length mismatch")
            if name not in expected:
                # The older archive also contains pyproject.toml, which was not
                # part of its recorded source_hashes. Do not present it as frozen.
                excluded[name] = sha(content)
                continue
            if sha(content) != expected[name]:
                raise ValueError(f"evaluated source checksum mismatch: {name}")
            found.add(name)
            if metadata_file(name):
                excluded[name] = sha(content)
            else:
                scan_text(name, content)
                files[name] = content
    if found != set(expected):
        raise ValueError("missing evaluated source members")
    return files, excluded


def archive_bytes(files: dict[str, bytes]) -> bytes:
    """Deterministic tar.gz with no local path, uid, uname or clock metadata."""
    if len(files) > MAX_FILES or sum(map(len, files.values())) > MAX_TOTAL_BYTES:
        raise ValueError("candidate archive limits")
    target = io.BytesIO()
    with gzip.GzipFile(fileobj=target, mode="wb", filename="", mtime=0) as zipped:
        with tarfile.open(fileobj=zipped, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for name, content in sorted(files.items()):
                safe_name(name)
                info = tarfile.TarInfo(name)
                info.size = len(content)
                info.mode = 0o644
                archive.addfile(info, io.BytesIO(content))
    return target.getvalue()


def collect(root: Path) -> tuple[dict[str, bytes], dict[str, Any]]:
    """Assemble a local evidence candidate; do not crawl deployment directories."""
    mirror = verify(root)
    if not mirror["passed"]:
        raise ValueError("paper/evidence mirror validation failed")
    tables = reproduce(root)
    files = {name: read_local(root, name) for name in (*DATA_FILES, *SUPPORT_FILES)}
    report_name = f"docs/research/{HISTORICAL}.md"
    original_report = files[report_name]
    report_text, redactions = _HOME_PATH.subn("[host-home]", original_report.decode())
    files[report_name] = report_text.encode()
    document_redactions = {
        report_name: {
            "original_sha256": sha(original_report),
            "candidate_sha256": sha(files[report_name]),
            "private_home_prefix_replacements": redactions,
            "method": "replace absolute home-directory prefix with [host-home]",
        },
    }
    files["README.md"] = read_local(root, f"{PAPER}/ARTIFACT-README.md")
    provenance = {}
    for label, (stem, folder) in SNAPSHOTS.items():
        manifest = json.loads(files[f"docs/research/{stem}-manifest.json"])
        summary = json.loads(files[f"docs/research/{stem}-summary.json"])
        original_digest = summary["artifact_hashes"]["source-snapshot.tgz"]
        source_files, excluded = frozen_snapshot(
            root / "xdsh-mac/checks" / folder / "source-snapshot.tgz",
            manifest["source_hashes"], original_digest,
        )
        for name, content in source_files.items():
            files[f"evaluated/{label}/{name}"] = content
        provenance[label] = {
            "original_archive_sha256": original_digest,
            "included_files": len(source_files), "excluded_files_sha256": excluded,
            "included_source_bytes_unchanged": True,
            "derivative_not_original_archive": True,
        }
    files["offline-tables.json"] = encoded(tables)
    files["PROVENANCE.json"] = encoded({
        "snapshots": provenance,
        "document_redactions": document_redactions,
        "historical_evaluated_source_tree": "not available; no substitute checkout included",
        "not_included": ["credentials", "Bot state", "raw sessions/events", "provider binaries",
                         "invalidated-batch and pilot traces", "original macOS archive metadata"],
        "private_trace_hashes_in_summaries_are_not_included_payloads": True,
        "original_verification_flags_describe_prior_local_audits_not_this_public_scope": True,
    })
    for name, content in files.items():
        scan_text(name, content)
    file_manifest = {name: sha(value) for name, value in sorted(files.items())}
    files["MANIFEST.json"] = encoded({
        "schema": 1, "status": "local_candidate_not_authorized_for_publication",
        "files_sha256": file_manifest,
        "scan": "allowlist, UTF-8, credential-pattern and private-home-path heuristic",
        "scan_is_not_a_proof_of_absence_of_secrets": True,
    })
    return files, {"mirror": mirror, "provenance": provenance, "tables": tables}


def prepare(root: Path, output: Path) -> dict[str, Any]:
    """Write new local files only, keeping author choices unapproved by default."""
    root = root.resolve()
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("output already exists; choose a new revision directory")
    if not output.resolve().is_relative_to(root / "artifacts"):
        raise ValueError("output must stay inside this repository's artifacts directory")
    for parent in (output, *output.parents):
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError("output path must not use symlinks")
    files, evidence = collect(root)
    manuscript = read_local(root, f"{PAPER}/draft.md").decode()
    abstract = manuscript.split("## Abstract\n", 1)[1].split("**Keywords:**", 1)[0].strip()
    abstract = " ".join(abstract.split())
    if len(abstract) > 1920:
        raise ValueError("abstract exceeds the arXiv metadata character limit")
    title = manuscript.splitlines()[0].removeprefix("# ")
    metadata = {
        "title": title, "abstract": abstract, "abstract_characters": len(abstract),
        "authors": [], "contact_email": None, "license": None,
        "proposed_primary_category": "cs.SE", "proposed_cross_lists": ["cs.AI"],
        "proposed_comments": "Systems experience report; bounded DSH RC2 studies.",
        "categories_approved": False, "author_review_approved": False,
        "public_release_authorized": False, "artifact_url": None,
    }
    latex = read_local(root, f"{PAPER}/draft.tex")
    scan_text("main.tex", latex)
    outputs = {
        "evidence-candidate.tar.gz": archive_bytes(files),
        "manuscript-preflight.tar.gz": archive_bytes({"main.tex": latex}),
        "main.tex": latex,
        "metadata-pending.json": encoded(metadata),
        "offline-tables.json": encoded(evidence["tables"]),
        "DO-NOT-UPLOAD.md": (
            b"# Local submission preflight only\n\n"
            b"Author metadata and publication consent are pending. Do not upload either archive.\n"
            b"The TeX includes the internal revision notice and author placeholder on purpose.\n"
            b"After author decisions, regenerate from the synchronized manuscripts and review\n"
            b"the arXiv server preview. Do not hide the pending decisions in this bundle.\n"
        ),
    }
    report = {
        "local_preflight_passed": True, "ready_to_submit": False,
        "publication_authorized": False, "remaining_author_or_account_decisions": list(BLOCKERS),
        "stable_artifact_url": "pending authorized hosting; not a universal arXiv requirement",
        "candidate_file_count": len(files), "source_provenance": evidence["provenance"],
        "files_sha256": {name: sha(data) for name, data in outputs.items()},
        "compile_and_visual_review": "separate validation record; not performed by this builder",
    }
    outputs["preflight.json"] = encoded(report)
    output.mkdir(parents=True, exist_ok=False)
    for name, data in outputs.items():
        with (output / name).open("xb") as stream:
            stream.write(data)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = prepare(args.root, args.output)
    except (OSError, ValueError, KeyError, UnicodeError, tarfile.TarError) as exc:
        parser.exit(1, f"preflight failed ({type(exc).__name__}): {exc}\n")
    print(encoded(report).decode(), end="")


if __name__ == "__main__":
    main()
