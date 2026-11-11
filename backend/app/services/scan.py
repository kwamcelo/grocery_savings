"""Scan review (#4): what the upload page shows for an extracted receipt.

Per line:
- the user's own alias for the line wins over Gemini's group (and brands/attributes come
  from the user's variant); a different Gemini group is an `alias_conflict`;
- otherwise Gemini's group is matched to the shared catalog (case, punctuation and simple
  plurals ignored) and takes the catalog's spelling; no close match is a `new_group`;
- Gemini's confidence below LOW_CONFIDENCE is `low_confidence`.
A line with any reason needs review.

Per receipt:
- `purchased_at_needs_review`: the date is in the future or older than ~18 months, or a
  date was printed but couldn't be read;
- `subtotal_mismatch`: items + excluded lines (deposits, fees, redemptions) don't add up
  to the printed subtotal, so some price is probably misread.

Only the current user's aliases are read; the group catalog is shared.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import NormalizedProduct, ProductAlias, ProductGroup
from .parser import ParsedItem, ParsedReceipt
from .receipt_dates import needs_confirmation


LOW_CONFIDENCE = 0.6
GROUP_SIMILARITY = 0.92
SUBTOTAL_TOLERANCE = 0.015

LOW_CONFIDENCE_REASON = "low_confidence"
NEW_GROUP_REASON = "new_group"
ALIAS_CONFLICT_REASON = "alias_conflict"


@dataclass
class ReviewedLine:
    group: str | None
    group_id: int | None
    brand: str | None
    attributes: dict
    review_reasons: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return bool(self.review_reasons)


@dataclass
class ReceiptReview:
    lines: list[ReviewedLine]
    purchased_at_needs_review: bool
    subtotal_mismatch: bool


def review_receipt(db: Session, user_id: str, parsed: ParsedReceipt, today: date | None = None) -> ReceiptReview:
    catalog = GroupCatalog(db)
    return ReceiptReview(
        lines=[review_line(db, user_id, item, catalog) for item in parsed.items],
        purchased_at_needs_review=purchase_date_needs_review(parsed, today),
        subtotal_mismatch=subtotal_mismatch(parsed),
    )


def review_line(db: Session, user_id: str, item: ParsedItem, catalog: "GroupCatalog") -> ReviewedLine:
    reasons = []
    if item.confidence is not None and item.confidence < LOW_CONFIDENCE:
        reasons.append(LOW_CONFIDENCE_REASON)
    if item.price <= 0:
        reasons.append(LOW_CONFIDENCE_REASON)

    aliased = users_variant_for_line(db, user_id, item)
    if aliased is not None and aliased.group is not None:
        if item.group and group_key(item.group) != group_key(aliased.group.name):
            reasons.append(ALIAS_CONFLICT_REASON)
        return ReviewedLine(
            group=aliased.group.name,
            group_id=aliased.group.id,
            brand=aliased.brand,
            attributes=dict(aliased.attributes or {}),
            review_reasons=unique(reasons),
        )

    group = catalog.match(item.group) if item.group else None
    if group is None:
        reasons.append(NEW_GROUP_REASON)
    return ReviewedLine(
        group=group.name if group else item.group,
        group_id=group.id if group else None,
        brand=item.brand,
        attributes=dict(item.attributes or {}),
        review_reasons=unique(reasons),
    )


def users_variant_for_line(db: Session, user_id: str, item: ParsedItem) -> NormalizedProduct | None:
    for text in (item.line, item.name):
        alias = canonical(text or "")
        if not alias:
            continue
        product = db.scalar(
            select(NormalizedProduct)
            .options(selectinload(NormalizedProduct.group))
            .join(ProductAlias, ProductAlias.normalized_product_id == NormalizedProduct.id)
            .where(ProductAlias.user_id == user_id, ProductAlias.alias == alias)
        )
        if product is not None:
            return product
    return None


class GroupCatalog:
    """The shared group catalog, matched by `group_key`, then by close spelling."""

    def __init__(self, db: Session) -> None:
        self.groups = list(db.scalars(select(ProductGroup).order_by(ProductGroup.id)))
        self.by_key: dict[str, ProductGroup] = {}
        for group in self.groups:
            self.by_key.setdefault(group_key(group.name), group)

    def match(self, name: str) -> ProductGroup | None:
        key = group_key(name)
        if not key:
            return None
        if key in self.by_key:
            return self.by_key[key]
        best, best_score = None, 0.0
        for candidate_key, group in self.by_key.items():
            score = SequenceMatcher(None, key, candidate_key).ratio()
            if score > best_score:
                best, best_score = group, score
        return best if best_score >= GROUP_SIMILARITY else None


def canonical(value: str) -> str:
    """Same canonical form as the app's aliases and group names."""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def group_key(name: str) -> str:
    """Case, punctuation and simple plurals ignored: "Tomatoes" == "tomato"."""
    return " ".join(singular(term) for term in canonical(name).split())


def singular(term: str) -> str:
    if len(term) > 4 and term.endswith("ies"):
        return term[:-3] + "y"
    if len(term) > 4 and term.endswith(("oes", "ches", "shes", "sses", "xes")):
        return term[:-2]
    if len(term) > 3 and term.endswith("s") and not term.endswith("ss"):
        return term[:-1]
    return term


def unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def purchase_date_needs_review(parsed: ParsedReceipt, today: date | None = None) -> bool:
    if parsed.purchased_at is None:
        return bool(parsed.purchased_at_text)
    return needs_confirmation(parsed.purchased_at, today)


def subtotal_mismatch(parsed: ParsedReceipt) -> bool:
    if parsed.subtotal is None:
        return False
    total = sum(item.price for item in parsed.items) + sum(line.amount for line in parsed.excluded_lines)
    return abs(total - parsed.subtotal) > SUBTOTAL_TOLERANCE
