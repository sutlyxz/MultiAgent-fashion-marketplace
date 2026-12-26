"""Product & Stock Specialist Agent backed by PostgreSQL/SQLAlchemy.

Reuses ``_format_product`` from ``app.routers.products`` and treats
``Stock.available_quantity`` as the single source of truth for inventory.
Never hallucinates prices, colors, variants, or stock quantities.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.runnables import RunnableConfig
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Product, Stock
from app.routers.products import _format_product
from app.services.chatbot.state import ChatbotState, get_latest_user_message

logger = logging.getLogger(__name__)


def _is_thai(text: str) -> bool:
    return bool(re.search(r"[\u0E00-\u0E7F]", text or ""))


# Aliases mapped to canonical Clothify category names (app.schemas.CATEGORIES).
_CATEGORY_ALIASES: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("t-shirt", "tshirt", "tee", "เสื้อยืด"), "T-Shirts"),
    (("hoodie", "sweatshirt", "ฮู้ดดี้", "เสื้อฮู้ด"), "Hoodies & Sweatshirts"),
    (("jacket", "coat", "outerwear", "แจ็คเก็ต", "แจ็กเก็ต", "เสื้อคลุม"), "Jackets"),
    (("shorts", "กางเกงขาสั้น"), "Shorts"),
    (("long pants", "trousers", "pants", "กางเกงขายาว", "กางเกง"), "Long Pants"),
    (("shirt", "blouse", "เสื้อเชิ้ต", "เชิ้ต"), "Shirts"),
    (("accessories", "accessory", "bag", "belt", "hat", "เครื่องประดับ"), "Accessories"),
)

_COLOR_ALIASES: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("black", "สีดำ", "ดำ"), "Black"),
    (("white", "สีขาว", "ขาว"), "White"),
    (("ivory", "งาช้าง"), "Ivory"),
    (("cream", "ครีม"), "Cream"),
    (("beige", "เบจ"), "Beige"),
    (("navy", "กรมท่า"), "Navy"),
    (("brown", "สีน้ำตาล", "น้ำตาล"), "Brown"),
    (("grey", "gray", "สีเทา", "เทา"), "Grey"),
    (("olive", "เขียวขี้ม้า"), "Olive"),
    (("green", "สีเขียว", "เขียว"), "Green"),
    (("blue", "สีน้ำเงิน", "สีฟ้า", "น้ำเงิน", "ฟ้า"), "Blue"),
    (("red", "สีแดง", "แดง"), "Red"),
)

_STOP_WORDS = {
    "do", "you", "have", "any", "is", "are", "the", "a", "an", "in", "on", "of",
    "for", "with", "size", "sizes", "color", "colour", "price", "how", "much",
    "cost", "stock", "available", "availability", "show", "me", "find", "search",
    "looking", "recommend", "outfit", "product", "products", "item", "items",
    "under", "below", "over", "above", "between", "and", "to", "thb", "baht",
    "usd", "want", "need", "can", "please", "what", "check", "got", "there",
    "minimal", "style", "collection", "catalog",
    # Thai stopwords
    "มี", "ไหม", "มั้ย", "ครับ", "ค่ะ", "คะ", "ราคา", "เท่าไหร่", "กี่บาท",
    "สต็อก", "ของ", "สินค้า", "ช่วย", "แนะนำ", "หน่อย", "หา", "ค้นหา",
    "ไซซ์", "ไซส์", "ขนาด", "สี", "ไม่เกิน", "ระหว่าง", "บาท", "ดู", "อยากได้",
}


def search_products_db(
    db: Session,
    search: Optional[str] = None,
    category: Optional[str] = None,
    color: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Query active products with eager-loaded variant stocks from the DB."""
    stmt = (
        select(Product)
        .options(selectinload(Product.stocks), selectinload(Product.seller))
        .where(Product.is_active == True)
    )

    if search and search.strip():
        pattern = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(Product.name).like(pattern),
                func.lower(Product.description).like(pattern),
            )
        )

    if category and category.strip():
        stmt = stmt.where(func.lower(Product.category) == category.strip().lower())

    if color and color.strip():
        stmt = stmt.where(func.lower(Product.color) == color.strip().lower())

    if min_price is not None:
        stmt = stmt.where(Product.price >= min_price)

    if max_price is not None:
        stmt = stmt.where(Product.price <= max_price)

    stmt = stmt.order_by(Product.price.asc(), Product.id.asc()).limit(limit)
    products = db.scalars(stmt).all()
    return [_format_product(p, db) for p in products]


