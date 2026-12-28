"""Admin Dashboard API endpoints protected by ``require_admin``.

All routes under ``/api/admin`` require a valid JWT belonging to a user whose
current database ``role`` is ``"admin"``.

Delete strategy:
``DELETE /api/admin/products/{product_id}`` performs a soft-deactivate
(``is_active = False``) because ``order_items.product_id`` and
``checkout_sessions.product_id`` hold non-cascading foreign keys to
``products.id``. Soft-hiding preserves historical order records and prevents
foreign-key integrity errors.
"""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import ALLOWED_ROLES, require_admin
from app.db_connection import get_db
from app.models import Order, Product, User
from app.routers.orders import _format_order
from app.routers.products import _format_product
from app.schemas import (
    AdminOrderStatusUpdateRequest,
    AdminProductUpdateRequest,
    AdminStatsResponse,
    AdminUserRoleUpdateRequest,
    OrderResponse,
    ProductResponse,
    UserResponse,
)

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(require_admin)],
)

# Order statuses and allowed transitions matching app.models.Order and
# app.routers.orders semantics.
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
# 2. Products & Inventory Management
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


@router.patch("/products/{product_id}", response_model=ProductResponse)
def update_admin_product(
    product_id: str,
    payload: AdminProductUpdateRequest,
    db: Session = Depends(get_db),
):
    """Update product stock quantity, price, or visibility status."""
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

    if payload.stock_quantity is not None:
        product.stock_quantity = payload.stock_quantity
    if payload.price is not None:
        product.price = Decimal(str(payload.price))
    if payload.is_active is not None:
        product.is_active = payload.is_active

    db.commit()
    db.refresh(product)
    return _format_product(product, db)


@router.delete("/products/{product_id}")
def delete_admin_product(
    product_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Soft-deactivate a product (``is_active = False``) to preserve FK integrity."""
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    product.is_active = False
    db.commit()
    return {
        "success": True,
        "id": product.id,
        "is_active": False,
        "message": "Product deactivated (soft-deleted) successfully",
    }


# ---------------------------------------------------------------------------
# 3. Orders Management
# ---------------------------------------------------------------------------


@router.get("/orders", response_model=List[OrderResponse])
def list_admin_orders(
    order_status: Optional[str] = Query(None, alias="status", description="Filter by order status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List all orders across all users."""
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            selectinload(Order.shipments),
        )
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
    return [_format_order(o) for o in orders]


@router.get("/orders/{order_id}", response_model=OrderResponse)
def get_admin_order(
    order_id: str,
    db: Session = Depends(get_db),
):
    """Return full order details including items, payment, and shipments."""
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            selectinload(Order.shipments),
        )
        .where(Order.id == order_id)
    )
    order = db.scalar(stmt)
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found",
        )
    return _format_order(order)


@router.patch("/orders/{order_id}/status", response_model=OrderResponse)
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

    stmt = (
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            selectinload(Order.shipments),
        )
        .where(Order.id == order_id)
    )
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

    return _format_order(order)


# ---------------------------------------------------------------------------
# 4. Users Management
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

    users = db.scalars(stmt.offset(offset).limit(limit)).all()
    return users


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
