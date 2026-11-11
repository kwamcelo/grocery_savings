"""Maintenance jobs, run on a schedule (e.g. cron) or by hand:

    python -m app.jobs purge-uploads
"""

import argparse
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .db import SessionLocal


ABANDONED_UPLOAD_AGE = timedelta(hours=24)


def purge_abandoned_uploads(db: Session, now: datetime | None = None) -> int:
    """Delete uploads (file and row) that were never attached to a saved receipt and are
    older than 24 hours at `now` (default: the current UTC time). Returns how many were
    deleted. (#12)"""
    raise NotImplementedError("purge_abandoned_uploads is implemented by issue #12")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job", choices=["purge-uploads"])
    args = parser.parse_args(argv)
    if args.job == "purge-uploads":
        with SessionLocal() as db:
            print(f"deleted {purge_abandoned_uploads(db)} abandoned upload(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
