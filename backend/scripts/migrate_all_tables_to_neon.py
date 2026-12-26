"""Full Database Migration Script: Local PostgreSQL -> Neon PostgreSQL (All 12 Tables).

Transfers all missing business data from local development PostgreSQL to Neon Production:
  - Users (buyers and sellers, excluding development seed accounts)
  - Products
  - Stocks (variant SKU inventory)
  - Orders
  - Order Items
  - Payments
  - Shipments
  - Checkout Sessions
  - Support Tickets
  - Claims
  - CRM Tags (excluding seed tags)
  - User CRM Tags

Policy Enforcement:
  - Development seed accounts (`seller@fashion.com`, `buyer@fashion.com`) and their
    dependent records (e.g. "VIP Buyer" CRM tag) are STRICTLY EXCLUDED.
  - Exclusions are hardcoded and enforced in both DRY-RUN and --apply modes.
  - Final pre-apply safety assertions block execution if any excluded record is staged.

Safety & Invariants:
  - Defaults to DRY-RUN mode (read-only preview; no writes unless --apply is passed).
  - Preserves existing Neon records (never truncates or overwrites).
  - Preserves UUID primary keys and referential integrity across all dependent tables.
  - Dynamically remaps foreign keys if any parent record already exists under a mapped ID.
  - Fully atomic: executes inside a single database transaction; rolls back on any error.
  - Masks credentials in all logs and outputs.
  - Synchronizes sequences where applicable.
"""

import argparse
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

# Ensure backend directory is in sys.path
BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Reconfigure stdout/stderr to UTF-8 on Windows
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import Engine, Connection

from app.config import settings
from app.models import (
    User,
    Product,
    Stock,
    CRMTag,
    UserCRMTag,
    Order,
    OrderItem,
    Payment,
    Shipment,
    CheckoutSession,
    SupportTicket,
    Claim,
)

ALL_TABLES_IN_MIGRATION_ORDER = [
    "users",
    "products",
    "stocks",
    "crm_tags",
    "user_crm_tags",
    "orders",
    "order_items",
    "payments",
    "shipments",
    "checkout_sessions",
    "support_tickets",
    "claims",
]

# Development seed accounts and dependent records STRICTLY EXCLUDED from production
EXCLUDED_USER_EMAILS: Set[str] = {
    "seller@fashion.com",
    "buyer@fashion.com",
}
EXCLUDED_USER_IDS: Set[str] = {
    "11111111-1111-1111-1111-111111111111",
    "22222222-2222-2222-2222-222222222222",
}
EXCLUDED_CRM_TAG_IDS: Set[str] = {
    "88888888-8888-8888-8888-888888888888",
}


def mask_connection_url(url: str) -> str:
    """Mask credentials in database connection URLs for safe logging."""
    if not url:
        return "<empty>"
    return re.sub(r"://([^:@\s]+):([^@\s]+)@", r"://\1:****@", url)


def is_same_database(url1: str, url2: str) -> bool:
    """Check if two connection strings target the exact same database."""
    try:
        p1 = urlparse(url1)
        p2 = urlparse(url2)
        h1 = (p1.hostname or "").lower()
        h2 = (p2.hostname or "").lower()
        port1 = p1.port or 5432
        port2 = p2.port or 5432
        path1 = (p1.path or "").strip("/").lower()
        path2 = (p2.path or "").strip("/").lower()
        return bool(h1 and h2 and h1 == h2 and port1 == port2 and path1 == path2)
    except Exception:
        return url1.strip().lower() == url2.strip().lower()


def get_target_url(cli_target: Optional[str]) -> str:
    """Resolve target Neon database URL from CLI or environment variables."""
    if cli_target and cli_target.strip():
        return cli_target.strip()
    return (
        os.getenv("NEON_DATABASE_URL")
        or os.getenv("TARGET_DATABASE_URL")
        or os.getenv("PROD_DATABASE_URL")
        or ""
    ).strip()


def inspect_table_counts(conn: Connection, db_label: str) -> Dict[str, int]:
    """Get row counts for all 12 tables."""
    counts = {}
    for table in ALL_TABLES_IN_MIGRATION_ORDER:
        try:
            res = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            counts[table] = int(res or 0)
        except Exception:
            counts[table] = -1
    return counts


