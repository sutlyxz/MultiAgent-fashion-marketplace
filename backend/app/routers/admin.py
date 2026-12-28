"""Admin Dashboard API endpoints protected by ``require_admin``.

All routes under ``/api/admin`` require a valid JWT belonging to a user whose
current database ``role`` is ``"admin"``.

Delete strategy:
- ``DELETE /api/admin/products/{product_id}`` defaults to soft-deactivate
  (``is_active = False``) to preserve historical orders. Passing
  ``?hard=true`` permanently deletes the product only when unreferenced by
  ``order_items`` or ``checkout_sessions`` (otherwise returns ``409 Conflict``).
- ``DELETE /api/admin/users/{user_id}`` prevents self-deletion (``400``) and
  checks foreign-key references across orders, products, checkout sessions,
  claims, support tickets, shipments, and CRM tags — returning ``409 Conflict``
  if any referenced records exist.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.auth import ALLOWED_ROLES, hash_password, require_admin
from app.db_connection import get_db
from app.models import (
    CRMTag,
    CheckoutSession,
    Claim,
    Order,
    OrderItem,
    Product,
    Shipment,
    SupportTicket,
    User,
    UserCRMTag,
)
from app.routers.orders import _format_order
from app.routers.products import _format_product
from app.schemas import (
    AdminOrderResponse,
    AdminOrderStatusUpdateRequest,
    AdminProductCreateRequest,
    AdminProductUpdateRequest,
    AdminStatsResponse,
    AdminUserCreateRequest,
    AdminUserRoleUpdateRequest,
    AdminUserUpdateRequest,
    ProductResponse,
    UserResponse,
)

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)],
)

ALLOWED_ORDER_STATUSES: Set[str] = {
    "PENDING_PAYMENT",
    "PAID",
    "MANUAL_RESOLUTION_REQUIRED",
    "CANCELLED",
}

ALLOWED_ORDER_TRANSITIONS: Dict[str, Set[str]] = {
    "PENDING_PAYMENT": {"PAID", "MANUAL_RESOLUTION_REQUIRED", "CANCELLED"},
    "MANUAL_RESOLUTION_REQUIRED": {"PAID", "CANCELLED"},
    "PAID": set(),
    "CANCELLED": set(),
}


def _order_load_options():
    return (
        selectinload(Order.user),
        selectinload(Order.items)
        .selectinload(OrderItem.product)
        .selectinload(Product.seller),
        selectinload(Order.payments),
        selectinload(Order.shipments),
    )


def _format_admin_order(order: Order) -> Dict[str, Any]:
    base = _format_order(order)
    buyer = getattr(order, "user", None)
    base["buyer_name"] = getattr(buyer, "name", None) if buyer else None
    base["buyer_email"] = getattr(buyer, "email", None) if buyer else None

    enriched_items: List[Dict[str, Any]] = []
    for item in order.items or []:
        product = getattr(item, "product", None)
        seller = getattr(product, "seller", None) if product else None
        enriched_items.append(
            {
                "id": item.id,
                "product_id": item.product_id,
                "stock_id": item.stock_id,
                "variant_key": item.variant_key,
                "quantity": item.quantity,
                "unit_price": float(Decimal(str(item.unit_price))),
                "product_name": getattr(product, "name", None) if product else None,
                "seller_id": getattr(product, "seller_id", None) if product else None,
                "seller_store_name": (
                    (getattr(seller, "store_name", None) or getattr(seller, "name", None))
                    if seller
                    else None
                ),
                "seller_email": getattr(seller, "email", None) if seller else None,
            }
        )
    base["items"] = enriched_items
    return base


def _validate_seller(db: Session, seller_id: str) -> User:
    seller = db.get(User, seller_id)
    if not seller or seller.role != "seller":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="seller_id must reference an existing user with role 'seller'",
        )
    return seller


def _check_store_name_unique(db: Session, store_name: str, exclude_user_id: Optional[str] = None) -> None:
    stmt = select(User.id).where(func.lower(User.store_name) == store_name.lower())
    if exclude_user_id:
        stmt = stmt.where(User.id != exclude_user_id)
    if db.scalar(stmt):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Store name already taken",
        )


# ---------------------------------------------------------------------------
# 1. Dashboard Overview
# ---------------------------------------------------------------------------


@router.get("/stats", response_model=AdminStatsResponse)
def get_admin_stats(
    low_stock_threshold: int = Query(5, ge=0),
    db: Session = Depends(get_db),
):
    """Return summary KPIs for the admin dashboard."""
    revenue_raw = db.scalar(
        select(func.coalesce(func.sum(Order.total_amount), 0)).where(
            Order.status == "PAID"
        )
    )
    total_revenue = float(Decimal(str(revenue_raw or 0)))

    order_rows = db.execute(
        select(Order.status, func.count(Order.id)).group_by(Order.status)
    ).all()
    orders_by_status: Dict[str, int] = {row[0]: int(row[1]) for row in order_rows}
    total_orders = sum(orders_by_status.values())

    user_rows = db.execute(
        select(User.role, func.count(User.id)).group_by(User.role)
    ).all()
    users_by_role: Dict[str, int] = {row[0]: int(row[1]) for row in user_rows}
    total_users = sum(users_by_role.values())

    low_stock_count = int(
        db.scalar(
            select(func.count(Product.id)).where(
                Product.stock_quantity <= low_stock_threshold
            )
        )
        or 0
    )

    return AdminStatsResponse(
        total_revenue=total_revenue,
        total_orders=total_orders,
        orders_by_status=orders_by_status,
        total_users=total_users,
        users_by_role=users_by_role,
        low_stock_product_count=low_stock_count,
        low_stock_threshold=low_stock_threshold,
    )


# ---------------------------------------------------------------------------
# 2. Products & Inventory Management (Full CRUD)
# ---------------------------------------------------------------------------


@router.get("/products", response_model=List[ProductResponse])
def list_admin_products(
    search: Optional[str] = Query(None, description="Search by product name or description"),
    is_active: Optional[bool] = Query(None, description="Filter by active/visibility status"),
    low_stock_only: bool = Query(False, description="Only return products at or below threshold"),
    low_stock_threshold: int = Query(5, ge=0),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List all products across all sellers (including inactive products)."""
    stmt = (
        select(Product)
        .options(selectinload(Product.stocks), selectinload(Product.seller))
        .order_by(Product.name.asc(), Product.id.asc())
    )

    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Product.name).like(pattern),
                func.lower(Product.description).like(pattern),
            )
        )

    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)

    if low_stock_only:
        stmt = stmt.where(Product.stock_quantity <= low_stock_threshold)

    products = db.scalars(stmt.offset(offset).limit(limit)).all()
    return [_format_product(p, db) for p in products]


