"""Integration tests for Phase 3 POST /api/agent/chat with SQLAlchemy DB & Auth.

All tests run against an isolated SQLite in-memory database overriding ``get_db``
and force Gemini fallback mode so tests are deterministic and offline.
"""

from datetime import datetime, timezone
from decimal import Decimal
import os
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.auth import create_access_token, hash_password
from app.db_connection import Base, get_db
from app.main import app
from app.models import Order, OrderItem, Payment, Product, Shipment, Stock, User
from app.services.chatbot import llm as chatbot_llm


@pytest.fixture(autouse=True)
def force_mock_llm_mode(monkeypatch):
    monkeypatch.setattr(chatbot_llm.settings, "GEMINI_API_KEY", "mock-gemini-key")


@pytest.fixture
def test_db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    now = datetime.now(timezone.utc)

    # Users
    buyer1 = User(
        id="chat-buyer-1",
        email="chat_buyer1@clothify.test",
        password_hash=hash_password("Pass123!"),
        role="buyer",
        name="Alice",
        created_at=now,
        updated_at=now,
    )
    buyer2 = User(
        id="chat-buyer-2",
        email="chat_buyer2@clothify.test",
        password_hash=hash_password("Pass123!"),
        role="buyer",
        name="Bob",
        created_at=now,
        updated_at=now,
    )
    seller = User(
        id="chat-seller-1",
        email="chat_seller1@clothify.test",
        password_hash=hash_password("Pass123!"),
        role="seller",
        store_name="Atelier Noir",
        created_at=now,
        updated_at=now,
    )
    session.add_all([buyer1, buyer2, seller])
    session.flush()

    # Products & variant stocks
    jacket = Product(
        id="chat-prod-1",
        name="Tailored Wool Jacket",
        description="Structured minimal wool jacket.",
        price=Decimal("2490.00"),
        stock_quantity=7,
        category="Jackets",
        color="Black",
        seller_id=seller.id,
        is_active=True,
    )
    shirt = Product(
        id="chat-prod-2",
        name="Relaxed Linen Shirt",
        description="Breathable ivory linen shirt.",
        price=Decimal("1190.00"),
        stock_quantity=4,
        category="Shirts",
        color="Ivory",
        seller_id=seller.id,
        is_active=True,
    )
    inactive = Product(
        id="chat-prod-3",
        name="Archived Secret Coat",
        description="Inactive item.",
        price=Decimal("9999.00"),
        stock_quantity=2,
        category="Jackets",
        color="Black",
        seller_id=seller.id,
        is_active=False,
    )
    session.add_all([jacket, shirt, inactive])
    session.flush()

    stk_jm = Stock(
        id="chat-stk-1",
        product_id=jacket.id,
        variant_key="M",
        available_quantity=3,
        updated_at=now,
    )
    stk_jl = Stock(
        id="chat-stk-2",
        product_id=jacket.id,
        variant_key="L",
        available_quantity=4,
        updated_at=now,
    )
    stk_ss = Stock(
        id="chat-stk-3",
        product_id=shirt.id,
        variant_key="S",
        available_quantity=4,
        updated_at=now,
    )
    session.add_all([stk_jm, stk_jl, stk_ss])
    session.flush()

    # Orders for buyer1 and buyer2
    ord1 = Order(
        id="ord-alice-1001",
        user_id=buyer1.id,
        status="PAID",
        total_amount=Decimal("2490.00"),
        created_at=now,
        updated_at=now,
    )
    ord2 = Order(
        id="ord-bob-9999",
        user_id=buyer2.id,
        status="PENDING_PAYMENT",
        total_amount=Decimal("1190.00"),
        created_at=now,
        updated_at=now,
    )
    session.add_all([ord1, ord2])
    session.flush()

    session.add_all(
        [
            OrderItem(
                id="oi-1",
                order_id=ord1.id,
                product_id=jacket.id,
                stock_id=stk_jm.id,
                variant_key="M",
                quantity=1,
                unit_price=Decimal("2490.00"),
            ),
            OrderItem(
                id="oi-2",
                order_id=ord2.id,
                product_id=shirt.id,
                stock_id=stk_ss.id,
                variant_key="S",
                quantity=1,
                unit_price=Decimal("1190.00"),
            ),
        ]
    )
    session.add(
        Payment(
            id="pay-1",
            order_id=ord1.id,
            payment_type="BANK_TRANSFER",
            slip_reference="SLIP-ALICE-01",
            slip_status="VERIFIED",
            verification_status="VERIFIED",
            created_at=now,
        )
    )
    session.add(
        Shipment(
            id="shp-1",
            order_id=ord1.id,
            seller_id=seller.id,
            carrier_name="FashionExpress",
            tracking_number="FE-ALICE-777",
            status="DISPATCHED",
            estimated_delivery=now,
            created_at=now,
        )
    )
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


