"""Read-only JSON loader for the frozen and curated Tess datasets."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


REQUIRED_DATASET_FILES: dict[str, str] = {
    "frozen_pack_raw": "frozen_pack_raw.json",
    "cantonal_rules": "cantonal_rules_208.json",
    "sources_catalog": "sources_catalog.json",
    "vaccine_clinical_rules": "vaccine_clinical_rules.json",
    "booklets_ground_truth": "booklets_ground_truth.json",
    "eval_golden_cases": "eval_golden_cases.json",
}


@dataclass(frozen=True)
class DatasetBundle:
    """In-memory bundle of all raw and curated regulatory ground-truth datasets."""

    data_dir: Path
    frozen_pack_raw: dict[str, Any]
    cantonal_rules: dict[str, Any]
    sources_catalog: dict[str, Any]
    vaccine_clinical_rules: dict[str, Any]
    booklets_ground_truth: dict[str, Any]
    eval_golden_cases: dict[str, Any]


def _read_json_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FileNotFoundError(f"Required dataset file missing: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Expected top-level JSON object in {path}")
    return payload


def load_dataset_bundle(data_dir: Path) -> DatasetBundle:
    """Load all six JSON files from data_dir into an immutable DatasetBundle."""
    resolved_dir = data_dir.resolve()
    loaded = {
        key: _read_json_file(resolved_dir / filename)
        for key, filename in REQUIRED_DATASET_FILES.items()
    }
    return DatasetBundle(
        data_dir=resolved_dir,
        frozen_pack_raw=loaded["frozen_pack_raw"],
        cantonal_rules=loaded["cantonal_rules"],
        sources_catalog=loaded["sources_catalog"],
        vaccine_clinical_rules=loaded["vaccine_clinical_rules"],
        booklets_ground_truth=loaded["booklets_ground_truth"],
        eval_golden_cases=loaded["eval_golden_cases"],
    )