@router.post("/products", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
def create_admin_product(
    payload: AdminProductCreateRequest,
    db: Session = Depends(get_db),
):
    """Create a new product assigned to a valid seller."""
    seller = _validate_seller(db, payload.seller_id)

    product = Product(
        id=str(uuid.uuid4()),
        name=payload.name.strip(),
        description=payload.description.strip(),
        category=payload.category.strip(),
        price=Decimal(str(payload.price)),
        stock_quantity=payload.stock_quantity,
        seller_id=seller.id,
        image_url=payload.image_url.strip() if payload.image_url and payload.image_url.strip() else None,
        color=payload.color.strip() if payload.color and payload.color.strip() else None,
        is_active=payload.is_active,
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    product.seller = seller
    return _format_product(product, db)


@router.patch("/products/{product_id}", response_model=ProductResponse)
def update_admin_product(
    product_id: str,
    payload: AdminProductUpdateRequest,
    db: Session = Depends(get_db),
):
    """Update product fields including name, description, category, price, stock, image, color, status, and seller."""
    stmt = (
        select(Product)
        .options(selectinload(Product.stocks), selectinload(Product.seller))
        .where(Product.id == product_id)
    )
    product = db.scalar(stmt)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    if payload.seller_id is not None:
        seller = _validate_seller(db, payload.seller_id)
        product.seller_id = seller.id
        product.seller = seller
    if payload.name is not None:
        product.name = payload.name.strip()
    if payload.description is not None:
        product.description = payload.description.strip()
    if payload.category is not None:
        product.category = payload.category.strip()
    if payload.stock_quantity is not None:
        product.stock_quantity = payload.stock_quantity
    if payload.price is not None:
        product.price = Decimal(str(payload.price))
    if payload.image_url is not None:
        product.image_url = payload.image_url.strip() or None
    if payload.color is not None:
        product.color = payload.color.strip() or None
    if payload.is_active is not None:
        product.is_active = payload.is_active

    db.commit()
    db.refresh(product)
    return _format_product(product, db)


@router.delete("/products/{product_id}")
def delete_admin_product(
    product_id: str,
    hard: bool = Query(False, description="Set true to permanently delete if unreferenced"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Soft-deactivate a product by default, or hard-delete when ``hard=true`` and unreferenced."""
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    if hard:
        has_order_items = db.scalar(
            select(OrderItem.id).where(OrderItem.product_id == product_id).limit(1)
        )
        has_checkout = db.scalar(
            select(CheckoutSession.id)
            .where(CheckoutSession.product_id == product_id)
            .limit(1)
        )
        if has_order_items or has_checkout:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot permanently delete product referenced by orders or checkout sessions. Deactivate it instead.",
            )
        db.delete(product)
        db.commit()
        return {
            "success": True,
            "id": product_id,
            "deleted": True,
            "message": "Product permanently deleted",
        }

    product.is_active = False
    db.commit()
    return {
        "success": True,
        "id": product.id,
        "is_active": False,
        "message": "Product deactivated (soft-deleted) successfully",
    }


# ---------------------------------------------------------------------------
# 3. Orders Management (Enriched with Buyer & Seller Store Info)
# ---------------------------------------------------------------------------


@router.get("/orders", response_model=List[AdminOrderResponse])
def list_admin_orders(
    order_status: Optional[str] = Query(None, alias="status", description="Filter by order status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List all orders across all users with buyer and seller store details."""
    stmt = (
        select(Order)
        .options(*_order_load_options())
        .order_by(Order.created_at.desc(), Order.id.asc())
    )

    if order_status and order_status.strip():
        normalized = order_status.strip().upper()
        if normalized not in ALLOWED_ORDER_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid order status '{normalized}'. Allowed: {sorted(ALLOWED_ORDER_STATUSES)}",
            )
        stmt = stmt.where(Order.status == normalized)

    orders = db.scalars(stmt.offset(offset).limit(limit)).all()
    return [_format_admin_order(o) for o in orders]


@router.get("/orders/{order_id}", response_model=AdminOrderResponse)
def get_admin_order(
    order_id: str,
    db: Session = Depends(get_db),
):
    """Return full order details including buyer info, seller store info, items, payment, and shipments."""
    stmt = select(Order).options(*_order_load_options()).where(Order.id == order_id)
    order = db.scalar(stmt)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )
    return _format_admin_order(order)


@router.patch("/orders/{order_id}/status", response_model=AdminOrderResponse)
def update_admin_order_status(
    order_id: str,
    payload: AdminOrderStatusUpdateRequest,
    db: Session = Depends(get_db),
):
    """Update order status following valid codebase transitions."""
    target_status = payload.status.strip().upper()
    if target_status not in ALLOWED_ORDER_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid order status '{target_status}'. Allowed: {sorted(ALLOWED_ORDER_STATUSES)}",
        )

    stmt = select(Order).options(*_order_load_options()).where(Order.id == order_id)
    order = db.scalar(stmt)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )

    if target_status != order.status:
        allowed_next = ALLOWED_ORDER_TRANSITIONS.get(order.status, set())
        if target_status not in allowed_next:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Cannot transition order from '{order.status}' to '{target_status}'."
                ),
            )
        order.status = target_status
        order.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(order)

    return _format_admin_order(order)