def check_variant_stock_db(
    db: Session,
    product_id: str,
    variant_key: str,
    quantity: int = 1,
) -> Optional[Dict[str, Any]]:
    """Check authoritative variant-level stock for a single product/variant."""
    if not product_id or not variant_key:
        return None
    norm_key = variant_key.strip().upper()
    stock = db.scalar(
        select(Stock).where(
            Stock.product_id == product_id,
            func.upper(Stock.variant_key) == norm_key,
        )
    )
    if not stock:
        return None
    return {
        "product_id": stock.product_id,
        "variant_key": stock.variant_key,
        "available_quantity": stock.available_quantity,
        "is_fulfillable": stock.available_quantity >= max(1, quantity),
    }


def _extract_product_filters(query: str) -> Dict[str, Any]:
    """Extract structured search filters from a Thai or English customer query."""
    q_lower = (query or "").lower()

    category: Optional[str] = None
    for aliases, canonical in _CATEGORY_ALIASES:
        if any(alias in q_lower for alias in aliases):
            category = canonical
            break

    color: Optional[str] = None
    for aliases, canonical in _COLOR_ALIASES:
        if any(alias in q_lower for alias in aliases):
            color = canonical
            break

    # Variant / size extraction
    variant_key: Optional[str] = None
    size_match = re.search(
        r"(?:\bsize\b|ไซซ์|ไซส์|ขนาด)\s*[:\-]?\s*([a-z0-9]{1,8})",
        query or "",
        flags=re.IGNORECASE,
    )
    if size_match:
        variant_key = size_match.group(1).strip().upper()

    # Price range extraction
    min_price: Optional[float] = None
    max_price: Optional[float] = None
    between_match = re.search(
        r"(?:between|ระหว่าง)\s*(\d+(?:\.\d+)?)\s*(?:and|to|-|ถึง)\s*(\d+(?:\.\d+)?)",
        q_lower,
    )
    if between_match:
        low, high = float(between_match.group(1)), float(between_match.group(2))
        min_price, max_price = min(low, high), max(low, high)
    else:
        max_match = re.search(
            r"(?:under|below|less than|max|ไม่เกิน|ต่ำกว่า)\s*\$?\s*(\d+(?:\.\d+)?)",
            q_lower,
        )
        if max_match:
            max_price = float(max_match.group(1))
        min_match = re.search(
            r"(?:over|above|more than|min|มากกว่า|เริ่มต้น|ขั้นต่ำ)\s*\$?\s*(\d+(?:\.\d+)?)",
            q_lower,
        )
        if min_match:
            min_price = float(min_match.group(1))

    # Extract remaining English search terms not consumed by stopwords/filters
    used_tokens = set(_STOP_WORDS)
    if variant_key:
        used_tokens.add(variant_key.lower())
    for aliases, _ in _CATEGORY_ALIASES:
        for alias in aliases:
            used_tokens.update(alias.split())
    for aliases, _ in _COLOR_ALIASES:
        for alias in aliases:
            used_tokens.update(alias.split())

    raw_en_tokens = re.findall(r"[a-z]{3,}", q_lower)
    search_tokens = [tok for tok in raw_en_tokens if tok not in used_tokens]
    search_keyword = " ".join(search_tokens) if search_tokens else None

    return {
        "search": search_keyword,
        "category": category,
        "color": color,
        "min_price": min_price,
        "max_price": max_price,
        "variant_key": variant_key,
    }


