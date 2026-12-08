"""Verify that the English and Chinese paper drafts move together.

This check is deliberately local and content-bounded.  It does not translate
text or access the network; it catches the high-cost failure mode where the
English manuscript is revised while the Chinese review mirror remains stale.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

_ENGLISH = Path("docs/launch/paper/draft.md")
_CHINESE = Path("docs/launch/paper/draft.zh-CN.md")
_LATEX = Path("docs/launch/paper/draft.tex")
_REVISION = "2026-10-07"
_REQUIRED_PAIRS = (
    ("hidden host oracle", "隐藏宿主 oracle"),
    ("decision-active-ab-20260919", "decision-active-ab-20260919"),
    ("26.314", "26.314"),
    ("6468.9", "6468.9"),
    ("deepseek-harness-sdk==0.1.1rc1", "deepseek-harness-sdk==0.1.1rc1"),
    ("dsh-product-control-20261007", "dsh-product-control-20261007"),
    ("0.940", "0.940"),
    ("1.317", "1.317"),
    ("0.709-1.208", "0.709-1.208"),
    ("dsh-recovery-control-plan-20261007", "dsh-recovery-control-plan-20261007"),
    ("17/18", "17/18"),
    ("0.567", "0.567"),
    ("0.671", "0.671"),
    ("173,230", "173,230"),
)
_ARTIFACTS = (
    (
        Path("docs/research/full-task-ab-20260919-results.json"),
        "fd157b78737828caad971e97c8116ab169ee60a3782c20d86125534311b1399b",
    ),
    (
        Path("docs/research/full-task-ab-20260919-manifest.json"),
        "fa252cf9a29ecb5a567558ea68309b253cfb1e91f23db163f227df8ba209fe9d",
    ),
    (
        Path("scripts/full_task_ab.py"),
        "cadc8585b80cf542137a7b4c677f9aef5dc86cabdeef75954dd0691135b1fe4d",
    ),
)
_REFERENCE_HEADING = re.compile(r"^## (?:References|参考文献)\s*$", re.MULTILINE)
_ADDITIONAL_EVIDENCE = (
    (
        Path("docs/research/dsh-product-control-20261007-results.json"),
        "819ebb20deecc17dc27fcd36d14f985ece27e50bd46e71efcada9f4a18b86f0f",
    ),
    (
        Path("docs/research/dsh-product-control-20261007-summary.json"),
        "bed74c7ada2229d8610d6e75049d7c9f220f31038a48ec1bf3ef0473b60725d2",
    ),
    (
        Path("docs/research/dsh-recovery-control-20261007-results.json"),
        "c780d51ff6eaeb76f5ea37e0e9353241cde91cd436ea4e71b9dbd34e9e429d99",
    ),
    (
        Path("docs/research/dsh-recovery-control-20261007-summary.json"),
        "46102979a6737dfb62affb428fd4842c0304f6c87366c0e9a76adb82510faf5c",
    ),
)


def _reference_parts(text: str) -> tuple[str, str]:
    """Separate either language's body from its reference list."""

    match = _REFERENCE_HEADING.search(text)
    if match is None:
        return text, ""
    return text[:match.start()], text[match.end():]


def _heading_shape(text: str) -> tuple[tuple[int, str], ...]:
    """Return heading levels and numeric section prefixes, ignoring language."""

    shape: list[tuple[int, str]] = []
    for line in text.splitlines():
        match = re.match(r"^(#{2,3})\s+(.+?)\s*$", line)
        if match is None:
            continue
        number = re.match(r"(\d+(?:\.\d+)*)\b", match.group(2))
        shape.append((len(match.group(1)), number.group(1) if number else ""))
    return tuple(shape)


def _reference_count(text: str) -> int:
    """Count numbered references after the reference heading."""

    _, references = _reference_parts(text)
    return len(re.findall(r"^\[(\d+)\]", references, flags=re.MULTILINE))


def _body_citations(text: str) -> set[int]:
    """Return citation numbers used before the reference list."""

    body, _ = _reference_parts(text)
    citations: set[int] = set()
    for bracket in re.findall(r"\[([0-9][0-9,\s\u2013-]*)\]", body):
        for item in bracket.split(","):
            match = re.fullmatch(r"\s*(\d+)\s*(?:[-\u2013]+\s*(\d+))?\s*", item)
            if match is None:
                continue
            start = int(match.group(1))
            end = int(match.group(2) or start)
            citations.update(range(start, end + 1))
    return citations