# ---------------------------------------------------------------------------
# 4. Users Management (Full CRUD)
# ---------------------------------------------------------------------------


@router.get("/users", response_model=List[UserResponse])
def list_admin_users(
    role: Optional[str] = Query(None, description="Filter by user role"),
    search: Optional[str] = Query(None, description="Search by email or name"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List users without exposing password hashes."""
    stmt = select(User).order_by(User.created_at.desc(), User.id.asc())

    if role and role.strip():
        normalized_role = role.strip().lower()
        if normalized_role not in ALLOWED_ROLES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid role '{normalized_role}'. Allowed: {list(ALLOWED_ROLES)}",
            )
        stmt = stmt.where(User.role == normalized_role)

    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.email).like(pattern),
                func.lower(User.name).like(pattern),
            )
        )

    return db.scalars(stmt.offset(offset).limit(limit)).all()


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_admin_user(
    payload: AdminUserCreateRequest,
    db: Session = Depends(get_db),
):
    """Create a new user account with any valid role."""
    role = payload.role.strip().lower()
    if role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{role}'. Allowed: {list(ALLOWED_ROLES)}",
        )

    if not payload.password.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must not be empty",
        )

    clean_email = str(payload.email).strip()
    if db.scalar(select(User.id).where(func.lower(User.email) == clean_email.lower())):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    clean_store = payload.store_name.strip() if payload.store_name and payload.store_name.strip() else None
    if role != "seller" and clean_store:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only sellers can have a store name",
        )
    if clean_store:
        _check_store_name_unique(db, clean_store)

    now = datetime.now(timezone.utc)
    user = User(
        id=str(uuid.uuid4()),
        email=clean_email,
        password_hash=hash_password(payload.password),
        role=role,
        name=payload.name.strip() if payload.name and payload.name.strip() else None,
        store_name=clean_store,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email or store name already registered",
        )
    return user


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_admin_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    current_admin: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Update user profile details, role, or reset password."""
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    target_role = user.role
    if payload.role is not None:
        target_role = payload.role.strip().lower()
        if target_role not in ALLOWED_ROLES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid role '{target_role}'. Allowed: {list(ALLOWED_ROLES)}",
            )
        if user.id == current_admin["id"] and target_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admins cannot demote themselves",
            )
        user.role = target_role

    if payload.email is not None:
        clean_email = str(payload.email).strip()
        existing = db.scalar(
            select(User.id).where(
                func.lower(User.email) == clean_email.lower(),
                User.id != user.id,
            )
        )
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already registered",
            )
        user.email = clean_email

    if payload.name is not None:
        user.name = payload.name.strip() or None

    if payload.store_name is not None:
        clean_store = payload.store_name.strip() or None
        if target_role != "seller" and clean_store:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only sellers can have a store name",
            )
        if clean_store:
            _check_store_name_unique(db, clean_store, exclude_user_id=user.id)
        user.store_name = clean_store

    if payload.password is not None:
        if not payload.password.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password must not be empty",
            )
        user.password_hash = hash_password(payload.password)

    user.updated_at = datetime.now(timezone.utc)
    try:
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email or store name already registered",
        )
    return user


