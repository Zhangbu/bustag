"""Persistence helpers for trained model artifacts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib

from app.core.config import get_settings


def model_directory() -> Path:
    """Directory that stores ``{version}.joblib`` artifacts."""
    return get_settings().data_dir / "models"


def artifact_path(version: str, *, directory: Path | None = None) -> Path:
    return (directory or model_directory()) / f"{version}.joblib"


def save_model(model: Any, version: str, *, directory: Path | None = None) -> Path:
    """Serialize *model* with joblib and return the artifact path."""
    path = artifact_path(version, directory=directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path, compress=3)
    return path


def load_model(path: str | Path) -> Any:
    """Load a serialized model artifact from disk."""
    artifact = Path(path)
    if not artifact.is_file():
        raise FileNotFoundError(f"Model artifact not found: {artifact}")
    return joblib.load(artifact)


def delete_model(path: str | Path | None) -> bool:
    """Delete an artifact if it exists. Returns ``True`` when removed."""
    if not path:
        return False
    artifact = Path(path)
    try:
        artifact.unlink()
        return True
    except FileNotFoundError:
        return False


__all__ = [
    "artifact_path",
    "delete_model",
    "load_model",
    "model_directory",
    "save_model",
]
