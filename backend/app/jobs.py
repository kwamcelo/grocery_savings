"""Maintenance jobs, run on a schedule (e.g. cron) or by hand:

    python -m app.jobs purge-uploads
"""

import argparse

from .db import SessionLocal
from .services.receipt_files import purge_abandoned_uploads

__all__ = ["main", "purge_abandoned_uploads"]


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
