"""Unit and integration tests for /api/admin/* endpoints.

Uses an isolated SQLite in-memory database by overriding ``get_db``.
Does not touch any live or development database.
"""

from datetime import datetime, timezone
from decimal import Decimal
import os
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.auth import hash_password
from app.db_connection import Base, get_db
from app.main import app
from app.models import Order, OrderItem, Product, Stock, User


@pytest.fixture
def test_db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()

    now = datetime.now(timezone.utc)

    admin = User(
        id="user-admin-1",
        email="admin@fashion.com",
        password_hash=hash_password("AdminPass123!"),
        role="admin",
        name="Chief Admin",
        created_at=now,
        updated_at=now,
    )
    seller = User(
        id="user-seller-1",
        email="seller@fashion.com",
        password_hash=hash_password("SellerPass123!"),
        role="seller",
        name="Maison Seller",
        store_name="Maison Atelier",
        created_at=now,
        updated_at=now,
    )
    buyer = User(
        id="user-buyer-1",
        email="buyer@fashion.com",
        password_hash=hash_password("BuyerPass123!"),
        role="buyer",
        name="Alice Buyer",
        created_at=now,
        updated_at=now,
    )
    session.add_all([admin, seller, buyer])

    prod_high = Product(
        id="prod-1",
        name="Classic Cotton Tee",
        description="Soft organic tee",
        price=Decimal("49.99"),
        stock_quantity=25,
        category="T-Shirts",
        seller_id=seller.id,
        is_active=True,
    )
    prod_low = Product(
        id="prod-2",
        name="Silk Evening Shirt",
        description="Limited silk shirt",
        price=Decimal("150.00"),
        stock_quantity=3,
        category="Shirts",
        seller_id=seller.id,
        is_active=True,
    )
    prod_hidden = Product(
        id="prod-3",
        name="Archived Wool Coat",
        description="Out of season coat",
        price=Decimal("220.00"),
        stock_quantity=0,
        category="Jackets",
        seller_id=seller.id,
        is_active=False,
    )
    session.add_all([prod_high, prod_low, prod_hidden])

    stock_1 = Stock(
        id="stock-1",
        product_id=prod_high.id,
        variant_key="M",
        available_quantity=25,
        updated_at=now,
    )
    stock_2 = Stock(
        id="stock-2",
        product_id=prod_low.id,
        variant_key="L",
        available_quantity=3,
        updated_at=now,
    )
    session.add_all([stock_1, stock_2])

    order_paid = Order(
        id="order-paid-1",
        user_id=buyer.id,
        status="PAID",
        total_amount=Decimal("199.99"),
        created_at=now,
        updated_at=now,
    )
    order_pending = Order(
        id="order-pending-1",
        user_id=buyer.id,
        status="PENDING_PAYMENT",
        total_amount=Decimal("49.99"),
        created_at=now,
        updated_at=now,
    )
    order_cancelled = Order(
        id="order-cancelled-1",
        user_id=buyer.id,
        status="CANCELLED",
        total_amount=Decimal("150.00"),
        created_at=now,
        updated_at=now,
    )
    session.add_all([order_paid, order_pending, order_cancelled])

    item_1 = OrderItem(
        id="item-1",
        order_id=order_paid.id,
        product_id=prod_high.id,
        stock_id=stock_1.id,
        variant_key="M",
        quantity=1,
        unit_price=Decimal("49.99"),
    )
    item_2 = OrderItem(
        id="item-2",
        order_id=order_paid.id,
        product_id=prod_low.id,
        stock_id=stock_2.id,
        variant_key="L",
        quantity=1,
        unit_price=Decimal("150.00"),
    )
    session.add_all([item_1, item_2])
    session.commit()

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def client(test_db_session):
    def _override_get_db():
        try:
            yield test_db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _auth_headers(client: TestClient, email: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# ---------------------------------------------------------------------------
# Access control across /api/admin/*
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/admin/stats"),
        ("GET", "/api/admin/products"),
        ("PATCH", "/api/admin/products/prod-1"),
        ("DELETE", "/api/admin/products/prod-1"),
        ("GET", "/api/admin/orders"),
        ("GET", "/api/admin/orders/order-paid-1"),
        ("PATCH", "/api/admin/orders/order-pending-1/status"),
        ("GET", "/api/admin/users"),
        ("PATCH", "/api/admin/users/user-buyer-1/role"),
    ],
)
def test_admin_endpoints_enforce_rbac(client, method, path):
    # Invalid Bearer token -> 401 Unauthorized
    res_unauth = client.request(
        method, path, headers={"Authorization": "Bearer invalid-token"}
    )
    assert res_unauth.status_code == 401

    # Buyer -> 403 Forbidden
    buyer_headers = _auth_headers(client, "buyer@fashion.com", "BuyerPass123!")
    res_buyer = client.request(method, path, headers=buyer_headers)
    assert res_buyer.status_code == 403

    # Seller -> 403 Forbidden
    seller_headers = _auth_headers(client, "seller@fashion.com", "SellerPass123!")
    res_seller = client.request(method, path, headers=seller_headers)
    assert res_seller.status_code == 403


