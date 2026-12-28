"""Tests for Phase 1 Backend RBAC (require_admin, JWT role claim, seed_admin.py).

Uses an isolated SQLite in-memory database and FastAPI TestClient.
Does not touch any live or development database.
"""

from datetime import datetime, timezone
import os
import sys

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jose import jwt
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.auth import hash_password, require_admin, verify_password
from app.config import settings
from app.db_connection import Base, get_db
from app.main import app as main_app
from app.models import User
from app.routers import auth as auth_router
from scripts.seed_admin import AdminSeedConflictError, main as seed_admin_main, seed_admin


@pytest.fixture
def test_db_session():
    """Create an isolated SQLite in-memory DB seeded with buyer, seller, and admin."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()

    now = datetime.now(timezone.utc)
    session.add_all(
        [
            User(
                id="user-buyer-1",
                email="buyer@fashion.com",
                password_hash=hash_password("BuyerPass123!"),
                role="buyer",
                created_at=now,
                updated_at=now,
            ),
            User(
                id="user-seller-1",
                email="seller@fashion.com",
                password_hash=hash_password("SellerPass123!"),
                role="seller",
                store_name="Clothify Atelier",
                created_at=now,
                updated_at=now,
            ),
            User(
                id="user-admin-1",
                email="admin@fashion.com",
                password_hash=hash_password("AdminPass123!"),
                role="admin",
                name="System Admin",
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    session.commit()

    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def rbac_client(test_db_session):
    """Lightweight FastAPI app exposing /api/auth/* and a test /api/admin/ping route."""
    test_app = FastAPI()
    test_app.include_router(auth_router.router, prefix="/api")

    @test_app.get("/api/admin/ping")
    def admin_ping(admin_user: dict = Depends(require_admin)):
        return {"ok": True, "role": admin_user["role"], "email": admin_user["email"]}

    def _override_get_db():
        try:
            yield test_db_session
        finally:
            pass

    test_app.dependency_overrides[get_db] = _override_get_db
    with TestClient(test_app) as test_client:
        yield test_client
    test_app.dependency_overrides.clear()


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return res.json()["access_token"]


def test_require_admin_unauthenticated_returns_401(rbac_client):
    res = rbac_client.get("/api/admin/ping")
    assert res.status_code in (401, 403)
    # Specifically test invalid Bearer token -> 401
    res_invalid = rbac_client.get(
        "/api/admin/ping",
        headers={"Authorization": "Bearer not-a-valid-token"},
    )
    assert res_invalid.status_code == 401
    assert res_invalid.json() == {"detail": "Could not validate credentials"}


def test_require_admin_rejects_buyer_with_403(rbac_client):
    token = _login(rbac_client, "buyer@fashion.com", "BuyerPass123!")
    res = rbac_client.get("/api/admin/ping", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert res.json() == {"detail": "Admin privileges required"}


def test_require_admin_rejects_seller_with_403(rbac_client):
    token = _login(rbac_client, "seller@fashion.com", "SellerPass123!")
    res = rbac_client.get("/api/admin/ping", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert res.json() == {"detail": "Admin privileges required"}


def test_require_admin_allows_admin_with_200(rbac_client):
    token = _login(rbac_client, "admin@fashion.com", "AdminPass123!")
    res = rbac_client.get("/api/admin/ping", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json() == {
        "ok": True,
        "role": "admin",
        "email": "admin@fashion.com",
    }


def test_login_jwt_includes_role_claim(rbac_client):
    for email, password, expected_role in [
        ("buyer@fashion.com", "BuyerPass123!", "buyer"),
        ("seller@fashion.com", "SellerPass123!", "seller"),
        ("admin@fashion.com", "AdminPass123!", "admin"),
    ]:
        token = _login(rbac_client, email, password)
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        assert payload["sub"] == email
        assert payload["role"] == expected_role


def test_immediate_admin_demotion_overrides_stale_jwt(rbac_client, test_db_session):
    token = _login(rbac_client, "admin@fashion.com", "AdminPass123!")
    headers = {"Authorization": f"Bearer {token}"}

    # Sanity check: admin succeeds before demotion
    assert rbac_client.get("/api/admin/ping", headers=headers).status_code == 200

    # Demote admin in database while keeping the old JWT (which still claims role='admin')
    admin_user = test_db_session.get(User, "user-admin-1")
    admin_user.role = "buyer"
    test_db_session.commit()

    # Next request must immediately return 403 Forbidden
    res = rbac_client.get("/api/admin/ping", headers=headers)
    assert res.status_code == 403
    assert res.json() == {"detail": "Admin privileges required"}


def test_register_rejects_admin_role(test_db_session):
    def _override_get_db():
        try:
            yield test_db_session
        finally:
            pass

    main_app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(main_app) as client:
            res = client.post(
                "/api/auth/register",
                json={
                    "email": "evil@fashion.com",
                    "password": "Password123!",
                    "role": "admin",
                },
            )
    finally:
        main_app.dependency_overrides.clear()

    assert res.status_code == 400
    assert res.json() == {"detail": "Role must be either 'buyer' or 'seller'"}


def test_seed_admin_creates_and_is_idempotent(test_db_session):
    email = "bootstrap@fashion.com"
    first = seed_admin(
        session=test_db_session,
        email=email,
        password="StrongAdminPassword!1",
        name="Bootstrap Admin",
    )
    assert first == "created"

    user = test_db_session.scalar(select(User).where(User.email == email))
    assert user is not None
    assert user.role == "admin"
    assert user.store_name is None
    assert user.name == "Bootstrap Admin"
    assert verify_password("StrongAdminPassword!1", user.password_hash)

    original_hash = user.password_hash

    # Second run skips cleanly and does not overwrite existing hash
    second = seed_admin(
        session=test_db_session,
        email=email,
        password="DifferentPassword!2",
        name="Other Name",
    )
    assert second == "skipped"

    users = test_db_session.scalars(select(User).where(User.email == email)).all()
    assert len(users) == 1
    assert users[0].password_hash == original_hash


def test_seed_admin_rejects_existing_non_admin_email(test_db_session):
    with pytest.raises(AdminSeedConflictError):
        seed_admin(
            session=test_db_session,
            email="buyer@fashion.com",
            password="SomePassword!123",
        )

    buyer = test_db_session.get(User, "user-buyer-1")
    assert buyer.role == "buyer"


def test_seed_admin_main_fails_fast_when_env_missing(monkeypatch):
    monkeypatch.delenv("ADMIN_EMAIL", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    assert seed_admin_main() == 1

    monkeypatch.setenv("ADMIN_EMAIL", "admin@fashion.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "   ")
    assert seed_admin_main() == 1


def _seed_product_for_purchase(session):
    from decimal import Decimal
    from app.models import Product, Stock

    now = datetime.now(timezone.utc)
    product = Product(
        id="prod-purchase-1",
        name="Test Jacket",
        description="Jacket for purchase RBAC test",
        price=Decimal("100.00"),
        stock_quantity=5,
        category="Jackets",
        seller_id="user-seller-1",
        is_active=True,
    )
    stock = Stock(
        id="stock-purchase-1",
        product_id=product.id,
        variant_key="M",
        available_quantity=5,
        updated_at=now,
    )
    session.add_all([product, stock])
    session.commit()


@pytest.mark.parametrize(
    "method,path,payload",
    [
        (
            "POST",
            "/api/orders/create",
            {"items": [{"product_id": "prod-purchase-1", "variant_key": "M", "quantity": 1}]},
        ),
        (
            "POST",
            "/api/orders/upload-slip",
            {"order_id": "any-order", "slip_reference": "SLIP-123"},
        ),
        ("POST", "/api/orders/any-order/cancel", {}),
        ("POST", "/api/orders/any-order/simulate-payment", {}),
        (
            "POST",
            "/api/checkout/fast-link",
            {"product_id": "prod-purchase-1", "variant_key": "M", "quantity": 1},
        ),
        (
            "POST",
            "/api/seller/become-seller",
            {"store_name": "Illegal Admin Store"},
        ),
    ],
)
def test_admin_blocked_from_customer_actions(test_db_session, method, path, payload):
    _seed_product_for_purchase(test_db_session)

    def _override_get_db():
        try:
            yield test_db_session
        finally:
            pass

    main_app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(main_app) as client:
            token = _login(client, "admin@fashion.com", "AdminPass123!")
            res = client.request(
                method,
                path,
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
            )
    finally:
        main_app.dependency_overrides.clear()

    assert res.status_code == 403
    assert res.json() == {"detail": "Admin accounts cannot perform customer actions"}


def test_buyer_and_seller_can_still_purchase_and_become_seller(test_db_session):
    _seed_product_for_purchase(test_db_session)

    def _override_get_db():
        try:
            yield test_db_session
        finally:
            pass

    main_app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(main_app) as client:
            # Buyer can create order and fast-link checkout
            buyer_token = _login(client, "buyer@fashion.com", "BuyerPass123!")
            buyer_headers = {"Authorization": f"Bearer {buyer_token}"}

            res_order = client.post(
                "/api/orders/create",
                json={
                    "items": [
                        {"product_id": "prod-purchase-1", "variant_key": "M", "quantity": 1}
                    ]
                },
                headers=buyer_headers,
            )
            assert res_order.status_code == 200

            res_fl = client.post(
                "/api/checkout/fast-link",
                json={"product_id": "prod-purchase-1", "variant_key": "M", "quantity": 1},
                headers=buyer_headers,
            )
            assert res_fl.status_code == 200

            # Buyer can become seller
            res_seller = client.post(
                "/api/seller/become-seller",
                json={"store_name": "Buyer Turned Atelier"},
                headers=buyer_headers,
            )
            assert res_seller.status_code == 200
            assert res_seller.json()["role"] == "seller"
    finally:
        main_app.dependency_overrides.clear()
