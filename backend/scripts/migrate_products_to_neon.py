"""Selective Product Data Migration Script: Local PostgreSQL -> Neon PostgreSQL.

Transfers:
  - 2 Seller Accounts (tiger11@gmail.com, py11@gmail.com)
  - 5 Products (Baggy Jeans, Air Jordan 1, Ralph Lauren Polo, Bac Jersey, Stussy Hoodie)
  - 10 Stock Variant Records (2 variants per product)

Safety & Invariants:
  - Defaults to DRY-RUN mode (no writes unless --apply is explicitly passed).
  - Preserves original UUIDs, password hashes, foreign keys, and image URLs.
  - Checks for collisions (email, store name, product ID, variant key) before inserting.
  - Fully atomic: executes inside a single transaction; rolls back on any error.
  - Excludes orders, payments, shipments, and unrelated user accounts.
  - Masks credentials in all logs and outputs.
"""

import argparse
import os
import re
import sys
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

# Ensure backend directory is in sys.path
BACKEND_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.models import Product, Stock, User


# Known target product IDs to migrate (from local development)
TARGET_PRODUCT_IDS: Set[str] = {
    "4b2cd539-f2d4-4980-9f11-d5095c672576",  # Baggy Jeans
    "83b588e5-4953-4b43-90b1-b2191c814a35",  # Air Jordan 1 Low
    "cdb361d6-9ad3-4b35-ab3b-11a387b468f3",  # Custom Slim Fit Mesh Polo
    "05e41c15-76da-4ab5-9bb9-c0f9877475cc",  # Bac Jersey 2026
    "5c05394c-7035-45b9-bce5-6b95ef1d2dcc",  # Stussy Basic Stussy Hoodie
}


def mask_connection_url(url: str) -> str:
    """Mask credentials in database connection URLs for safe logging."""
    if not url:
        return "<empty>"
    # Pattern: dialect+driver://user:password@host:port/dbname?...
    return re.sub(r"://([^:@\s]+):([^@\s]+)@", r"://\1:****@", url)


def is_same_database(url1: str, url2: str) -> bool:
    """Check if two database connection strings point to the exact same database."""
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
    
    env_target = (
        os.getenv("NEON_DATABASE_URL")
        or os.getenv("TARGET_DATABASE_URL")
        or os.getenv("PROD_DATABASE_URL")
    )
    if env_target and env_target.strip():
        return env_target.strip()
    
    return ""


def inspect_database_schema(session: Session, db_label: str) -> Dict[str, int]:
    """Inspect row counts of key tables in a database."""
    counts = {}
    for table in ["users", "products", "stocks", "orders", "order_items"]:
        try:
            res = session.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
            counts[table] = int(res or 0)
        except Exception:
            counts[table] = -1
    return counts


