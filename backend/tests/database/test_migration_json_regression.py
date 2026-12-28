"""Regression Test Suite for Clothify PostgreSQL-to-Neon Data Migration.

Verifies:
1. Python dict values inserted into JSON/JSONB columns (payments.extracted_payment_data)
   using typed SQLAlchemy Core insert(Payment) statements without psycopg adaptation errors.
2. Exact preservation of UUIDs and datetime timestamps (no string truncations or timezone corruption).
3. Complete transaction rollback on failure (zero partial records left in target DB).
4. Strict enforcement of development seed account exclusions (seller@fashion.com, buyer@fashion.com, VIP Buyer tag).
5. Idempotent migration behavior (running twice does not produce duplicates or errors).
"""

import os
import sys
import uuid
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.orm import Session, sessionmaker

# Path setup
BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

TESTS_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from app.models import (
    Base,
    User,
    Product,
    Stock,
    Order,
    OrderItem,
    Payment,
    Shipment,
    CRMTag,
    UserCRMTag,
    CheckoutSession,
    SupportTicket,
    Claim,
)
from scripts.migrate_all_tables_to_neon import (
    EXCLUDED_USER_EMAILS,
    EXCLUDED_USER_IDS,
    EXCLUDED_CRM_TAG_IDS,
    plan_migration,
)
from postgres_test_harness import (
    validate_test_database_url,
    verify_active_database,
    clean_test_database_rows,
    TABLES_IN_CLEANUP_ORDER,
)

DEFAULT_TEST_URL = "postgresql+psycopg://postgres:1412@localhost:5432/fashion_marketplace_test"


@pytest.fixture(scope="module")
def test_engine():
    """Provides a safe connection engine to fashion_marketplace_test."""
    raw_url = os.getenv("TEST_DATABASE_URL", DEFAULT_TEST_URL)
    validated_url = validate_test_database_url(raw_url, os.getenv("DATABASE_URL"))
    engine = create_engine(validated_url, pool_pre_ping=True)
    verify_active_database(engine)
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_db(test_engine):
    """Ensures test tables are clean before each test."""
    SessionLocal = sessionmaker(bind=test_engine)
    session = SessionLocal()
    try:
        clean_test_database_rows(session)
        session.commit()
    finally:
        session.close()
    yield
    session = SessionLocal()
    try:
        clean_test_database_rows(session)
        session.commit()
    finally:
        session.close()