def _format_product_reply(
    products: List[Dict[str, Any]],
    filters: Dict[str, Any],
    thai: bool,
) -> str:
    requested_variant = filters.get("variant_key")
    if not products:
        if thai:
            return (
                "ยูซุไม่พบสินค้าที่ตรงกับเงื่อนไขของนุดในระบบตอนนี้ค้าบ\n"
                "นุดลองค้นหาด้วยคำอื่น หรือเลือกชมคอลเลกชันทั้งหมดได้ที่หน้า Shop น้าค้าบ"
            )
        return (
            "We could not find any active products matching your request right now. "
            "Please try another keyword or browse our full collection on the Shop page."
        )

    lines: List[str] = []
    lines.append(
        f"พบสินค้าที่ตรงกับเงื่อนไขจำนวน {len(products)} รายการ:"
        if thai
        else f"Here are {len(products)} available piece(s) from Clothify:"
    )

    for p in products:
        price_str = f"{p['price']:,.2f}"
        meta_parts = [p["category"]]
        if p.get("color"):
            meta_parts.append(p["color"])
        meta_str = " · ".join(meta_parts)

        variants = p.get("variants") or []
        if requested_variant:
            matched_var = next(
                (v for v in variants if v["variant_key"].upper() == requested_variant.upper()),
                None,
            )
            if matched_var:
                qty = matched_var["available_quantity"]
                stock_str = (
                    f"ไซซ์ {matched_var['variant_key']}: คงเหลือ {qty} ชิ้น"
                    if thai
                    else f"Size {matched_var['variant_key']}: {qty} in stock"
                )
            else:
                stock_str = (
                    f"ไม่พบไซซ์ {requested_variant} สำหรับสินค้านี้"
                    if thai
                    else f"Size {requested_variant}: not found for this item"
                )
        elif variants:
            variant_summary = ", ".join(
                f"{v['variant_key']}: {v['available_quantity']}" for v in variants
            )
            stock_str = (
                f"สต็อกแยกตามไซซ์ ({variant_summary})"
                if thai
                else f"Variant stock ({variant_summary})"
            )
        else:
            qty = p.get("stock_quantity", 0)
            stock_str = (
                f"สต็อกคงเหลือ {qty} ชิ้น"
                if thai
                else f"{qty} in stock"
            )

        lines.append(f"- {p['name']} ({meta_str}) — {price_str} | {stock_str}")

    return "\n".join(lines)


def product_agent_node(
    state: ChatbotState,
    config: Optional[RunnableConfig] = None,
) -> Dict[str, Any]:
    """Search real Product & Stock records from SQLAlchemy using extracted filters."""
    t_start = time.perf_counter()
    query = get_latest_user_message(state.get("messages"))
    thai = _is_thai(query)
    configurable = (config or {}).get("configurable") or {}
    db: Optional[Session] = configurable.get("db")

    if db is None:
        message = (
            "ตอนนี้ยูซุยังไม่สามารถเชื่อมต่อฐานข้อมูลสินค้าได้ค้าบ\n"
            "นุดเลือกชมสินค้าและสต็อกล่าสุดได้โดยตรงที่หน้า Shop น้าค้าบ"
            if thai
            else "Live catalog database access is unavailable right now. "
            "Please browse our collection directly in the Shop page for accurate prices and stock."
        )
        agent_outputs = dict(state.get("agent_outputs") or {})
        agent_outputs["product"] = {
            "agent": "product",
            "status": "db_unavailable",
            "message": message,
            "products": [],
        }
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.info("[chatbot.product] elapsed=%.2fms status=db_unavailable count=0", elapsed_ms)
        return {
            "agent_outputs": agent_outputs,
            "suggested_action": "BROWSE_CATALOG",
            "requires_auth": False,
        }

    filters = _extract_product_filters(query)
    products = search_products_db(
        db=db,
        search=filters["search"],
        category=filters["category"],
        color=filters["color"],
        min_price=filters["min_price"],
        max_price=filters["max_price"],
    )

    # Relax color/search combination gently only when a structured filter exists
    if not products and filters["search"] and (filters["category"] or filters["color"] or filters["max_price"] is not None or filters["min_price"] is not None):
        products = search_products_db(
            db=db,
            search=None,
            category=filters["category"],
            color=filters["color"],
            min_price=filters["min_price"],
            max_price=filters["max_price"],
        )

    # If the user asked about a color stored in description instead of Product.color
    if not products and filters["color"]:
        products = search_products_db(
            db=db,
            search=filters["color"],
            category=filters["category"],
            min_price=filters["min_price"],
            max_price=filters["max_price"],
        )

    # If the user asked about a specific variant size, annotate exact stock match
    variant_checks: List[Dict[str, Any]] = []
    if filters["variant_key"] and products:
        for p in products:
            chk = check_variant_stock_db(db, p["id"], filters["variant_key"])
            if chk:
                variant_checks.append(chk)

    message = _format_product_reply(products, filters, thai)
    sources = [
        {"type": "product", "product_id": p["id"], "name": p["name"], "category": p["category"]}
        for p in products
    ]

    status = "answered" if products else "not_found"
    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info("[chatbot.product] elapsed=%.2fms status=%s count=%d", elapsed_ms, status, len(products))

    agent_outputs = dict(state.get("agent_outputs") or {})
    agent_outputs["product"] = {
        "agent": "product",
        "status": status,
        "filters": filters,
        "products": products,
        "variant_checks": variant_checks,
        "message": message,
    }

    return {
        "agent_outputs": agent_outputs,
        "sources": sources,
        "suggested_action": "BROWSE_CATALOG",
        "requires_auth": False,
    }
