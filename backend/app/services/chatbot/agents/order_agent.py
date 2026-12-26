"""Order & Fulfillment Concierge Agent backed by PostgreSQL/SQLAlchemy.

Enforces strict authentication and ownership (IDOR defense):
- Requires a verified ``user_id`` from ``user_context`` (derived from JWT).
- Every query ALWAYS filters by ``Order.user_id == verified_user_id``.
- Reuses ``_format_order`` from ``app.routers.orders``.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, List, Optional

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Order
from app.routers.orders import _format_order
from app.services.chatbot.state import ChatbotState, UserContext, get_latest_user_message

logger = logging.getLogger(__name__)


def _is_thai(text: str) -> bool:
    return bool(re.search(r"[\u0E00-\u0E7F]", text or ""))


def has_verified_user(user_context: UserContext | Dict[str, Any] | None) -> bool:
    """Return True only when a verified authenticated user ID is present."""
    if not user_context or not isinstance(user_context, dict):
        return False
    is_auth = user_context.get("is_authenticated") is True
    raw_id = user_context.get("user_id")
    has_id = isinstance(raw_id, str) and bool(raw_id.strip())
    return is_auth and has_id


def list_my_orders_db(
    db: Session,
    user_id: str,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Return the authenticated buyer's most recent orders."""
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            selectinload(Order.shipments),
        )
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    orders = db.scalars(stmt).all()
    return [_format_order(o) for o in orders]


def get_order_by_id_db(
    db: Session,
    order_id: str,
    user_id: str,
) -> Optional[Dict[str, Any]]:
    """Fetch a single order strictly owned by ``user_id`` (IDOR-safe)."""
    clean_id = (order_id or "").strip()
    if not clean_id or not user_id:
        return None
    stmt = (
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.payments),
            selectinload(Order.shipments),
        )
        .where(Order.id == clean_id, Order.user_id == user_id)
    )
    order = db.scalar(stmt)
    return _format_order(order) if order else None


def _extract_order_id(query: str, explicit_order_id: Optional[str] = None) -> Optional[str]:
    """Extract an order ID from the explicit request field or message text."""
    if explicit_order_id and explicit_order_id.strip():
        return explicit_order_id.strip()

    text = query or ""
    # UUID pattern
    uuid_match = re.search(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        text,
        flags=re.IGNORECASE,
    )
    if uuid_match:
        return uuid_match.group(0)

    # Pattern like "order #ord-123", "order ord-e-1", "ออเดอร์ ord-e-1"
    id_match = re.search(
        r"(?:order(?:\s+id|\s+number)?|ออเดอร์|คำสั่งซื้อ)\s*[#:]?\s*([a-zA-Z0-9][a-zA-Z0-9_-]{3,})",
        text,
        flags=re.IGNORECASE,
    )
    if id_match:
        candidate = id_match.group(1).strip()
        if candidate.lower() not in ("status", "history", "detail", "details", "slip", "mine"):
            return candidate

    return None


def _format_single_order_line(order: Dict[str, Any], thai: bool) -> str:
    payment = order.get("payment") or {}
    shipment = order.get("shipment") or {}

    pay_status = payment.get("slip_status") or payment.get("verification_status")
    pay_text = (
        f"สลิป/ชำระเงิน: {pay_status}" if thai else f"Payment: {pay_status}"
    ) if pay_status else (
        "สลิป/ชำระเงิน: ยังไม่มีรายการ" if thai else "Payment: None yet"
    )

    ship_status = shipment.get("status")
    tracking = shipment.get("tracking_number")
    if ship_status:
        ship_text = (
            f"จัดส่ง: {ship_status}" + (f" (Tracking: {tracking})" if tracking else "")
            if thai
            else f"Shipment: {ship_status}" + (f" (Tracking: {tracking})" if tracking else "")
        )
    else:
        ship_text = "จัดส่ง: ยังไม่เริ่มจัดส่ง" if thai else "Shipment: Not yet shipped"

    total = f"{float(order.get('total_amount', 0)):,.2f}"
    item_count = len(order.get("items") or [])
    return (
        f"- #{order['id']} | สถานะ: {order['status']} | ยอดรวม: {total} ({item_count} รายการ) | {pay_text} | {ship_text}"
        if thai
        else f"- #{order['id']} | Status: {order['status']} | Total: {total} ({item_count} item(s)) | {pay_text} | {ship_text}"
    )


