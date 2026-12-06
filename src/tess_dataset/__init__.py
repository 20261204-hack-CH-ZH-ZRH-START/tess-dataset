"""Tess curated regulatory & evaluation dataset package."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from tess_dataset.config import Config
from tess_dataset.loader import DatasetBundle, load_dataset_bundle

if TYPE_CHECKING:
    from tess_dataset.validator import ValidationReport, validate_bundle

__version__ = "0.1.0"

__all__ = [
    "Config",
    "DatasetBundle",
    "ValidationReport",
    "__version__",
    "load_dataset_bundle",
    "validate_bundle",
]


def __getattr__(name: str) -> Any:
    if name in {"ValidationReport", "validate_bundle"}:
        from tess_dataset import validator

        return getattr(validator, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
