import sys
sys.path.insert(0, 'backend')
from app.db_connection import create_database_engine
from sqlalchemy import text

test_ids = [
    '612a8d78-e606-4a9d-81ef-a09c0cc8a00c',
    '64671525-999f-46fd-a7b8-f76b20e278a1',
    'eac0e5cd-3304-4f08-a901-a9e58514a916',
    'c7e02db1-dcdc-4901-af98-3e62532339af',
    'b48ad237-b2a8-412f-91a7-647f8bf7a2bd'
]

engine = create_database_engine()
with engine.begin() as conn:
    # 1. Inspect target products
    id_list = ", ".join(f"'{tid}'" for tid in test_ids)
    prods = conn.execute(text(f"SELECT id, name FROM products WHERE id IN ({id_list}) OR name LIKE 'QA%'")).fetchall()
    target_ids = [p[0] for p in prods]
    print(f"Found {len(target_ids)} test products to remove:")
    for p in prods:
        print(f"  - [{p[0]}] {p[1]}")
        
    if not target_ids:
        print("No test products found.")
        sys.exit(0)
        
    target_id_list = ", ".join(f"'{tid}'" for tid in target_ids)
    
    # 2. Delete dependent records
    # Order items
    del_oi = conn.execute(text(f"DELETE FROM order_items WHERE product_id IN ({target_id_list})")).rowcount
    print(f"Deleted {del_oi} rows from order_items.")
    
    # Checkout sessions
    del_cs = conn.execute(text(f"DELETE FROM checkout_sessions WHERE product_id IN ({target_id_list})")).rowcount
    print(f"Deleted {del_cs} rows from checkout_sessions.")
    
    # Stocks
    del_stocks = conn.execute(text(f"DELETE FROM stocks WHERE product_id IN ({target_id_list})")).rowcount
    print(f"Deleted {del_stocks} rows from stocks.")
    
    # 3. Delete products
    del_prods = conn.execute(text(f"DELETE FROM products WHERE id IN ({target_id_list})")).rowcount
    print(f"Deleted {del_prods} rows from products.")

print("\n[SUCCESS] Deletion completed successfully!")