def run_migration(
    source_url: str,
    target_url: str,
    apply_changes: bool = False,
) -> int:
    """Run selective migration with full dry-run preview and safety checks."""
    print("=" * 70)
    print("CLOTHIFY MARKETPLACE: SELECTIVE DATABASE MIGRATION")
    print(f"Mode: {'*** LIVE APPLY ***' if apply_changes else '[DRY-RUN PREVIEW - READ ONLY]'}")
    print("=" * 70)

    # 1. Validate connection strings
    if not source_url:
        print("[ERROR] Source database URL is not configured.", file=sys.stderr)
        return 1
    
    if not target_url:
        print("\n[ERROR] Target database URL is missing!", file=sys.stderr)
        print("Please set the NEON_DATABASE_URL environment variable:", file=sys.stderr)
        print("  Windows CMD: set NEON_DATABASE_URL=postgresql+psycopg://<user>:<password>@<neon-host>/<dbname>?sslmode=require", file=sys.stderr)
        print("Or pass via flag: --target-url \"<neon-url>\"", file=sys.stderr)
        return 1

    if is_same_database(source_url, target_url):
        print("\n[ERROR] Source and Target database URLs point to the same database!", file=sys.stderr)
        print("Aborting to prevent self-migration.", file=sys.stderr)
        return 1

    print(f"Source DB : {mask_connection_url(source_url)}")
    print(f"Target DB : {mask_connection_url(target_url)}")
    print("-" * 70)

    # 2. Connect to Source Database
    try:
        source_engine = create_engine(source_url, pool_pre_ping=True)
        SourceSession = sessionmaker(bind=source_engine, autoflush=False, autocommit=False)
        src_session: Session = SourceSession()
        # Verify connection
        src_session.execute(text("SELECT 1"))
    except Exception as e:
        print(f"[ERROR] Failed to connect to source database: {mask_connection_url(str(e))}", file=sys.stderr)
        return 1

    # 3. Connect to Target Database
    try:
        target_engine = create_engine(target_url, pool_pre_ping=True)
        TargetSession = sessionmaker(bind=target_engine, autoflush=False, autocommit=False)
        tgt_session: Session = TargetSession()
        # Verify connection
        tgt_session.execute(text("SELECT 1"))
    except Exception as e:
        print(f"[ERROR] Failed to connect to target (Neon) database: {mask_connection_url(str(e))}", file=sys.stderr)
        return 1

    try:
        # 4. Target Database Schema & Count Pre-check
        print("\n[1/5] Target Neon Database Inspection:")
        target_counts = inspect_database_schema(tgt_session, "Target")
        for tbl, cnt in target_counts.items():
            print(f"  - Table {tbl:<15}: {cnt if cnt >= 0 else 'NOT FOUND'} existing rows")

        # 5. Load and Validate Local Source Records
        print("\n[2/5] Reading Local Source Records:")
        source_products = (
            src_session.query(Product)
            .filter(Product.id.in_(TARGET_PRODUCT_IDS))
            .order_by(Product.name.asc())
            .all()
        )
        print(f"  - Found {len(source_products)} matching products in source DB (expected 5)")

        if len(source_products) != 5:
            print(f"[WARNING] Expected 5 products but found {len(source_products)}.", file=sys.stderr)

        # Collect required seller IDs
        seller_ids = {p.seller_id for p in source_products}
        source_sellers = src_session.query(User).filter(User.id.in_(seller_ids)).all()
        print(f"  - Found {len(source_sellers)} owning seller accounts (expected 2)")

        # Collect associated stocks
        prod_ids = [p.id for p in source_products]
        source_stocks = (
            src_session.query(Stock)
            .filter(Stock.product_id.in_(prod_ids))
            .order_by(Stock.product_id.asc(), Stock.variant_key.asc())
            .all()
        )
        print(f"  - Found {len(source_stocks)} variant stock records (expected 10)")

        # 6. Pre-flight Conflict Detection on Target Database
        print("\n[3/5] Pre-flight Conflict & Idempotency Analysis on Target DB:")
        
        # Check Sellers
        seller_actions: List[Tuple[str, str, User]] = []
        for s in source_sellers:
            existing_by_id = tgt_session.query(User).filter(User.id == s.id).first()
            existing_by_email = tgt_session.query(User).filter(User.email == s.email).first()
            existing_by_store = (
                tgt_session.query(User)
                .filter(text("LOWER(store_name) = LOWER(:sname)"))
                .params(sname=s.store_name)
                .first()
                if s.store_name
                else None
            )

            if existing_by_id:
                if existing_by_id.email == s.email:
                    seller_actions.append(("SKIP", f"Seller ID '{s.id}' already exists with matching email", s))
                else:
                    seller_actions.append(("CONFLICT", f"Seller ID '{s.id}' exists with DIFFERENT email '{existing_by_id.email}'", s))
            elif existing_by_email:
                seller_actions.append(("CONFLICT", f"Email '{s.email}' already exists with different ID '{existing_by_email.id}'", s))
            elif existing_by_store:
                seller_actions.append(("CONFLICT", f"Store name '{s.store_name}' already exists with different ID '{existing_by_store.id}'", s))
            else:
                seller_actions.append(("INSERT", f"New seller '{s.name}' ({s.email}, Store: {s.store_name})", s))

        for act, desc, _ in seller_actions:
            print(f"  [{act:<8}] {desc}")

        # Check Products
        product_actions: List[Tuple[str, str, Product]] = []
        for p in source_products:
            existing_p = tgt_session.query(Product).filter(Product.id == p.id).first()
            if existing_p:
                product_actions.append(("SKIP", f"Product ID '{p.id}' ('{p.name}') already exists", p))
            else:
                product_actions.append(("INSERT", f"Product '{p.name}' (${p.price}, {p.category}, {p.stock_quantity} units)", p))

        for act, desc, _ in product_actions:
            print(f"  [{act:<8}] {desc}")

        # Check Stocks
        stock_actions: List[Tuple[str, str, Stock]] = []
        for st in source_stocks:
            existing_st = tgt_session.query(Stock).filter(Stock.id == st.id).first()
            existing_by_variant = (
                tgt_session.query(Stock)
                .filter(Stock.product_id == st.product_id, Stock.variant_key == st.variant_key)
                .first()
            )
            if existing_st or existing_by_variant:
                stock_actions.append(("SKIP", f"Stock ID '{st.id}' (Product: {st.product_id}, Variant: {st.variant_key}) already exists", st))
            else:
                stock_actions.append(("INSERT", f"Stock variant '{st.variant_key}' ({st.available_quantity} qty) for Product '{st.product_id}'", st))

        for act, desc, _ in stock_actions:
            print(f"  [{act:<8}] {desc}")

        # Abort if any CONFLICT detected
        conflicts = [desc for act, desc, _ in seller_actions + product_actions + stock_actions if act == "CONFLICT"]
        if conflicts:
            print("\n[CRITICAL ERROR] Conflicts detected! Aborting migration to protect data integrity:", file=sys.stderr)
            for c in conflicts:
                print(f"  - {c}", file=sys.stderr)
            return 1

        # 7. Summary of Operations
        num_sellers_to_insert = sum(1 for act, _, _ in seller_actions if act == "INSERT")
        num_products_to_insert = sum(1 for act, _, _ in product_actions if act == "INSERT")
        num_stocks_to_insert = sum(1 for act, _, _ in stock_actions if act == "INSERT")

        print("\n[4/5] Migration Plan Summary:")
        print(f"  - Sellers to insert : {num_sellers_to_insert} (Skipped: {len(seller_actions) - num_sellers_to_insert})")
        print(f"  - Products to insert: {num_products_to_insert} (Skipped: {len(product_actions) - num_products_to_insert})")
        print(f"  - Stocks to insert  : {num_stocks_to_insert} (Skipped: {len(stock_actions) - num_stocks_to_insert})")

        # 8. Execution or Dry-run conclusion
        print("\n[5/5] Execution:")
        if not apply_changes:
            print("  >>> DRY-RUN COMPLETE. No changes were made to the target database. <<<")
            print("  To apply these changes, rerun the script with the `--apply` flag.")
            return 0

        # LIVE APPLY
        print("  Applying changes in an atomic transaction...")

        # End any read-only transaction started during pre-flight queries so begin() starts cleanly
        if tgt_session.in_transaction():
            tgt_session.rollback()

        try:
            with tgt_session.begin():
                # Step 1: Insert Sellers
                for act, _, seller in seller_actions:
                    if act == "INSERT":
                        new_user = User(
                            id=seller.id,
                            email=seller.email,
                            password_hash=seller.password_hash,
                            role=seller.role,
                            name=seller.name,
                            store_name=seller.store_name,
                            created_at=seller.created_at,
                            updated_at=seller.updated_at,
                        )
                        tgt_session.add(new_user)
                tgt_session.flush()

                # Step 2: Insert Products
                for act, _, prod in product_actions:
                    if act == "INSERT":
                        new_prod = Product(
                            id=prod.id,
                            name=prod.name,
                            description=prod.description,
                            price=prod.price,
                            stock_quantity=prod.stock_quantity,
                            category=prod.category,
                            seller_id=prod.seller_id,
                            image_url=prod.image_url,
                            color=prod.color,
                            is_active=prod.is_active,
                        )
                        tgt_session.add(new_prod)
                tgt_session.flush()

                # Step 3: Insert Stocks
                for act, _, stk in stock_actions:
                    if act == "INSERT":
                        new_stk = Stock(
                            id=stk.id,
                            product_id=stk.product_id,
                            variant_key=stk.variant_key,
                            available_quantity=stk.available_quantity,
                            updated_at=stk.updated_at,
                        )
                        tgt_session.add(new_stk)
                tgt_session.flush()

            print("[SUCCESS] All records successfully committed to Neon PostgreSQL!")
        except Exception as e:
            print(f"\n[CRITICAL ERROR] Failed during atomic insert: {mask_connection_url(str(e))}", file=sys.stderr)
            print("[ROLLBACK] Transaction has been rolled back. Target database remains clean.", file=sys.stderr)
            return 1
        
        # Verify final row counts
        post_counts = inspect_database_schema(tgt_session, "Target")
        print("\nTarget Database Final Row Counts:")
        for tbl, cnt in post_counts.items():
            diff = cnt - target_counts.get(tbl, 0)
            print(f"  - Table {tbl:<15}: {cnt} rows (+{diff})")

        return 0

    finally:
        src_session.close()
        tgt_session.close()


def main():
    parser = argparse.ArgumentParser(
        description="Selective data migration of 5 products, 10 stocks, and 2 sellers to Neon PostgreSQL."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        default=False,
        help="Apply database writes. If omitted, the script runs in read-only DRY-RUN mode.",
    )
    parser.add_argument(
        "--target-url",
        type=str,
        default="",
        help="Target Neon PostgreSQL connection URL (e.g., postgresql+psycopg://...neon.tech/...). Can also use NEON_DATABASE_URL env var.",
    )
    parser.add_argument(
        "--source-url",
        type=str,
        default="",
        help="Source local PostgreSQL connection URL. Defaults to DATABASE_URL in .env.",
    )

    args = parser.parse_args()

    source_url = args.source_url.strip() or settings.DATABASE_URL
    target_url = get_target_url(args.target_url)

    sys.exit(run_migration(source_url=source_url, target_url=target_url, apply_changes=args.apply))


if __name__ == "__main__":
    main()
