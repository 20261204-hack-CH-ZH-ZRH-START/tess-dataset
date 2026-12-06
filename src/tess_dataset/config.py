"""Centralized environment-driven configuration for tess-dataset."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


def _default_data_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data"


def _parse_port(raw_value: str) -> int:
    port = int(raw_value)
    if not (0 <= port <= 65535):
        raise ValueError(f"TESS_DATASET_PORT must be between 0 and 65535, got {port}")
    return port


@dataclass(frozen=True)
class Config:
    """Validated runtime configuration loaded exclusively from environment variables."""

    service_name: str
    host: str
    port: int
    data_dir: Path
    log_level: str
    cors_allowed_origins: str

    @classmethod
    def from_env(cls) -> Config:
        raw_dir = os.getenv("TESS_DATASET_DATA_DIR", "").strip()
        data_dir = Path(raw_dir).resolve() if raw_dir else _default_data_dir()
        port = _parse_port(os.getenv("TESS_DATASET_PORT", "8085").strip())
        host = os.getenv("TESS_DATASET_HOST", "0.0.0.0").strip() or "0.0.0.0"
        log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO"
        service_name = os.getenv("SERVICE_NAME", "tess-dataset").strip() or "tess-dataset"
        cors_origins = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
        return cls(
            service_name=service_name,
            host=host,
            port=port,
            data_dir=data_dir,
            log_level=log_level,
            cors_allowed_origins=cors_origins,
        )
