"""Account deletion (#12): the user's files and local rows first, the Supabase login last
(`DELETE /account` calls `delete_local_account_data`, then `auth.delete_supabase_user`).

Local deletion is committed before Supabase is called, so if Supabase fails the user is
left with a login and no data (they can retry), never with data behind a deleted login.
"""

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from ..models import NormalizedProduct, ProductAlias, Receipt, ReceiptItem, ReceiptUpload, Store, User
from .receipt_files import remove_file


def delete_local_account_data(db: Session, user: User) -> None:
    """Delete every row the user owns, commit, then delete their receipt files."""
    user_id = user.id
    file_paths = list(db.scalars(select(ReceiptUpload.file_path).where(ReceiptUpload.user_id == user_id)))
    # Receipts saved before upload ids (#12) may carry a server-side image path.
    file_paths += db.scalars(
        select(Receipt.image_path).where(Receipt.user_id == user_id, Receipt.image_path.is_not(None))
    )

    own_products = select(NormalizedProduct.id).where(NormalizedProduct.user_id == user_id)
    db.execute(delete(ReceiptItem).where(ReceiptItem.user_id == user_id))
    # Another user's rows should never point at this user's products (products are
    # user-owned), but rows from before per-user products might: detach, don't dangle.
    db.execute(
        update(ReceiptItem)
        .where(ReceiptItem.normalized_product_id.in_(own_products))
        .values(normalized_product_id=None)
    )
    db.execute(
        delete(ProductAlias).where(
            or_(ProductAlias.user_id == user_id, ProductAlias.normalized_product_id.in_(own_products))
        )
    )
    db.execute(delete(NormalizedProduct).where(NormalizedProduct.user_id == user_id))
    db.execute(delete(Receipt).where(Receipt.user_id == user_id))
    db.execute(delete(ReceiptUpload).where(ReceiptUpload.user_id == user_id))
    db.execute(delete(Store).where(Store.user_id == user_id))
    db.delete(user)
    db.commit()

    for path in file_paths:
        remove_file(path)
