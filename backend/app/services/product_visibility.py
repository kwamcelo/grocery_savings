"""Which product variants a user may see (#6).

Products and aliases are user-owned; the group catalog is shared. A user sees:

- **own products**: `NormalizedProduct.user_id == user.id`, with the user's own aliases;
- **shared products**: another user's product that has at least one publicly shared
  receipt item (`ReceiptItem.is_public` AND `ReceiptItem.user_id != user.id`). Only the
  product itself (name, group, brand, attributes) is visible - never the owner's aliases,
  which are their private receipt lines.

The two sets are queried separately so it stays obvious which one a row came from.
"""

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, selectinload

from ..models import NormalizedProduct, ProductAlias, ReceiptItem, User
from ..schemas import NormalizedProductRead, ProductAliasRead


def own_products(db: Session, user: User) -> list[NormalizedProduct]:
    return list(
        db.scalars(
            select(NormalizedProduct)
            .options(selectinload(NormalizedProduct.aliases), selectinload(NormalizedProduct.group))
            .where(NormalizedProduct.user_id == user.id)
            .order_by(NormalizedProduct.name.asc(), NormalizedProduct.id.asc())
        )
    )


def _publicly_shared_by_others(user: User):
    return exists().where(
        ReceiptItem.normalized_product_id == NormalizedProduct.id,
        ReceiptItem.is_public.is_(True),
        ReceiptItem.user_id != user.id,
    )


def shared_products(db: Session, user: User) -> list[NormalizedProduct]:
    """Other users' products that appear on at least one of their publicly shared items."""
    return list(
        db.scalars(
            select(NormalizedProduct)
            .options(selectinload(NormalizedProduct.group))
            .where(
                NormalizedProduct.user_id.is_distinct_from(user.id),
                _publicly_shared_by_others(user),
            )
            .order_by(NormalizedProduct.name.asc(), NormalizedProduct.id.asc())
        )
    )


def own_aliases(product: NormalizedProduct, user: User) -> list[ProductAlias]:
    return [alias for alias in product.aliases if alias.user_id == user.id]


def visible_product(db: Session, user: User, product_id: int) -> NormalizedProduct | None:
    """The product if it is the user's own or publicly shared by someone else, else None."""
    product = db.get(NormalizedProduct, product_id)
    if not product:
        return None
    if product.user_id == user.id:
        return product
    shared = db.scalar(
        select(NormalizedProduct.id).where(
            NormalizedProduct.id == product_id,
            _publicly_shared_by_others(user),
        )
    )
    return product if shared is not None else None


def matchable_products(db: Session, user: User) -> list[tuple[NormalizedProduct, list[str]]]:
    """Candidates for upload suggestions / legacy name matching, with the strings each
    may be matched on: own products by name and own aliases, shared ones by name only."""
    candidates = [
        (product, [product.name, *(alias.alias for alias in own_aliases(product, user))])
        for product in own_products(db, user)
    ]
    candidates.extend((product, [product.name]) for product in shared_products(db, user))
    return candidates


def _to_read(product: NormalizedProduct, aliases: list[ProductAlias]) -> NormalizedProductRead:
    return NormalizedProductRead(
        id=product.id,
        user_id=product.user_id,
        name=product.name,
        group_id=product.group_id,
        group_name=product.group_name,
        brand=product.brand,
        attributes=product.attributes,
        category=product.category,
        created_at=product.created_at,
        aliases=[ProductAliasRead.model_validate(alias) for alias in aliases],
    )


def visible_product_list(db: Session, user: User) -> list[NormalizedProductRead]:
    """GET /products: my products (with my aliases), then others' shared ones (no aliases)."""
    mine = [_to_read(product, own_aliases(product, user)) for product in own_products(db, user)]
    shared = [_to_read(product, []) for product in shared_products(db, user)]
    return mine + shared
