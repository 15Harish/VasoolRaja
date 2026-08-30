"""Build raw source snapshots without loading evaluator answer keys."""
from __future__ import annotations

from pathlib import Path

from document_processing.parser import SUPPORTED_SUFFIXES, parse_document
from schemas.verification import SourcePageSnapshot, VerificationSource


EVALUATOR_ONLY_NAMES = {"ground_truth.json"}


def raw_case_paths(case_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in case_dir.rglob("*")
        if (
            path.is_file()
            and path.name.casefold() not in EVALUATOR_ONLY_NAMES
            and path.suffix.lower() in SUPPORTED_SUFFIXES
        )
    )


def source_snapshots(
    paths: list[Path],
    original_name_by_stored_name: dict[str, str] | None = None,
) -> list[VerificationSource]:
    snapshots: list[VerificationSource] = []
    original_name_by_stored_name = original_name_by_stored_name or {}
    for path in paths:
        parsed = parse_document(path)
        if parsed.error:
            continue
        snapshot = VerificationSource(
            document_name=path.name,
            pages=[SourcePageSnapshot(page=page.number, text=page.text) for page in parsed.pages],
        )
        snapshots.append(snapshot)
        original_name = original_name_by_stored_name.get(path.name)
        if original_name and original_name != path.name:
            snapshots.append(snapshot.model_copy(update={"document_name": original_name}))
    return snapshots