def sync_sequences(conn: Connection, tables: List[str]) -> List[str]:
    """Synchronize PostgreSQL serial sequences if any exist on the tables."""
    synced = []
    for table in tables:
        try:
            seq_row = conn.execute(
                text(f"SELECT pg_get_serial_sequence('{table}', 'id')")
            ).scalar()
            if seq_row:
                conn.execute(
                    text(f"SELECT setval('{seq_row}', COALESCE((SELECT MAX(id) FROM {table}), 1))")
                )
                synced.append(f"{table} ({seq_row})")
        except Exception:
            pass
    return synced


def plan_migration(
    src_conn: Connection,
    tgt_conn: Connection,
) -> Dict[str, Any]:
    """Analyze source and target databases, filtering out development seed accounts."""
    plan = {
        "existing_target": {},
        "missing_records": {},
        "excluded_records": {tbl: [] for tbl in ALL_TABLES_IN_MIGRATION_ORDER},
        "id_maps": {
            "users": {},
            "products": {},
            "stocks": {},
            "orders": {},
            "crm_tags": {},
        },
    }

    # 1. USERS
    src_users = src_conn.execute(
        text("SELECT id, email, password_hash, role, name, store_name, created_at, updated_at FROM users")
    ).mappings().all()
    tgt_users = tgt_conn.execute(
        text("SELECT id, email FROM users")
    ).mappings().all()

    tgt_user_by_email = {u["email"].lower(): u for u in tgt_users}
    tgt_user_by_id = {u["id"]: u for u in tgt_users}
    plan["existing_target"]["users"] = list(tgt_users)

    missing_users = []
    for u in src_users:
        # Check seed account exclusion policy
        if u["email"].lower() in EXCLUDED_USER_EMAILS or u["id"] in EXCLUDED_USER_IDS:
            plan["excluded_records"]["users"].append({
                "id": u["id"],
                "email": u["email"],
                "role": u["role"],
                "reason": "Development seed account excluded per policy",
            })
            continue

        existing = tgt_user_by_id.get(u["id"]) or tgt_user_by_email.get(u["email"].lower())
        if existing:
            plan["id_maps"]["users"][u["id"]] = existing["id"]
        else:
            missing_users.append(dict(u))
            plan["id_maps"]["users"][u["id"]] = u["id"]
    plan["missing_records"]["users"] = missing_users

    # 2. PRODUCTS
    src_prods = src_conn.execute(
        text("SELECT id, name, description, price, stock_quantity, category, seller_id, image_url, color, is_active FROM products")
    ).mappings().all()
    tgt_prods = tgt_conn.execute(
        text("SELECT id, name, seller_id FROM products")
    ).mappings().all()

    tgt_prod_by_id = {p["id"]: p for p in tgt_prods}
    plan["existing_target"]["products"] = list(tgt_prods)
    missing_prods = []
    for p in src_prods:
        # Check if seller is an excluded seed account
        if p["seller_id"] in EXCLUDED_USER_IDS:
            plan["excluded_records"]["products"].append({
                "id": p["id"],
                "name": p["name"],
                "seller_id": p["seller_id"],
                "reason": "Belongs to excluded development seed account",
            })
            continue

        if p["id"] in tgt_prod_by_id:
            plan["id_maps"]["products"][p["id"]] = p["id"]
        else:
            mapped_p = dict(p)
            mapped_p["seller_id"] = plan["id_maps"]["users"].get(p["seller_id"], p["seller_id"])
            missing_prods.append(mapped_p)
            plan["id_maps"]["products"][p["id"]] = p["id"]
    plan["missing_records"]["products"] = missing_prods

    # 3. STOCKS
    src_stocks = src_conn.execute(
        text("SELECT id, product_id, variant_key, available_quantity, updated_at FROM stocks")
    ).mappings().all()
    tgt_stocks = tgt_conn.execute(
        text("SELECT id, product_id, variant_key FROM stocks")
    ).mappings().all()

    tgt_stock_by_key = {(s["product_id"], s["variant_key"]): s for s in tgt_stocks}
    tgt_stock_by_id = {s["id"]: s for s in tgt_stocks}
    plan["existing_target"]["stocks"] = list(tgt_stocks)
    missing_stocks = []
    for st in src_stocks:
        if st["product_id"] not in plan["id_maps"]["products"]:
            plan["excluded_records"]["stocks"].append({
                "id": st["id"],
                "product_id": st["product_id"],
                "variant_key": st["variant_key"],
                "reason": "Parent product excluded",
            })
            continue

        mapped_prod_id = plan["id_maps"]["products"].get(st["product_id"], st["product_id"])
        existing = tgt_stock_by_id.get(st["id"]) or tgt_stock_by_key.get((mapped_prod_id, st["variant_key"]))
        if existing:
            plan["id_maps"]["stocks"][st["id"]] = existing["id"]
        else:
            mapped_st = dict(st)
            mapped_st["product_id"] = mapped_prod_id
            missing_stocks.append(mapped_st)
            plan["id_maps"]["stocks"][st["id"]] = st["id"]
    plan["missing_records"]["stocks"] = missing_stocks

    # 4. CRM TAGS
    src_tags = src_conn.execute(
        text("SELECT id, seller_id, name, created_at FROM crm_tags")
    ).mappings().all()
    tgt_tags = tgt_conn.execute(
        text("SELECT id, seller_id, name FROM crm_tags")
    ).mappings().all()

    tgt_tag_by_key = {(t["seller_id"], t["name"].lower()): t for t in tgt_tags}
    tgt_tag_by_id = {t["id"]: t for t in tgt_tags}
    plan["existing_target"]["crm_tags"] = list(tgt_tags)
    missing_tags = []
    for tg in src_tags:
        # Exclude if seller is excluded seed account or tag is VIP Buyer
        if (
            tg["seller_id"] in EXCLUDED_USER_IDS
            or tg["id"] in EXCLUDED_CRM_TAG_IDS
            or tg["name"].strip().lower() == "vip buyer"
        ):
            plan["excluded_records"]["crm_tags"].append({
                "id": tg["id"],
                "seller_id": tg["seller_id"],
                "name": tg["name"],
                "reason": "Dependent on excluded development seed account",
            })
            continue

        mapped_seller_id = plan["id_maps"]["users"].get(tg["seller_id"])
        if not mapped_seller_id:
            plan["excluded_records"]["crm_tags"].append({
                "id": tg["id"],
                "seller_id": tg["seller_id"],
                "name": tg["name"],
                "reason": "Orphaned CRM tag (seller not in target)",
            })
            continue

        existing = tgt_tag_by_id.get(tg["id"]) or tgt_tag_by_key.get((mapped_seller_id, tg["name"].lower()))
        if existing:
            plan["id_maps"]["crm_tags"][tg["id"]] = existing["id"]
        else:
            mapped_tg = dict(tg)
            mapped_tg["seller_id"] = mapped_seller_id
            missing_tags.append(mapped_tg)
            plan["id_maps"]["crm_tags"][tg["id"]] = tg["id"]
    plan["missing_records"]["crm_tags"] = missing_tags

    # 5. USER CRM TAGS
    src_user_tags = src_conn.execute(
        text("SELECT id, user_id, tag_id, created_at FROM user_crm_tags")
    ).mappings().all()
    tgt_user_tags = tgt_conn.execute(
        text("SELECT id, user_id, tag_id FROM user_crm_tags")
    ).mappings().all()

    tgt_user_tag_by_key = {(ut["user_id"], ut["tag_id"]): ut for ut in tgt_user_tags}
    plan["existing_target"]["user_crm_tags"] = list(tgt_user_tags)
    missing_user_tags = []
    for ut in src_user_tags:
        if (
            ut["user_id"] in EXCLUDED_USER_IDS
            or ut["tag_id"] in EXCLUDED_CRM_TAG_IDS
            or ut["user_id"] not in plan["id_maps"]["users"]
            or ut["tag_id"] not in plan["id_maps"]["crm_tags"]
        ):
            plan["excluded_records"]["user_crm_tags"].append({
                "id": ut["id"],
                "user_id": ut["user_id"],
                "tag_id": ut["tag_id"],
                "reason": "Dependent on excluded seed account or tag",
            })
            continue

        mapped_u = plan["id_maps"]["users"][ut["user_id"]]
        mapped_t = plan["id_maps"]["crm_tags"][ut["tag_id"]]
        if (mapped_u, mapped_t) not in tgt_user_tag_by_key:
            mapped_ut = dict(ut)
            mapped_ut["user_id"] = mapped_u
            mapped_ut["tag_id"] = mapped_t
            missing_user_tags.append(mapped_ut)
    plan["missing_records"]["user_crm_tags"] = missing_user_tags

    # 6. ORDERS
    src_orders = src_conn.execute(
        text("SELECT id, user_id, status, total_amount, created_at, updated_at FROM orders")
    ).mappings().all()
    tgt_orders = tgt_conn.execute(
        text("SELECT id, user_id, status FROM orders")
    ).mappings().all()

    tgt_order_by_id = {o["id"]: o for o in tgt_orders}
    plan["existing_target"]["orders"] = list(tgt_orders)
    missing_orders = []
    for o in src_orders:
        if o["user_id"] in EXCLUDED_USER_IDS or o["user_id"] not in plan["id_maps"]["users"]:
            plan["excluded_records"]["orders"].append({
                "id": o["id"],
                "user_id": o["user_id"],
                "reason": "Belongs to excluded development seed account",
            })
            continue

        if o["id"] in tgt_order_by_id:
            plan["id_maps"]["orders"][o["id"]] = o["id"]
        else:
            mapped_o = dict(o)
            mapped_o["user_id"] = plan["id_maps"]["users"][o["user_id"]]
            missing_orders.append(mapped_o)
            plan["id_maps"]["orders"][o["id"]] = o["id"]
    plan["missing_records"]["orders"] = missing_orders

    # 7. ORDER ITEMS
    src_items = src_conn.execute(
        text("SELECT id, order_id, product_id, stock_id, variant_key, quantity, unit_price FROM order_items")
    ).mappings().all()
    tgt_items = tgt_conn.execute(
        text("SELECT id, order_id FROM order_items")
    ).mappings().all()

    tgt_item_by_id = {it["id"]: it for it in tgt_items}
    plan["existing_target"]["order_items"] = list(tgt_items)
    missing_items = []
    for it in src_items:
        if it["order_id"] not in plan["id_maps"]["orders"]:
            plan["excluded_records"]["order_items"].append({
                "id": it["id"],
                "order_id": it["order_id"],
                "reason": "Parent order excluded",
            })
            continue

        if it["id"] not in tgt_item_by_id:
            mapped_it = dict(it)
            mapped_it["order_id"] = plan["id_maps"]["orders"][it["order_id"]]
            mapped_it["product_id"] = plan["id_maps"]["products"].get(it["product_id"], it["product_id"])
            mapped_it["stock_id"] = plan["id_maps"]["stocks"].get(it["stock_id"], it["stock_id"])
            missing_items.append(mapped_it)
    plan["missing_records"]["order_items"] = missing_items

    # 8. PAYMENTS
    src_payments = src_conn.execute(
        text("SELECT id, order_id, payment_type, slip_reference, slip_status, extracted_payment_data, verification_status, verification_reference, verified_at, created_at FROM payments")
    ).mappings().all()
    tgt_payments = tgt_conn.execute(
        text("SELECT id, order_id FROM payments")
    ).mappings().all()

    tgt_payment_by_id = {p["id"]: p for p in tgt_payments}
    plan["existing_target"]["payments"] = list(tgt_payments)
    missing_payments = []
    for p in src_payments:
        if p["order_id"] not in plan["id_maps"]["orders"]:
            plan["excluded_records"]["payments"].append({
                "id": p["id"],
                "order_id": p["order_id"],
                "reason": "Parent order excluded",
            })
            continue

        if p["id"] not in tgt_payment_by_id:
            mapped_p = dict(p)
            mapped_p["order_id"] = plan["id_maps"]["orders"][p["order_id"]]
            missing_payments.append(mapped_p)
    plan["missing_records"]["payments"] = missing_payments

    # 9. SHIPMENTS
    src_shipments = src_conn.execute(
        text("SELECT id, order_id, seller_id, carrier_name, tracking_number, status, estimated_delivery, created_at FROM shipments")
    ).mappings().all()
    tgt_shipments = tgt_conn.execute(
        text("SELECT id, order_id, seller_id FROM shipments")
    ).mappings().all()

    tgt_shipment_by_key = {(s["order_id"], s["seller_id"]): s for s in tgt_shipments}
    tgt_shipment_by_id = {s["id"]: s for s in tgt_shipments}
    plan["existing_target"]["shipments"] = list(tgt_shipments)
    missing_shipments = []
    for s in src_shipments:
        if s["order_id"] not in plan["id_maps"]["orders"] or s["seller_id"] in EXCLUDED_USER_IDS:
            plan["excluded_records"]["shipments"].append({
                "id": s["id"],
                "order_id": s["order_id"],
                "seller_id": s["seller_id"],
                "reason": "Parent order or seller excluded",
            })
            continue

        mapped_order_id = plan["id_maps"]["orders"][s["order_id"]]
        mapped_seller_id = plan["id_maps"]["users"].get(s["seller_id"], s["seller_id"]) if s["seller_id"] else None
        existing = tgt_shipment_by_id.get(s["id"]) or tgt_shipment_by_key.get((mapped_order_id, mapped_seller_id))
        if not existing:
            mapped_s = dict(s)
            mapped_s["order_id"] = mapped_order_id
            mapped_s["seller_id"] = mapped_seller_id
            missing_shipments.append(mapped_s)
    plan["missing_records"]["shipments"] = missing_shipments

    # 10. CHECKOUT SESSIONS
    src_sessions = src_conn.execute(
        text("SELECT id, token_hash, user_id, product_id, stock_id, variant_key, quantity, expires_at, status FROM checkout_sessions")
    ).mappings().all()
    tgt_sessions = tgt_conn.execute(
        text("SELECT id, token_hash FROM checkout_sessions")
    ).mappings().all()
    tgt_session_by_token = {cs["token_hash"]: cs for cs in tgt_sessions}
    missing_sessions = []
    for cs in src_sessions:
        if cs["user_id"] in EXCLUDED_USER_IDS or cs["user_id"] not in plan["id_maps"]["users"]:
            plan["excluded_records"]["checkout_sessions"].append({
                "id": cs["id"],
                "user_id": cs["user_id"],
                "reason": "Belongs to excluded user",
            })
            continue

        if cs["token_hash"] not in tgt_session_by_token:
            mapped_cs = dict(cs)
            mapped_cs["user_id"] = plan["id_maps"]["users"][cs["user_id"]]
            mapped_cs["product_id"] = plan["id_maps"]["products"].get(cs["product_id"], cs["product_id"])
            mapped_cs["stock_id"] = plan["id_maps"]["stocks"].get(cs["stock_id"], cs["stock_id"])
            missing_sessions.append(mapped_cs)
    plan["missing_records"]["checkout_sessions"] = missing_sessions

    # 11. SUPPORT TICKETS
    src_tickets = src_conn.execute(
        text("SELECT id, order_id, user_id, type, status, created_at, assigned_to FROM support_tickets")
    ).mappings().all()
    tgt_tickets = tgt_conn.execute(
        text("SELECT id FROM support_tickets")
    ).mappings().all()
    tgt_ticket_by_id = {tk["id"]: tk for tk in tgt_tickets}
    missing_tickets = []
    for tk in src_tickets:
        if (
            tk["user_id"] in EXCLUDED_USER_IDS
            or tk["order_id"] not in plan["id_maps"]["orders"]
            or tk["user_id"] not in plan["id_maps"]["users"]
        ):
            plan["excluded_records"]["support_tickets"].append({
                "id": tk["id"],
                "user_id": tk["user_id"],
                "reason": "Belongs to excluded user or order",
            })
            continue

        if tk["id"] not in tgt_ticket_by_id:
            mapped_tk = dict(tk)
            mapped_tk["order_id"] = plan["id_maps"]["orders"][tk["order_id"]]
            mapped_tk["user_id"] = plan["id_maps"]["users"][tk["user_id"]]
            missing_tickets.append(mapped_tk)
    plan["missing_records"]["support_tickets"] = missing_tickets

    # 12. CLAIMS
    src_claims = src_conn.execute(
        text("SELECT id, order_id, buyer_id, seller_id, reason, status, submitted_at, reviewed_at, ai_recommendation FROM claims")
    ).mappings().all()
    tgt_claims = tgt_conn.execute(
        text("SELECT id FROM claims")
    ).mappings().all()
    tgt_claim_by_id = {cl["id"]: cl for cl in tgt_claims}
    missing_claims = []
    for cl in src_claims:
        if (
            cl["buyer_id"] in EXCLUDED_USER_IDS
            or cl["seller_id"] in EXCLUDED_USER_IDS
            or cl["order_id"] not in plan["id_maps"]["orders"]
        ):
            plan["excluded_records"]["claims"].append({
                "id": cl["id"],
                "order_id": cl["order_id"],
                "reason": "Belongs to excluded user or order",
            })
            continue

        if cl["id"] not in tgt_claim_by_id:
            mapped_cl = dict(cl)
            mapped_cl["order_id"] = plan["id_maps"]["orders"][cl["order_id"]]
            mapped_cl["buyer_id"] = plan["id_maps"]["users"].get(cl["buyer_id"], cl["buyer_id"])
            mapped_cl["seller_id"] = plan["id_maps"]["users"].get(cl["seller_id"], cl["seller_id"])
            missing_claims.append(mapped_cl)
    plan["missing_records"]["claims"] = missing_claims

    return plan