def verify(root: Path) -> dict[str, object]:
    """Return a machine-readable mirror report without changing any files."""

    english_path = root / _ENGLISH
    chinese_path = root / _CHINESE
    latex_path = root / _LATEX
    errors: list[str] = []
    if not english_path.is_file():
        errors.append(f"missing English draft: {_ENGLISH}")
    if not chinese_path.is_file():
        errors.append(f"missing Chinese draft: {_CHINESE}")
    if not latex_path.is_file():
        errors.append(f"missing LaTeX source: {_LATEX}")
    if errors:
        return {"passed": False, "errors": errors}

    english = english_path.read_text(encoding="utf-8")
    chinese = chinese_path.read_text(encoding="utf-8")
    latex = latex_path.read_text(encoding="utf-8")
    source_digest = hashlib.sha256(english_path.read_bytes()).hexdigest()
    if f"XDSH-TEX-SOURCE-SHA256: {source_digest}" not in latex:
        errors.append("draft.tex is stale or lacks the current Markdown source digest")
    if _heading_shape(english) != _heading_shape(chinese):
        errors.append("English and Chinese heading structures differ")
    english_refs = _reference_count(english)
    chinese_refs = _reference_count(chinese)
    if english_refs != chinese_refs or english_refs != 30:
        errors.append(f"reference counts differ or are not 30: {english_refs}/{chinese_refs}")
    expected_citations = set(range(1, 31))
    for language, text in (("English", english), ("Chinese", chinese)):
        if _body_citations(text) != expected_citations:
            errors.append(f"{language} body must cite references 1 through 30 and no others")
        _, references = _reference_parts(text)
        numbers = [int(n) for n in re.findall(r"^\[(\d+)\]", references, re.MULTILINE)]
        if numbers != list(range(1, 31)):
            errors.append(f"{language} reference list must be numbered 1 through 30 in order")
        revision_line = re.search(
            r"^\*\*(?:Revision status:|修订状态\uff1a)\*\*([^\n]*)", text, re.MULTILINE,
        )
        dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", revision_line[1]) if revision_line else []
        if not dates or dates[0] != _REVISION:
            errors.append(f"{language} revision header must specify {_REVISION}")

    english_compact = re.sub(r"\s+", "", english)
    chinese_compact = re.sub(r"\s+", "", chinese)
    for english_marker, chinese_marker in _REQUIRED_PAIRS:
        if english_marker not in english:
            errors.append(f"English draft is missing marker: {english_marker}")
        if chinese_marker not in chinese:
            errors.append(f"Chinese draft is missing marker: {chinese_marker}")
    artifact_hashes: dict[str, str] = {}
    for relative_path, digest in _ARTIFACTS:
        if digest not in english_compact or digest not in chinese_compact:
            errors.append(f"artifact hash missing from one draft: {digest[:12]}...")
        artifact = root / relative_path
        if not artifact.is_file():
            errors.append(f"missing frozen artifact: {relative_path}")
            continue
        actual_digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        artifact_hashes[str(relative_path)] = actual_digest
        if actual_digest != digest:
            errors.append(f"frozen artifact hash mismatch: {relative_path}")

    additional_hashes: dict[str, str] = {}
    for relative_path, expected in _ADDITIONAL_EVIDENCE:
        artifact = root / relative_path
        if not artifact.is_file():
            errors.append(f"missing additional evidence: {relative_path}")
            continue
        actual_digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
        additional_hashes[str(relative_path)] = actual_digest
        if actual_digest != expected:
            errors.append(f"additional evidence hash mismatch: {relative_path}")

    return {
        "passed": not errors,
        "errors": errors,
        "english_references": english_refs,
        "chinese_references": chinese_refs,
        "english_citations": sorted(_body_citations(english)),
        "chinese_citations": sorted(_body_citations(chinese)),
        "heading_count": len(_heading_shape(english)),
        "revision": _REVISION,
        "latex_source_sha256": source_digest,
        "artifact_sha256": artifact_hashes,
        "additional_evidence_sha256": additional_hashes,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = verify(args.root.resolve())
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    else:
        status = "PASS" if report["passed"] else "FAIL"
        print(
            f"paper mirror {status}: headings={report.get('heading_count', 0)}; "
            f"references={report.get('english_references', 0)}/"
            f"{report.get('chinese_references', 0)}"
        )
        errors = report.get("errors")
        if isinstance(errors, list):
            for error in errors:
                print(f"- {error}")
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