@pytest.fixture
def buyer1_token():
    return create_access_token({"sub": "chat_buyer1@clothify.test"})


# ---------------------------------------------------------------------------
# Guest: Product & Stock (real DB values, no hallucination)
# ---------------------------------------------------------------------------

def test_guest_product_search_returns_real_db_values(client):
    resp = client.post(
        "/api/agent/chat",
        json={"message": "Do you have a black jacket in size M?", "session_id": "sess-1"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["agent_used"] == "product"
    assert data["mode"] == "mock"
    assert data["session_id"] == "sess-1"
    assert data["requires_auth"] is False
    # Exact DB price and variant stock count
    assert "Tailored Wool Jacket" in data["response"]
    assert "2,490.00" in data["response"]
    assert "3 in stock" in data["response"]
    # Inactive product must NOT leak
    assert "Archived Secret Coat" not in data["response"]
    assert any(s.get("product_id") == "chat-prod-1" for s in data["sources"])


def test_guest_product_price_range_filter_thai(client):
    resp = client.post(
        "/api/agent/chat",
        json={"message": "แนะนำเสื้อเชิ้ตราคาไม่เกิน 1500 บาท"},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["agent_used"] == "product"
    assert "Relaxed Linen Shirt" in data["response"]
    assert "1,190.00" in data["response"]
    assert "Tailored Wool Jacket" not in data["response"]


def test_guest_product_not_found_does_not_hallucinate(client):
    resp = client.post(
        "/api/agent/chat",
        json={"message": "Do you have a red cashmere hoodie?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_used"] == "product"
    assert "could not find" in data["response"].lower()
    assert data["sources"] == []


# ---------------------------------------------------------------------------
# Guest: FAQ Knowledge Retrieval
# ---------------------------------------------------------------------------

def test_guest_faq_returns_policy_and_sources_th(client):
    resp = client.post(
        "/api/agent/chat",
        json={"message": "นโยบายการรับประกันสินค้ากี่วันครับ"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_used"] == "faq"
    assert data["mode"] == "mock"
    assert "30" in data["response"]
    assert len(data["sources"]) >= 1
    assert data["sources"][0]["source"] == "faq_policies.md"


# ---------------------------------------------------------------------------
# Guest & Authenticated Buyer: Order Agent + IDOR protection
# ---------------------------------------------------------------------------

def test_guest_order_query_requires_sign_in(client):
    resp = client.post(
        "/api/agent/chat",
        json={"message": "Where is my order #ord-alice-1001?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_used"] == "order"
    assert data["requires_auth"] is True
    assert data["suggested_action"] == "SIGN_IN"
    # Must NOT leak order data
    assert "FE-ALICE-777" not in data["response"]
    assert "2,490.00" not in data["response"]


def test_authenticated_buyer_views_own_orders(client, buyer1_token):
    headers = {"Authorization": f"Bearer {buyer1_token}"}
    resp = client.post(
        "/api/agent/chat",
        json={"message": "Check my order status please"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["agent_used"] == "order"
    assert data["requires_auth"] is False
    assert "ord-alice-1001" in data["response"]
    assert "PAID" in data["response"]
    assert "VERIFIED" in data["response"]
    assert "FE-ALICE-777" in data["response"]
    assert "ord-bob-9999" not in data["response"]


def test_authenticated_buyer_cannot_access_other_users_order_idor(client, buyer1_token):
    headers = {"Authorization": f"Bearer {buyer1_token}"}
    resp = client.post(
        "/api/agent/chat",
        json={
            "message": "Where is my order #ord-bob-9999?",
            "order_id": "ord-bob-9999",
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["agent_used"] == "order"
    assert "not found in your account" in data["response"].lower()
    # Must NOT leak Bob's order status or amount
    assert "PENDING_PAYMENT" not in data["response"]
    assert "1,190.00" not in data["response"]
    assert data["sources"] == []