@router.patch("/users/{user_id}/role", response_model=UserResponse)
def update_admin_user_role(
    user_id: str,
    payload: AdminUserRoleUpdateRequest,
    current_admin: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Update a user's role. Prevents admins from demoting themselves."""
    target_role = payload.role.strip().lower()
    if target_role not in ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid role '{target_role}'. Allowed: {list(ALLOWED_ROLES)}",
        )

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    if user.id == current_admin["id"] and target_role != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot demote themselves",
        )

    user.role = target_role
    user.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return user


@router.delete("/users/{user_id}")
def delete_admin_user(
    user_id: str,
    current_admin: dict = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete a user account if unreferenced by transactional records."""
    if user_id == current_admin["id"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Admins cannot delete themselves",
        )

    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    refs: List[str] = []
    checks = [
        ("orders", select(Order.id).where(Order.user_id == user_id).limit(1)),
        ("products", select(Product.id).where(Product.seller_id == user_id).limit(1)),
        ("checkout_sessions", select(CheckoutSession.id).where(CheckoutSession.user_id == user_id).limit(1)),
        ("support_tickets", select(SupportTicket.id).where(SupportTicket.user_id == user_id).limit(1)),
        ("claims", select(Claim.id).where(or_(Claim.buyer_id == user_id, Claim.seller_id == user_id)).limit(1)),
        ("shipments", select(Shipment.id).where(Shipment.seller_id == user_id).limit(1)),
        ("crm_tags", select(CRMTag.id).where(CRMTag.seller_id == user_id).limit(1)),
        ("user_crm_tags", select(UserCRMTag.id).where(UserCRMTag.user_id == user_id).limit(1)),
    ]
    for label, query in checks:
        if db.scalar(query) is not None:
            refs.append(label)

    if refs:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Cannot delete user because related records exist: "
                + ", ".join(refs)
            ),
        )

    db.delete(user)
    db.commit()
    return {
        "success": True,
        "id": user_id,
        "message": "User deleted successfully",
    }