def order_agent_node(
    state: ChatbotState,
    config: Optional[RunnableConfig] = None,
) -> Dict[str, Any]:
    """Enforce authentication & ownership, then query real Order records."""
    t_start = time.perf_counter()
    query = get_latest_user_message(state.get("messages"))
    user_context = state.get("user_context") or {}
    thai = _is_thai(query)

    if not has_verified_user(user_context):
        message = (
            "นุดช่วยเข้าสู่ระบบ (Sign In) ก่อนตรวจสอบสถานะคำสั่งซื้อน้าค้าบ"
            if thai
            else "To protect your privacy and order details, please sign in before checking "
            "order status, payment verification, or shipment tracking."
        )
        agent_outputs = dict(state.get("agent_outputs") or {})
        agent_outputs["order"] = {
            "agent": "order",
            "status": "auth_required",
            "message": message,
        }
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.info("[chatbot.order] elapsed=%.2fms status=auth_required", elapsed_ms)
        return {
            "agent_outputs": agent_outputs,
            "requires_auth": True,
            "suggested_action": "SIGN_IN",
        }

    verified_user_id = str(user_context["user_id"]).strip()
    configurable = (config or {}).get("configurable") or {}
    db: Optional[Session] = configurable.get("db")

    if db is None:
        message = (
            "ตอนนี้ยูซุยังไม่สามารถเชื่อมต่อฐานข้อมูลคำสั่งซื้อได้ค้าบ\n"
            "นุดตรวจสอบรายละเอียดออเดอร์ล่าสุดได้ที่หน้า My Orders น้าค้าบ"
            if thai
            else "Live order database access is unavailable right now. "
            "Please review your latest orders directly in My Orders."
        )
        agent_outputs = dict(state.get("agent_outputs") or {})
        agent_outputs["order"] = {
            "agent": "order",
            "status": "db_unavailable",
            "user_id": verified_user_id,
            "message": message,
        }
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.info("[chatbot.order] elapsed=%.2fms status=db_unavailable", elapsed_ms)
        return {
            "agent_outputs": agent_outputs,
            "requires_auth": False,
            "suggested_action": "VIEW_MY_ORDERS",
        }

    target_order_id = _extract_order_id(query, state.get("order_id"))
    if target_order_id:
        order = get_order_by_id_db(db=db, order_id=target_order_id, user_id=verified_user_id)
        if not order:
            # Neutral message: never confirm or reveal another user's order existence.
            message = (
                f"ยูซุไม่พบคำสั่งซื้อหมายเลข {target_order_id} ในบัญชีของนุดค้าบ\n"
                "นุดลองตรวจสอบหมายเลขคำสั่งซื้ออีกครั้งในหน้า My Orders น้าค้าบ"
                if thai
                else f"Order '{target_order_id}' was not found in your account. "
                "Please double-check the order ID in My Orders."
            )
            agent_outputs = dict(state.get("agent_outputs") or {})
            agent_outputs["order"] = {
                "agent": "order",
                "status": "not_found",
                "user_id": verified_user_id,
                "order_id": target_order_id,
                "message": message,
            }
            elapsed_ms = (time.perf_counter() - t_start) * 1000.0
            logger.info("[chatbot.order] elapsed=%.2fms status=not_found", elapsed_ms)
            return {
                "agent_outputs": agent_outputs,
                "requires_auth": False,
                "suggested_action": "VIEW_MY_ORDERS",
            }

        header = (
            "รายละเอียดคำสั่งซื้อของนุดค้าบ:"
            if thai
            else "Here are the details for your order:"
        )
        message = f"{header}\n{_format_single_order_line(order, thai)}"
        sources = [{"type": "order", "order_id": order["id"], "status": order["status"]}]
        agent_outputs = dict(state.get("agent_outputs") or {})
        agent_outputs["order"] = {
            "agent": "order",
            "status": "answered",
            "user_id": verified_user_id,
            "orders": [order],
            "message": message,
        }
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.info("[chatbot.order] elapsed=%.2fms status=answered count=1", elapsed_ms)
        return {
            "agent_outputs": agent_outputs,
            "sources": sources,
            "requires_auth": False,
            "suggested_action": "VIEW_MY_ORDERS",
        }

    orders = list_my_orders_db(db=db, user_id=verified_user_id, limit=5)
    if not orders:
        message = (
            "ยูซุยังไม่พบคำสั่งซื้อในบัญชีของนุดค้าบ"
            if thai
            else "There are no orders in your account yet. "
            "Explore our latest pieces anytime in the Shop page."
        )
        agent_outputs = dict(state.get("agent_outputs") or {})
        agent_outputs["order"] = {
            "agent": "order",
            "status": "empty",
            "user_id": verified_user_id,
            "orders": [],
            "message": message,
        }
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.info("[chatbot.order] elapsed=%.2fms status=empty count=0", elapsed_ms)
        return {
            "agent_outputs": agent_outputs,
            "requires_auth": False,
            "suggested_action": "BROWSE_CATALOG",
        }

    header = (
        f"ยูซุพบคำสั่งซื้อล่าสุดของนุด {len(orders)} รายการค้าบ:"
        if thai
        else f"Here are your {len(orders)} most recent order(s):"
    )
    lines = [header] + [_format_single_order_line(o, thai) for o in orders]
    message = "\n".join(lines)
    sources = [{"type": "order", "order_id": o["id"], "status": o["status"]} for o in orders]

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info("[chatbot.order] elapsed=%.2fms status=answered count=%d", elapsed_ms, len(orders))

    agent_outputs = dict(state.get("agent_outputs") or {})
    agent_outputs["order"] = {
        "agent": "order",
        "status": "answered",
        "user_id": verified_user_id,
        "orders": orders,
        "message": message,
    }
    return {
        "agent_outputs": agent_outputs,
        "sources": sources,
        "requires_auth": False,
        "suggested_action": "VIEW_MY_ORDERS",
    }
