"""Locate contract evidence in supplied cases without reading answer keys."""
from __future__ import annotations

from pathlib import Path


EVALUATOR_ONLY_NAMES = {"ground_truth.json"}


def contract_paths(case_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in case_dir.rglob("*")
        if path.is_file()
        and path.name.lower() not in EVALUATOR_ONLY_NAMES
        and "contract" in path.name.casefold()
        and path.suffix.lower() in {".pdf", ".txt", ".json"}
    )

