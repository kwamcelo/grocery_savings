"""Purchase dates as printed on receipts (#4).

Gemini returns the date string exactly as printed plus the format it thinks the receipt
uses; this module turns that into a date. Day/month order is the hard part: "06/03/26"
is 3 June on a North American receipt, so when the year comes last and both leading
numbers could be a month, month-first wins regardless of what Gemini guessed.

`needs_confirmation` is the sanity check: a date in the future or older than ~18 months
is probably misread (wrong year, swapped fields) and the upload page asks to confirm it.
"""

import re
from datetime import date, datetime, timedelta


MAX_AGE = timedelta(days=548)  # ~18 months

NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,4})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,4})(?!\d)")
NAMED_MONTH_FORMATS = (
    "%b %d %Y",
    "%B %d %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y %b %d",
    "%b %d %y",
    "%d %b %y",
)

MDY, DMY, YMD = "MDY", "DMY", "YMD"


def parse_printed_date(text: str | None, format_hint: str | None = None, today: date | None = None) -> date | None:
    """The purchase date for `text` as printed (e.g. "06/03/26", "May 27, 2026")."""
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return None

    try:
        return date.fromisoformat(cleaned[:10])
    except ValueError:
        pass

    numeric = NUMERIC_DATE.search(cleaned)
    if numeric:
        return parse_numeric_date(*numeric.groups(), format_hint=format_hint, today=today)
    return parse_named_month_date(cleaned)


def parse_numeric_date(first: str, second: str, third: str, format_hint: str | None, today: date | None) -> date | None:
    if len(first) == 4:
        return make_date(first, second, third)

    candidates = {
        order: parsed
        for order, parsed in (
            (MDY, make_date(third, first, second)),
            (DMY, make_date(third, second, first)),
            (YMD, make_date(first, second, third)),
        )
        if parsed is not None
    }
    if not candidates:
        return None

    hint = order_from_hint(format_hint)
    if hint == DMY and MDY in candidates:
        # Year last and both leading numbers fit a month: North American month-first.
        return candidates[MDY]
    if hint in candidates:
        return candidates[hint]

    plausible = [order for order in (MDY, DMY, YMD) if order in candidates and not needs_confirmation(candidates[order], today)]
    if plausible:
        return candidates[plausible[0]]
    return candidates[next(order for order in (MDY, DMY, YMD) if order in candidates)]


def order_from_hint(format_hint: str | None) -> str | None:
    """Day/month/year order of a format such as MM/DD/YY, YY/MM/DD or DD-MM-YYYY."""
    letters = [char for char in (format_hint or "").upper() if char in "YMD"]
    order = "".join(dict.fromkeys(letters))
    return order if order in (MDY, DMY, YMD) else None


def make_date(year: str, month: str, day: str) -> date | None:
    try:
        year_number = int(year)
        if year_number < 100:
            year_number += 2000
        return date(year_number, int(month), int(day))
    except ValueError:
        return None


def parse_named_month_date(text: str) -> date | None:
    words = re.sub(r"[,.]", " ", text)
    words = " ".join(words.split())
    tokens = words.split(" ")
    # Try every 3-token window, so "Date: May 27, 2026 14:02" works.
    for start in range(len(tokens) - 2):
        window = " ".join(tokens[start : start + 3])
        for pattern in NAMED_MONTH_FORMATS:
            try:
                return datetime.strptime(window, pattern).date()
            except ValueError:
                continue
    return None


def needs_confirmation(purchased_at: date | None, today: date | None = None) -> bool:
    """In the future, or older than ~18 months: probably misread."""
    if purchased_at is None:
        return False
    today = today or date.today()
    return purchased_at > today or today - purchased_at > MAX_AGE