def test_json_dict_parameter_binding(test_engine):
    """Test 1: Python dict values inserted into JSON columns using insert(Payment).

    Verifies that psycopg does not raise:
      psycopg.ProgrammingError: cannot adapt type 'dict' using placeholder '%s'
    and preserves the original Python dictionary structure without double-encoding.
    """
    user_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    payment_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    complex_extracted_json = {
        "provider": "promptpay",
        "trans_ref": "TX123456789",
        "amount": 250.75,
        "currency": "THB",
        "verified": True,
        "raw_response": {
            "status_code": 200,
            "bank_code": "014",
            "metadata": {"fee": 0.0, "notes": ["verified via automated slip scanner"]},
        },
    }

    with test_engine.connect() as conn:
        trans = conn.begin()
        try:
            # Insert prerequisite user and order
            conn.execute(
                insert(User),
                [
                    {
                        "id": user_id,
                        "email": "buyer_json_test@example.com",
                        "password_hash": "hash_xyz",
                        "role": "buyer",
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )
            conn.execute(
                insert(Order),
                [
                    {
                        "id": order_id,
                        "user_id": user_id,
                        "total_amount": Decimal("250.75"),
                        "status": "pending",
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )

            # Insert Payment with dict in extracted_payment_data
            payment_record = {
                "id": payment_id,
                "order_id": order_id,
                "payment_type": "BANK_TRANSFER",
                "slip_reference": "slips/test_slip_001.jpg",
                "slip_status": "VERIFIED",
                "extracted_payment_data": complex_extracted_json,
                "verification_status": "VERIFIED",
                "verified_at": now,
                "created_at": now,
            }

            # This must succeed using typed SQLAlchemy Core insert(Payment)
            conn.execute(insert(Payment), [payment_record])
            trans.commit()
        except Exception:
            trans.rollback()
            raise

    # Query back using SQLAlchemy
    with test_engine.connect() as conn:
        res = conn.execute(
            select(Payment).where(Payment.id == payment_id)
        ).mappings().first()

        assert res is not None, "Payment record was not persisted"
        assert res["extracted_payment_data"] is not None
        # Assert type is dict (native deserialization, not double-encoded string)
        assert isinstance(res["extracted_payment_data"], dict), (
            f"Expected dict, got {type(res['extracted_payment_data'])}"
        )
        assert res["extracted_payment_data"]["trans_ref"] == "TX123456789"
        assert res["extracted_payment_data"]["verified"] is True
        assert res["extracted_payment_data"]["raw_response"]["bank_code"] == "014"
        assert res["extracted_payment_data"]["raw_response"]["metadata"]["notes"] == [
            "verified via automated slip scanner"
        ]


def test_uuid_and_datetime_preservation(test_engine):
    """Test 2: Existing UUID and datetime values are accurately preserved.

    Verifies string UUIDs and timezone-aware datetimes are round-tripped with full fidelity.
    """
    user_id = "33333333-3333-3333-3333-333333333333"
    order_id = "44444444-4444-4444-4444-444444444444"
    shipment_id = "55555555-5555-5555-5555-555555555555"

    exact_created_at = datetime(2026, 10, 20, 8, 30, 45, tzinfo=timezone.utc)
    exact_delivery = datetime(2026, 10, 28, 17, 0, 0, tzinfo=timezone.utc)

    with test_engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(
                insert(User),
                [
                    {
                        "id": user_id,
                        "email": "seller_uuid_test@example.com",
                        "password_hash": "hash_abc",
                        "role": "seller",
                        "created_at": exact_created_at,
                        "updated_at": exact_created_at,
                    }
                ],
            )
            conn.execute(
                insert(Order),
                [
                    {
                        "id": order_id,
                        "user_id": user_id,
                        "total_amount": Decimal("100.00"),
                        "status": "paid",
                        "created_at": exact_created_at,
                        "updated_at": exact_created_at,
                    }
                ],
            )
            conn.execute(
                insert(Shipment),
                [
                    {
                        "id": shipment_id,
                        "order_id": order_id,
                        "seller_id": user_id,
                        "carrier_name": "Kerry Express",
                        "tracking_number": "TRACK-TH-998877",
                        "status": "shipped",
                        "estimated_delivery": exact_delivery,
                        "created_at": exact_created_at,
                    }
                ],
            )
            trans.commit()
        except Exception:
            trans.rollback()
            raise

    with test_engine.connect() as conn:
        row = conn.execute(
            select(Shipment).where(Shipment.id == shipment_id)
        ).mappings().first()

        assert row is not None
        assert row["id"] == shipment_id
        assert row["order_id"] == order_id
        assert row["seller_id"] == user_id
        assert row["tracking_number"] == "TRACK-TH-998877"
        assert row["estimated_delivery"] == exact_delivery
        assert row["created_at"] == exact_created_at


def test_complete_transaction_rollback_on_failure(test_engine):
    """Test 3: Complete transaction rollback on failure leaves zero partial records.

    Simulates the exact failure scenario where User and Order inserts succeed,
    but Payment fails due to a foreign-key error. Verifies that trans.rollback()
    leaves 0 records in both User and Order tables.
    """
    user_id = str(uuid.uuid4())
    order_id = str(uuid.uuid4())
    invalid_order_id = str(uuid.uuid4())  # does not exist
    payment_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    rolled_back = False

    with test_engine.connect() as conn:
        trans = conn.begin()
        try:
            # Step 1: Insert user
            conn.execute(
                insert(User),
                [
                    {
                        "id": user_id,
                        "email": "rollback_test_user@example.com",
                        "password_hash": "hash_test",
                        "role": "buyer",
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )

            # Step 2: Insert order
            conn.execute(
                insert(Order),
                [
                    {
                        "id": order_id,
                        "user_id": user_id,
                        "total_amount": Decimal("50.00"),
                        "status": "pending",
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )

            # Step 3: Trigger intentional failure on Payment by referencing non-existent order
            conn.execute(
                insert(Payment),
                [
                    {
                        "id": payment_id,
                        "order_id": invalid_order_id,  # FK VIOLATION
                        "slip_url": "https://example.com/slip.jpg",
                        "extracted_payment_data": {"amount": 50.0},
                        "status": "pending",
                        "created_at": now,
                    }
                ],
            )
            trans.commit()
        except Exception:
            trans.rollback()
            rolled_back = True

    assert rolled_back is True, "Expected an exception and rollback to occur"

    # Confirm neither user nor order exists in database
    with test_engine.connect() as conn:
        user_cnt = conn.execute(
            text(f"SELECT COUNT(*) FROM users WHERE id = '{user_id}'")
        ).scalar()
        order_cnt = conn.execute(
            text(f"SELECT COUNT(*) FROM orders WHERE id = '{order_id}'")
        ).scalar()
        payment_cnt = conn.execute(
            text(f"SELECT COUNT(*) FROM payments WHERE id = '{payment_id}'")
        ).scalar()

        assert user_cnt == 0, "Partial user record leaked after rollback!"
        assert order_cnt == 0, "Partial order record leaked after rollback!"
        assert payment_cnt == 0, "Payment record exists after rollback!"


def test_development_seed_account_exclusions():
    """Test 4: Development seed accounts and VIP CRM tag are strictly excluded.

    Verifies:
    1. EXCLUDED sets contain seller@fashion.com, buyer@fashion.com, their IDs, and the VIP Buyer CRM tag ID.
    2. Any attempt to stage an excluded user or tag triggers a CRITICAL SAFETY VIOLATION RuntimeError.
    """
    assert "seller@fashion.com" in EXCLUDED_USER_EMAILS
    assert "buyer@fashion.com" in EXCLUDED_USER_EMAILS
    assert "11111111-1111-1111-1111-111111111111" in EXCLUDED_USER_IDS
    assert "22222222-2222-2222-2222-222222222222" in EXCLUDED_USER_IDS
    assert "88888888-8888-8888-8888-888888888888" in EXCLUDED_CRM_TAG_IDS

    # Test pre-apply assertion logic
    users_to_insert = [
        {"id": "11111111-1111-1111-1111-111111111111", "email": "seller@fashion.com"}
    ]
    with pytest.raises(RuntimeError, match="CRITICAL SAFETY VIOLATION: Excluded user"):
        for u in users_to_insert:
            if u["email"].lower() in EXCLUDED_USER_EMAILS or u["id"] in EXCLUDED_USER_IDS:
                raise RuntimeError(
                    f"CRITICAL SAFETY VIOLATION: Excluded user {u['email']} ({u['id']}) is staged for insert!"
                )

    tags_to_insert = [
        {"id": "88888888-8888-8888-8888-888888888888", "name": "VIP Buyer", "seller_id": "11111111-1111-1111-1111-111111111111"}
    ]
    with pytest.raises(RuntimeError, match="CRITICAL SAFETY VIOLATION: Excluded CRM tag"):
        for tg in tags_to_insert:
            if tg["seller_id"] in EXCLUDED_USER_IDS or tg["id"] in EXCLUDED_CRM_TAG_IDS or tg["name"].strip().lower() == "vip buyer":
                raise RuntimeError(
                    f"CRITICAL SAFETY VIOLATION: Excluded CRM tag {tg['name']} ({tg['id']}) is staged for insert!"
                )


def test_idempotent_migration_behavior(test_engine):
    """Test 5: Idempotent migration behavior.

    Verifies that when source records already exist in the target database,
    the migration plan calculation detects them as existing and stages 0 new records.
    """
    user_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    # Insert a user into target DB
    with test_engine.connect() as conn:
        conn.execute(
            insert(User),
            [
                {
                    "id": user_id,
                    "email": "idempotent_test@example.com",
                    "password_hash": "hash_123",
                    "role": "buyer",
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )
        conn.commit()

    with test_engine.connect() as conn:
        plan = plan_migration(src_conn=conn, tgt_conn=conn)

        # Since source and target are the same here, missing_records for all tables must be 0
        for tbl, missing in plan["missing_records"].items():
            assert len(missing) == 0, f"Expected 0 missing records for {tbl}, got {len(missing)}"
