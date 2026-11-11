"""Receipt files, referenced by a server-issued upload id (#12).

The client never names a file: `POST /receipts/upload` stores the file and returns the
id of a `ReceiptUpload` row owned by the uploader, and `POST /receipts` resolves that id
back to the row, checking it belongs to the current user and isn't already attached to a
receipt. Uploads never attached within 24 hours are purged by `app.jobs`.
"""

from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Receipt, ReceiptUpload
from .storage import upload_dir


ABANDONED_UPLOAD_AGE = timedelta(hours=24)


def record_upload(
    db: Session,
    user_id: str,
    file_path: Path,
    original_filename: str | None,
    content_type: str | None,
) -> ReceiptUpload:
    """Register a stored file as the user's upload and commit it."""
    upload = ReceiptUpload(
        id=f"upl_{uuid4().hex}",
        user_id=user_id,
        file_path=str(file_path),
        original_filename=original_filename,
        content_type=content_type,
    )
    db.add(upload)
    db.commit()
    return upload


def claim_upload(db: Session, user_id: str, upload_id: str) -> ReceiptUpload:
    """The user's upload with this id, not yet attached to a receipt; otherwise 4xx.

    An unknown id and another user's id get the same answer, so ids can't be probed.
    """
    upload = db.get(ReceiptUpload, upload_id)
    if upload is None or upload.user_id != user_id:
        raise HTTPException(status_code=404, detail="Upload not found. Please upload the receipt again.")
    attached = db.scalar(select(Receipt.id).where(Receipt.upload_id == upload.id).limit(1))
    if attached is not None:
        raise HTTPException(status_code=409, detail="This upload is already saved as a receipt.")
    return upload


def remove_file(path: str | Path | None) -> None:
    """Delete a stored receipt file. Only paths inside the upload directory are touched."""
    if not path:
        return
    try:
        resolved = Path(path).resolve()
        if not resolved.is_relative_to(upload_dir().resolve()):
            return
        resolved.unlink(missing_ok=True)
    except OSError:
        pass


def purge_abandoned_uploads(db: Session, now: datetime | None = None) -> int:
    """Delete uploads (row and file) never attached to a receipt and older than 24 hours
    at `now` (naive UTC; default: the current time). Returns how many were deleted."""
    cutoff = (now or datetime.utcnow()) - ABANDONED_UPLOAD_AGE
    attached = select(Receipt.upload_id).where(Receipt.upload_id.is_not(None))
    abandoned = db.scalars(
        select(ReceiptUpload).where(
            ReceiptUpload.created_at < cutoff,
            ReceiptUpload.id.not_in(attached),
        )
    ).all()
    paths = [upload.file_path for upload in abandoned]
    for upload in abandoned:
        db.delete(upload)
    db.commit()
    for path in paths:
        remove_file(path)
    return len(abandoned)
