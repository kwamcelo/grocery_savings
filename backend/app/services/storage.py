import os
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile

from ..db import BASE_DIR


DEFAULT_UPLOAD_DIR = BASE_DIR / "data" / "uploads"
ALLOWED_RECEIPT_SUFFIXES = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".heic",
    ".tif",
    ".tiff",
    ".pdf",
}


def upload_dir() -> Path:
    """Where receipt files are stored. `RECEIPT_UPLOAD_DIR` overrides it (tests use a
    temporary directory)."""
    configured = os.getenv("RECEIPT_UPLOAD_DIR", "").strip()
    return Path(configured) if configured else DEFAULT_UPLOAD_DIR


def save_upload(file: UploadFile, image_bytes: bytes) -> Path:
    directory = upload_dir()
    directory.mkdir(parents=True, exist_ok=True)

    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_RECEIPT_SUFFIXES:
        suffix = ".jpg"

    destination = directory / f"{uuid4().hex}{suffix}"
    destination.write_bytes(image_bytes)
    return destination