# ---------------------------------------------------------------------------
# Dashboard Stats
# ---------------------------------------------------------------------------


def test_get_admin_stats(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")
    res = client.get("/api/admin/stats", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["total_revenue"] == pytest.approx(199.99)
    assert data["total_orders"] == 3
    assert data["orders_by_status"] == {
        "PAID": 1,
        "PENDING_PAYMENT": 1,
        "CANCELLED": 1,
    }
    assert data["total_users"] == 3
    assert data["users_by_role"] == {"admin": 1, "seller": 1, "buyer": 1}
    # prod-2 (3) and prod-3 (0) are <= 5
    assert data["low_stock_product_count"] == 2
    assert data["low_stock_threshold"] == 5

    # Custom threshold
    res_t2 = client.get("/api/admin/stats?low_stock_threshold=2", headers=headers)
    assert res_t2.status_code == 200
    assert res_t2.json()["low_stock_product_count"] == 1


# ---------------------------------------------------------------------------
# Products & Inventory
# ---------------------------------------------------------------------------


def test_admin_products_list_and_filters(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    # Includes inactive products
    res_all = client.get("/api/admin/products", headers=headers)
    assert res_all.status_code == 200
    assert len(res_all.json()) == 3

    # Search filter
    res_search = client.get("/api/admin/products?search=silk", headers=headers)
    assert res_search.status_code == 200
    assert [p["id"] for p in res_search.json()] == ["prod-2"]

    # Active filter
    res_inactive = client.get("/api/admin/products?is_active=false", headers=headers)
    assert res_inactive.status_code == 200
    assert [p["id"] for p in res_inactive.json()] == ["prod-3"]

    # Low stock filter
    res_low = client.get(
        "/api/admin/products?low_stock_only=true&low_stock_threshold=5",
        headers=headers,
    )
    assert res_low.status_code == 200
    assert {p["id"] for p in res_low.json()} == {"prod-2", "prod-3"}


def test_admin_product_update_validation_and_404(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    res = client.patch(
        "/api/admin/products/prod-1",
        headers=headers,
        json={"stock_quantity": 10, "price": 59.50, "is_active": False},
    )
    assert res.status_code == 200
    updated = res.json()
    assert updated["stock_quantity"] == 10
    assert updated["price"] == pytest.approx(59.50)
    assert updated["is_active"] is False

    # Negative stock -> 422
    res_neg_stock = client.patch(
        "/api/admin/products/prod-1",
        headers=headers,
        json={"stock_quantity": -1},
    )
    assert res_neg_stock.status_code == 422

    # Negative price -> 422
    res_neg_price = client.patch(
        "/api/admin/products/prod-1",
        headers=headers,
        json={"price": -5.0},
    )
    assert res_neg_price.status_code == 422

    # Nonexistent ID -> 404
    res_404 = client.patch(
        "/api/admin/products/does-not-exist",
        headers=headers,
        json={"stock_quantity": 5},
    )
    assert res_404.status_code == 404


def test_admin_product_soft_delete(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    res = client.delete("/api/admin/products/prod-1", headers=headers)
    assert res.status_code == 200
    assert res.json()["is_active"] is False

    res_404 = client.delete("/api/admin/products/missing-id", headers=headers)
    assert res_404.status_code == 404


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


def test_admin_orders_list_detail_and_status_transitions(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    # List all
    res_all = client.get("/api/admin/orders", headers=headers)
    assert res_all.status_code == 200
    assert len(res_all.json()) == 3

    # Filter by status
    res_paid = client.get("/api/admin/orders?status=PAID", headers=headers)
    assert res_paid.status_code == 200
    assert [o["id"] for o in res_paid.json()] == ["order-paid-1"]

    # Detail includes items + enriched buyer & seller store info
    res_detail = client.get("/api/admin/orders/order-paid-1", headers=headers)
    assert res_detail.status_code == 200
    detail = res_detail.json()
    assert detail["buyer_name"] == "Alice Buyer"
    assert detail["buyer_email"] == "buyer@fashion.com"
    assert len(detail["items"]) == 2
    assert all(i["seller_store_name"] == "Maison Atelier" for i in detail["items"])
    assert all(i["seller_email"] == "seller@fashion.com" for i in detail["items"])
    assert {i["product_name"] for i in detail["items"]} == {
        "Classic Cotton Tee",
        "Silk Evening Shirt",
    }

    # 404 detail
    assert client.get("/api/admin/orders/missing", headers=headers).status_code == 404

    # Valid transition: PENDING_PAYMENT -> PAID
    res_ok = client.patch(
        "/api/admin/orders/order-pending-1/status",
        headers=headers,
        json={"status": "PAID"},
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["status"] == "PAID"

    # Disallowed transition: CANCELLED -> PAID
    res_bad_trans = client.patch(
        "/api/admin/orders/order-cancelled-1/status",
        headers=headers,
        json={"status": "PAID"},
    )
    assert res_bad_trans.status_code == 400

    # Invalid status value
    res_invalid = client.patch(
        "/api/admin/orders/order-paid-1/status",
        headers=headers,
        json={"status": "SHIPPED_TO_MARS"},
    )
    assert res_invalid.status_code == 400


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


def test_admin_users_list_and_role_update(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    res_all = client.get("/api/admin/users", headers=headers)
    assert res_all.status_code == 200
    users = res_all.json()
    assert len(users) == 3
    for u in users:
        assert "password_hash" not in u
        assert "password" not in u

    # Filter by role
    res_buyers = client.get("/api/admin/users?role=buyer", headers=headers)
    assert res_buyers.status_code == 200
    assert [u["id"] for u in res_buyers.json()] == ["user-buyer-1"]

    # Search by name/email
    res_search = client.get("/api/admin/users?search=alice", headers=headers)
    assert res_search.status_code == 200
    assert [u["id"] for u in res_search.json()] == ["user-buyer-1"]

    # Prevent admin self-demotion
    res_self = client.patch(
        "/api/admin/users/user-admin-1/role",
        headers=headers,
        json={"role": "buyer"},
    )
    assert res_self.status_code == 400
    assert "themselves" in res_self.json()["detail"].lower()

    # Valid role update for another user
    res_promote = client.patch(
        "/api/admin/users/user-buyer-1/role",
        headers=headers,
        json={"role": "seller"},
    )
    assert res_promote.status_code == 200
    assert res_promote.json()["role"] == "seller"

    # Invalid role -> 400
    res_bad_role = client.patch(
        "/api/admin/users/user-buyer-1/role",
        headers=headers,
        json={"role": "superadmin"},
    )
    assert res_bad_role.status_code == 400

    # Nonexistent user -> 404
    res_404 = client.patch(
        "/api/admin/users/nonexistent-user/role",
        headers=headers,
        json={"role": "buyer"},
    )
    assert res_404.status_code == 404


def test_admin_user_full_crud_and_protections(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    # Create user -> 201, no password_hash
    res_create = client.post(
        "/api/admin/users",
        headers=headers,
        json={
            "email": "fresh_seller@fashion.com",
            "password": "FreshPassword123!",
            "name": "Fresh Seller",
            "role": "seller",
            "store_name": "Fresh Studio",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["email"] == "fresh_seller@fashion.com"
    assert created["store_name"] == "Fresh Studio"
    assert "password_hash" not in created
    user_id = created["id"]

    # Duplicate email -> 400
    res_dup = client.post(
        "/api/admin/users",
        headers=headers,
        json={
            "email": "fresh_seller@fashion.com",
            "password": "AnotherPassword123!",
            "role": "buyer",
        },
    )
    assert res_dup.status_code == 400

    # Edit user details + password reset
    res_edit = client.patch(
        f"/api/admin/users/{user_id}",
        headers=headers,
        json={
            "name": "Renamed Seller",
            "store_name": "Renamed Studio",
            "password": "NewPassword456!",
        },
    )
    assert res_edit.status_code == 200
    assert res_edit.json()["name"] == "Renamed Seller"
    assert res_edit.json()["store_name"] == "Renamed Studio"
    assert "password_hash" not in res_edit.json()

    # Verify new password works
    res_login = client.post(
        "/api/auth/login",
        json={"email": "fresh_seller@fashion.com", "password": "NewPassword456!"},
    )
    assert res_login.status_code == 200

    # Self-demotion via PATCH /users/{id} -> 400
    res_self_demote = client.patch(
        "/api/admin/users/user-admin-1",
        headers=headers,
        json={"role": "buyer"},
    )
    assert res_self_demote.status_code == 400

    # Self-delete -> 400
    res_self_delete = client.delete(
        "/api/admin/users/user-admin-1",
        headers=headers,
    )
    assert res_self_delete.status_code == 400

    # Delete user with existing orders -> 409 Conflict
    res_conflict = client.delete("/api/admin/users/user-buyer-1", headers=headers)
    assert res_conflict.status_code == 409

    # Delete unreferenced user -> 200
    res_del = client.delete(f"/api/admin/users/{user_id}", headers=headers)
    assert res_del.status_code == 200
    assert res_del.json()["success"] is True


def test_admin_product_full_crud_and_hard_delete(client):
    headers = _auth_headers(client, "admin@fashion.com", "AdminPass123!")

    # Invalid seller_id -> 400
    res_bad_seller = client.post(
        "/api/admin/products",
        headers=headers,
        json={
            "name": "Orphan Shirt",
            "description": "No seller",
            "category": "Shirts",
            "price": 30.0,
            "stock_quantity": 5,
            "seller_id": "user-buyer-1",
        },
    )
    assert res_bad_seller.status_code == 400

    # Create valid product -> 201
    res_create = client.post(
        "/api/admin/products",
        headers=headers,
        json={
            "name": "Linen Blazer",
            "description": "Lightweight summer blazer",
            "category": "Jackets",
            "price": 180.0,
            "stock_quantity": 12,
            "seller_id": "user-seller-1",
            "color": "Ivory",
            "is_active": True,
        },
    )
    assert res_create.status_code == 201
    prod_id = res_create.json()["id"]
    assert res_create.json()["store_name"] == "Maison Atelier"

    # Full edit via PATCH
    res_edit = client.patch(
        f"/api/admin/products/{prod_id}",
        headers=headers,
        json={
            "name": "Tailored Linen Blazer",
            "description": "Updated description",
            "category": "Jackets",
            "price": 195.0,
            "stock_quantity": 8,
            "color": "Sand",
            "is_active": False,
        },
    )
    assert res_edit.status_code == 200
    assert res_edit.json()["name"] == "Tailored Linen Blazer"
    assert res_edit.json()["price"] == pytest.approx(195.0)
    assert res_edit.json()["stock_quantity"] == 8
    assert res_edit.json()["color"] == "Sand"
    assert res_edit.json()["is_active"] is False

    # Hard delete referenced product (prod-1 has OrderItem) -> 409 Conflict
    res_conflict = client.delete("/api/admin/products/prod-1?hard=true", headers=headers)
    assert res_conflict.status_code == 409

    # Hard delete unreferenced product -> 200
    res_hard_del = client.delete(f"/api/admin/products/{prod_id}?hard=true", headers=headers)
    assert res_hard_del.status_code == 200
    assert res_hard_del.json()["deleted"] is True
