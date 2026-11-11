from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Store(Base):
    """A store branch, owned by the user whose receipts created it.

    Chain + branch: an independent store is a chain of one (`chain` defaults to the name).
    Branch identity is chain + geocoded location: two stores of the same chain within
    ~100 m are the same branch. With no location the store is the chain name only.
    """

    __tablename__ = "stores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    chain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # The address as printed on the receipt.
    location_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # The address geocoding found (from the printed address or a store-name lookup).
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # How the location was found: "address", "name", or None (chain name only).
    location_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    geocoded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    maps_place_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped["User | None"] = relationship("User", back_populates="stores")
    receipts: Mapped[list["Receipt"]] = relationship("Receipt", back_populates="store")
    receipt_items: Mapped[list["ReceiptItem"]] = relationship(
        "ReceiptItem",
        back_populates="store",
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    share_prices_publicly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    stores: Mapped[list[Store]] = relationship("Store", back_populates="user")
    receipts: Mapped[list["Receipt"]] = relationship("Receipt", back_populates="user")
    receipt_items: Mapped[list["ReceiptItem"]] = relationship("ReceiptItem", back_populates="user")


class ProductGroup(Base):
    """Shared catalog entry such as "Ginger" or "Tomato Sauce". Not user-owned: group
    names come from Gemini and carry no private information."""

    __tablename__ = "product_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    # Lower-cased, punctuation-collapsed name; unique so "Ginger" and "ginger" are one group.
    normalized_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    products: Mapped[list["NormalizedProduct"]] = relationship(
        "NormalizedProduct",
        back_populates="group",
    )


class NormalizedProduct(Base):
    """A product variant, owned by one user, in one shared group.

    Variant identity within a user's products is (group, brand, attributes), e.g.
    Ginger / no brand / {"organic": true}.
    """

    __tablename__ = "normalized_products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_groups.id"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), index=True)
    brand: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Variant attributes, e.g. {"organic": true, "size": 355, "size_unit": "ml"}.
    attributes: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    group: Mapped[ProductGroup | None] = relationship("ProductGroup", back_populates="products")
    aliases: Mapped[list["ProductAlias"]] = relationship(
        "ProductAlias",
        back_populates="normalized_product",
        cascade="all, delete-orphan",
    )
    receipt_items: Mapped[list["ReceiptItem"]] = relationship(
        "ReceiptItem",
        back_populates="normalized_product",
    )

    @property
    def group_name(self) -> str | None:
        return self.group.name if self.group else None


class ProductAlias(Base):
    """One user's canonicalised receipt line -> one of their products. Unique per user."""

    __tablename__ = "product_aliases"
    __table_args__ = (UniqueConstraint("user_id", "alias", name="uq_product_aliases_user_alias"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    normalized_product_id: Mapped[int] = mapped_column(
        ForeignKey("normalized_products.id"),
        index=True,
    )
    alias: Mapped[str] = mapped_column(String(255), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    normalized_product: Mapped[NormalizedProduct] = relationship(
        "NormalizedProduct",
        back_populates="aliases",
    )


class ReceiptUpload(Base):
    """A receipt file stored on upload. Clients refer to it by the server-issued `id`.

    Uploads not attached to a saved receipt within 24 hours are deleted (#12).
    """

    __tablename__ = "receipt_uploads"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    file_path: Mapped[str] = mapped_column(String(500))
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    purchased_at: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Deprecated: client-supplied path. Replaced by `upload_id` in #12.
    image_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    upload_id: Mapped[str | None] = mapped_column(
        ForeignKey("receipt_uploads.id"),
        nullable=True,
        index=True,
    )
    raw_text: Mapped[str] = mapped_column(Text, default="")
    share_prices_publicly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    user: Mapped[User | None] = relationship("User", back_populates="receipts")
    store: Mapped[Store] = relationship("Store", back_populates="receipts")
    items: Mapped[list["ReceiptItem"]] = relationship(
        "ReceiptItem",
        back_populates="receipt",
        cascade="all, delete-orphan",
    )

    @property
    def store_name(self) -> str:
        return self.store.name

    @property
    def store_chain(self) -> str | None:
        return self.store.chain


class ReceiptItem(Base):
    __tablename__ = "receipt_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    normalized_product_id: Mapped[int | None] = mapped_column(
        ForeignKey("normalized_products.id"),
        nullable=True,
        index=True,
    )
    raw_item_name: Mapped[str] = mapped_column(String(255), index=True)
    # The line as printed on the receipt; aliases are keyed on it.
    source_line: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Price actually paid for the line (after card / multi-buy discounts).
    price: Mapped[float] = mapped_column(Float)
    # Price before card / multi-buy discounts; equals `price` when there is no deal.
    regular_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Deal text as printed, e.g. "Card 3 for $6.00".
    deal: Mapped[str | None] = mapped_column(String(255), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_price_unit: Mapped[str | None] = mapped_column(String(40), nullable=True)
    purchased_at: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)

    user: Mapped[User | None] = relationship("User", back_populates="receipt_items")
    receipt: Mapped[Receipt] = relationship("Receipt", back_populates="items")
    store: Mapped[Store] = relationship("Store", back_populates="receipt_items")
    normalized_product: Mapped[NormalizedProduct | None] = relationship(
        "NormalizedProduct",
        back_populates="receipt_items",
    )

    @property
    def name(self) -> str:
        if self.normalized_product:
            return self.normalized_product.name
        return self.raw_item_name

    @property
    def normalized_product_name(self) -> str | None:
        return self.normalized_product.name if self.normalized_product else None

    @property
    def product_group_id(self) -> int | None:
        return self.normalized_product.group_id if self.normalized_product else None

    @property
    def group_name(self) -> str | None:
        return self.normalized_product.group_name if self.normalized_product else None

    @property
    def brand(self) -> str | None:
        return self.normalized_product.brand if self.normalized_product else None

    @property
    def attributes(self) -> dict:
        if self.normalized_product and self.normalized_product.attributes:
            return dict(self.normalized_product.attributes)
        return {}
