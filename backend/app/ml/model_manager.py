"""Model artifact persistence and metadata helpers."""

from pathlib import Path

import joblib


def save_model(model, target_path: str):
    path = Path(target_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, path)
    return str(path)