def run_full_migration(
    source_url: str,
    target_url: str,
    apply_changes: bool = False,
) -> int:
    """Run full migration across all 12 tables with enforced seed exclusions."""
    print("=" * 75)
    print("CLOTHIFY MARKETPLACE: COMPLETE 12-TABLE POSTGRESQL MIGRATION")
    print("Policy: Development Seed Accounts EXCLUDED (seller@fashion.com, buyer@fashion.com)")
    print(f"Mode: {'*** LIVE APPLY (DATABASE WRITES ENABLED) ***' if apply_changes else '[DRY-RUN PREVIEW - READ ONLY - NO WRITES]'}")
    print("=" * 75)

    if not source_url:
        print("[ERROR] Source database URL is not configured.", file=sys.stderr)
        return 1

    if not target_url:
        print("\n[ERROR] Target Neon database URL is missing!", file=sys.stderr)
        print("Please supply via flag: --target-url \"<neon-url>\"", file=sys.stderr)
        print("Or set env var: NEON_DATABASE_URL", file=sys.stderr)
        return 1

    if is_same_database(source_url, target_url):
        print(f"[FATAL] Source and target URLs point to the same database: {mask_connection_url(source_url)}", file=sys.stderr)
        return 1

    print(f"Source Database: {mask_connection_url(source_url)}")
    print(f"Target Database: {mask_connection_url(target_url)}")

    src_engine = create_engine(source_url)
    tgt_engine = create_engine(target_url)

    # Pre-flight Connectivity & Table Counts
    try:
        with src_engine.connect() as src_conn, tgt_engine.connect() as tgt_conn:
            print("\n[1/4] Pre-flight Row Counts:")
            src_counts = inspect_table_counts(src_conn, "Local")
            tgt_counts = inspect_table_counts(tgt_conn, "Neon")

            print(f"{'Table Name':<20} {'Local Dev':<12} {'Neon Prod':<12}")
            print("-" * 46)
            for tbl in ALL_TABLES_IN_MIGRATION_ORDER:
                print(f"{tbl:<20} {src_counts.get(tbl, 0):<12} {tgt_counts.get(tbl, 0):<12}")

            print("\n[2/4] Planning Migration with Seed Account Filtering:")
            plan = plan_migration(src_conn, tgt_conn)

            print("\n[2.5/4] Development Seed Account Exclusions (Strictly Enforced):")
            total_excluded = 0
            for tbl in ALL_TABLES_IN_MIGRATION_ORDER:
                excl = plan["excluded_records"].get(tbl, [])
                if excl:
                    total_excluded += len(excl)
                    print(f"  - {tbl.upper()} ({len(excl)} excluded):")
                    for r in excl:
                        desc = r.get("email") or r.get("name") or r.get("id")
                        print(f"      * [{r['id']}] {desc} — Reason: {r['reason']}")
            if total_excluded == 0:
                print("  - Zero seed records found to exclude.")

            print("\n--- Valid Records Staged for Migration ---")
            print(f"{'Table Name':<20} {'Missing / Staged':<20}")
            print("-" * 42)
            total_staged = 0
            for tbl in ALL_TABLES_IN_MIGRATION_ORDER:
                missing_cnt = len(plan["missing_records"].get(tbl, []))
                total_staged += missing_cnt
                print(f"{tbl:<20} {missing_cnt:<20}")
            print("-" * 42)
            print(f"{'TOTAL NEW RECORDS':<20} {total_staged:<20}")

            if not apply_changes:
                print("\n[3/4] Dry-run Simulation Details:")
                for tbl in ALL_TABLES_IN_MIGRATION_ORDER:
                    records = plan["missing_records"].get(tbl, [])
                    if records:
                        print(f"\n--- {tbl.upper()} ({len(records)} records) ---")
                        for r in records[:5]:
                            safe_items = []
                            for k, v in r.items():
                                if "password" in k:
                                    safe_items.append(f"{k}='***'")
                                elif isinstance(v, str):
                                    v_clean = v.encode("ascii", "replace").decode("ascii")
                                    v_short = (v_clean[:35] + '...') if len(v_clean) > 35 else v_clean
                                    safe_items.append(f"{k}='{v_short}'")
                                else:
                                    safe_items.append(f"{k}={v}")
                            print(f"  + {', '.join(safe_items)}")
                        if len(records) > 5:
                            print(f"  ... and {len(records) - 5} more")

                print("\n[4/4] Expected Neon Row Counts After Migration:")
                print(f"{'Table Name':<20} {'Current Neon':<15} {'Delta':<10} {'Projected Neon':<15}")
                print("-" * 62)
                grand_projected = 0
                for tbl in ALL_TABLES_IN_MIGRATION_ORDER:
                    cur = tgt_counts.get(tbl, 0)
                    delta = len(plan["missing_records"].get(tbl, []))
                    grand_projected += (cur + delta)
                    print(f"{tbl:<20} {cur:<15} +{delta:<9} {cur + delta:<15}")
                print("-" * 62)
                print(f"{'TOTAL ALL TABLES':<20} {sum(tgt_counts.values()):<15} +{total_staged:<9} {grand_projected:<15}")

                print("\n" + "=" * 75)
                print("[DRY-RUN COMPLETE] No writes were performed to Neon Production.")
                print(f"Seed accounts ({len(EXCLUDED_USER_EMAILS)} users, {len(EXCLUDED_CRM_TAG_IDS)} tags) were successfully filtered out.")
                print(f"Staged for live apply: {total_staged} records across all 12 tables.")
                print("To apply this migration, run with the --apply flag after approval.")
                print("=" * 75)
                return 0

            # LIVE APPLY BLOCK WITH HARDENED PRE-APPLY ASSERTIONS
            print("\n[3/4] Executing Live Migration in a Single Atomic Transaction...")
            users_to_insert = plan["missing_records"].get("users", [])
            prods_to_insert = plan["missing_records"].get("products", [])
            stocks_to_insert = plan["missing_records"].get("stocks", [])
            tags_to_insert = plan["missing_records"].get("crm_tags", [])
            ut_to_insert = plan["missing_records"].get("user_crm_tags", [])
            orders_to_insert = plan["missing_records"].get("orders", [])
            items_to_insert = plan["missing_records"].get("order_items", [])
            pay_to_insert = plan["missing_records"].get("payments", [])
            ship_to_insert = plan["missing_records"].get("shipments", [])
            cs_to_insert = plan["missing_records"].get("checkout_sessions", [])
            tk_to_insert = plan["missing_records"].get("support_tickets", [])
            cl_to_insert = plan["missing_records"].get("claims", [])

            # FINAL PRE-APPLY SAFETY ASSERTIONS (ZERO TOLERANCE FOR SEED RECORDS)
            for u in users_to_insert:
                if u["email"].lower() in EXCLUDED_USER_EMAILS or u["id"] in EXCLUDED_USER_IDS:
                    raise RuntimeError(f"CRITICAL SAFETY VIOLATION: Excluded user {u['email']} ({u['id']}) is staged for insert!")
            for tg in tags_to_insert:
                if tg["seller_id"] in EXCLUDED_USER_IDS or tg["id"] in EXCLUDED_CRM_TAG_IDS or tg["name"].strip().lower() == "vip buyer":
                    raise RuntimeError(f"CRITICAL SAFETY VIOLATION: Excluded CRM tag {tg['name']} ({tg['id']}) is staged for insert!")
            for o in orders_to_insert:
                if o["user_id"] in EXCLUDED_USER_IDS:
                    raise RuntimeError(f"CRITICAL SAFETY VIOLATION: Order {o['id']} belonging to excluded user is staged for insert!")
            for s in ship_to_insert:
                if s["seller_id"] in EXCLUDED_USER_IDS:
                    raise RuntimeError(f"CRITICAL SAFETY VIOLATION: Shipment {s['id']} for excluded seller is staged for insert!")

            with tgt_engine.connect() as live_conn:
                trans = live_conn.begin()
                try:
                    inserted_counts = {}

                    # 1. Users
                    if users_to_insert:
                        live_conn.execute(insert(User), users_to_insert)
                    inserted_counts["users"] = len(users_to_insert)

                    # 2. Products
                    if prods_to_insert:
                        live_conn.execute(insert(Product), prods_to_insert)
                    inserted_counts["products"] = len(prods_to_insert)

                    # 3. Stocks
                    if stocks_to_insert:
                        live_conn.execute(insert(Stock), stocks_to_insert)
                    inserted_counts["stocks"] = len(stocks_to_insert)

                    # 4. CRM Tags
                    if tags_to_insert:
                        live_conn.execute(insert(CRMTag), tags_to_insert)
                    inserted_counts["crm_tags"] = len(tags_to_insert)

                    # 5. User CRM Tags
                    if ut_to_insert:
                        live_conn.execute(insert(UserCRMTag), ut_to_insert)
                    inserted_counts["user_crm_tags"] = len(ut_to_insert)

                    # 6. Orders
                    if orders_to_insert:
                        live_conn.execute(insert(Order), orders_to_insert)
                    inserted_counts["orders"] = len(orders_to_insert)

                    # 7. Order Items
                    if items_to_insert:
                        live_conn.execute(insert(OrderItem), items_to_insert)
                    inserted_counts["order_items"] = len(items_to_insert)

                    # 8. Payments (Uses typed Payment.__table__ with JSON TypeEngine for extracted_payment_data)
                    if pay_to_insert:
                        live_conn.execute(insert(Payment), pay_to_insert)
                    inserted_counts["payments"] = len(pay_to_insert)

                    # 9. Shipments
                    if ship_to_insert:
                        live_conn.execute(insert(Shipment), ship_to_insert)
                    inserted_counts["shipments"] = len(ship_to_insert)

                    # 10. Checkout Sessions
                    if cs_to_insert:
                        live_conn.execute(insert(CheckoutSession), cs_to_insert)
                    inserted_counts["checkout_sessions"] = len(cs_to_insert)

                    # 11. Support Tickets
                    if tk_to_insert:
                        live_conn.execute(insert(SupportTicket), tk_to_insert)
                    inserted_counts["support_tickets"] = len(tk_to_insert)

                    # 12. Claims
                    if cl_to_insert:
                        live_conn.execute(insert(Claim), cl_to_insert)
                    inserted_counts["claims"] = len(cl_to_insert)

                    # Synchronize sequences
                    synced_seqs = sync_sequences(live_conn, ALL_TABLES_IN_MIGRATION_ORDER)

                    # Commit transaction
                    trans.commit()
                    print("\n[SUCCESS] Transaction committed successfully to Neon PostgreSQL!")

                    # Verification
                    print("\n[4/4] Post-Migration Neon Verification:")
                    new_counts = inspect_table_counts(live_conn, "Neon Post-Migrate")
                    print(f"{'Table Name':<20} {'Before':<10} {'Inserted':<10} {'After':<10}")
                    print("-" * 52)
                    for tbl in ALL_TABLES_IN_MIGRATION_ORDER:
                        print(f"{tbl:<20} {tgt_counts.get(tbl, 0):<10} {inserted_counts.get(tbl, 0):<10} {new_counts.get(tbl, 0):<10}")

                    return 0

                except Exception as e:
                    trans.rollback()
                    print(f"\n[FATAL ERROR] Migration failed during execution: {e}", file=sys.stderr)
                    print("[ROLLBACK] All changes have been completely rolled back. Neon is untouched.", file=sys.stderr)
                    return 1

    except Exception as e:
        print(f"\n[ERROR] Connection or inspection failed: {e}", file=sys.stderr)
        return 1
    finally:
        src_engine.dispose()
        tgt_engine.dispose()


def main():
    parser = argparse.ArgumentParser(
        description="Complete 12-table data migration from Local PostgreSQL to Neon Production."
    )
    parser.add_argument(
        "--source-url",
        default=settings.DATABASE_URL,
        help="Source PostgreSQL connection URL (defaults to DATABASE_URL in .env).",
    )
    parser.add_argument(
        "--target-url",
        default=None,
        help="Target Neon PostgreSQL connection URL. Can also use NEON_DATABASE_URL env var.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute database writes against target Neon database. If omitted, runs in DRY-RUN mode.",
    )
    args = parser.parse_args()

    target_url = get_target_url(args.target_url)
    exit_code = run_full_migration(
        source_url=args.source_url,
        target_url=target_url,
        apply_changes=args.apply,
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
