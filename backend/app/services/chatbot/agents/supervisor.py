"""Supervisor Router & Final Response Synthesizer for Clothify Chatbot."""

import logging
import re
from typing import Any, Dict, Literal, Optional, cast

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.services.chatbot.llm import create_gemini_llm
from app.services.chatbot.prompts import (
    SUPERVISOR_ROUTER_PROMPT,
    SUPERVISOR_SYNTHESIZE_PROMPT,
)
from app.services.chatbot.state import (
    AgentRoute,
    ChatbotState,
    get_latest_user_message,
)

logger = logging.getLogger(__name__)

VALID_ROUTES = {"product", "order", "faq", "general"}

# Bilingual intent signals (ordered carefully so policy questions hit `faq`
# instead of being misrouted to `order` or `product`).
_FAQ_KEYWORDS = (
    # English
    "warranty",
    "policy",
    "policies",
    "refund",
    "return policy",
    "return item",
    "returns",
    "claim",
    "defect",
    "damaged",
    "broken",
    "torn",
    "how to register",
    "how to sign up",
    "how to order",
    "how to pay",
    "how long",
    "shipping time",
    "shipping fee",
    "delivery time",
    "cancellation policy",
    "cancel policy",
    "faq",
    "30 days",
    "48 hours",
    "size guide",
    # Thai
    "นโยบาย",
    "รับประกัน",
    "ประกัน",
    "เคลม",
    "คืนเงิน",
    "คืนสินค้า",
    "ขอเงินคืน",
    "กี่วัน",
    "ค่าส่ง",
    "ค่าจัดส่ง",
    "วิธีสมัคร",
    "สมัครสมาชิก",
    "สมัครยังไง",
    "วิธีสั่งซื้อ",
    "สั่งซื้อยังไง",
    "วิธีจ่ายเงิน",
    "ชำระเงินยังไง",
    "ยกเลิกยังไง",
    "เงื่อนไข",
    "ชำรุด",
    "เสียหาย",
    "มีตำหนิ",
    "ตารางไซซ์",
)

_ORDER_KEYWORDS = (
    # English
    "my order",
    "order status",
    "order id",
    "order number",
    "where is my order",
    "track order",
    "track my",
    "tracking number",
    "tracking",
    "shipment",
    "shipping status",
    "delivery status",
    "payment slip",
    "slip status",
    "upload slip",
    "paid yet",
    "cancel my order",
    "cancel order",
    "order history",
    # Thai
    "ออเดอร์",
    "คำสั่งซื้อ",
    "เช็กสถานะ",
    "เช็คสถานะ",
    "สถานะสินค้า",
    "สถานะการจัดส่ง",
    "พัสดุ",
    "เลขแทร็ก",
    "เลขพัสดุ",
    "ของถึงไหน",
    "ส่งถึงไหน",
    "ตรวจสลิป",
    "สถานะสลิป",
    "อัปโหลดสลิป",
    "สลิปของฉัน",
    "ยกเลิกออเดอร์",
    "ยกเลิกคำสั่งซื้อ",
    "จ่ายเงินแล้ว",
    "ประวัติการสั่งซื้อ",
)

_PRODUCT_KEYWORDS = (
    # English
    "product",
    "products",
    "catalog",
    "collection",
    "item",
    "price",
    "how much",
    "cost",
    "stock",
    "in stock",
    "available",
    "availability",
    "size",
    "sizes",
    "color",
    "colour",
    "t-shirt",
    "tshirt",
    "shirt",
    "hoodie",
    "sweatshirt",
    "jacket",
    "shorts",
    "pants",
    "accessories",
    "recommend",
    "outfit",
    "style",
    # Thai
    "สินค้า",
    "ราคา",
    "เท่าไหร่",
    "กี่บาท",
    "สต็อก",
    "มีของไหม",
    "หมดหรือยัง",
    "ไซซ์",
    "ไซส์",
    "ขนาด",
    "สี",
    "เสื้อ",
    "เชิ้ต",
    "ฮู้ดดี้",
    "แจ็คเก็ต",
    "แจ็กเก็ต",
    "กางเกง",
    "เครื่องประดับ",
    "แนะนำ",
    "แมตช์",
    "มีรุ่น",
)


def detect_language(text: str) -> Literal["th", "en"]:
    """Detect whether a message contains Thai script."""
    return "th" if re.search(r"[\u0E00-\u0E7F]", text or "") else "en"


def classify_intent_rule_based(query: str) -> AgentRoute:
    """Deterministic bilingual intent classifier used as primary/fallback router."""
    q = (query or "").strip().lower()
    if not q:
        return "general"

    # Match explicit order ID patterns (e.g. UUID or "order #1234")
    if re.search(r"\border\s*#?\s*[a-z0-9-]{4,}", q):
        return "order"

    # Check FAQ policy keywords first when the question is clearly policy-oriented
    if any(kw in q for kw in _FAQ_KEYWORDS):
        # Exception: explicit "where is my order" / "tracking number" goes to order
        if any(kw in q for kw in ("where is my order", "tracking number", "my order", "ออเดอร์ของฉัน", "เลขพัสดุ")):
            return "order"
        return "faq"

    if any(kw in q for kw in _ORDER_KEYWORDS):
        return "order"

    if any(kw in q for kw in _PRODUCT_KEYWORDS):
        return "product"

    return "general"


def _classify_intent_with_llm(query: str, llm: Any) -> Optional[AgentRoute]:
    """Attempt single-token intent routing using Gemini; return None on failure."""
    try:
        result = llm.invoke(
            [
                SystemMessage(content=SUPERVISOR_ROUTER_PROMPT),
                HumanMessage(content=query),
            ]
        )
        raw = getattr(result, "content", "")
        token = raw.strip().lower().strip(".\"'`") if isinstance(raw, str) else ""
        if token in VALID_ROUTES:
            return cast(AgentRoute, token)
    except Exception as exc:
        logger.warning("Supervisor LLM routing failed; using rule-based fallback: %s", exc)
    return None


def supervisor_router_node(state: ChatbotState) -> Dict[str, Any]:
    """Route the customer's latest message to a single specialist agent."""
    query = get_latest_user_message(state.get("messages"))
    llm = create_gemini_llm(temperature=0.0)

    if llm is not None:
        llm_route = _classify_intent_with_llm(query, llm)
        if llm_route is not None:
            return {"next_agent": llm_route, "llm_mode": "live"}

    route = classify_intent_rule_based(query)
    return {"next_agent": route, "llm_mode": "fallback_no_key"}


def _build_general_response(query: str) -> str:
    if detect_language(query) == "th":
        return (
            "สวัสดีครับ/ค่ะ ยินดีต้อนรับสู่ Clothify Client Care "
            "สามารถสอบถามเกี่ยวกับสินค้าและสต็อก สถานะคำสั่งซื้อ "
            "หรือนโยบายการรับประกัน การคืนเงิน และการจัดส่งได้เลยครับ/ค่ะ"
        )
    return (
        "Welcome to Clothify Client Care. I can assist you with garments and availability, "
        "your order status, or our warranty, refund, and shipping policies."
    )


def supervisor_synthesize_node(state: ChatbotState) -> Dict[str, Any]:
    """Combine the active specialist's output into the final customer reply."""
    query = get_latest_user_message(state.get("messages"))
    route = state.get("next_agent") or "general"
    agent_outputs = state.get("agent_outputs") or {}
    active_output = agent_outputs.get(route) or {}

    base_message = active_output.get("message") if isinstance(active_output, dict) else None
    if not base_message:
        base_message = _build_general_response(query)

    llm_mode = state.get("llm_mode") or "fallback_no_key"
    final_text = base_message

    # Only call Gemini to polish when live mode is active AND we're not overriding
    # an explicit auth gate or skeleton stub message with hallucinated details.
    should_polish = (
        llm_mode == "live"
        and route == "general"
    )
    if should_polish:
        llm = create_gemini_llm(temperature=0.2)
        if llm is not None:
            try:
                reply = llm.invoke(
                    [
                        SystemMessage(content=SUPERVISOR_SYNTHESIZE_PROMPT),
                        HumanMessage(
                            content=(
                                f"Customer message: {query}\n"
                                f"Scope: {route}\n"
                                f"Draft guidance: {base_message}"
                            )
                        ),
                    ]
                )
                content = getattr(reply, "content", "")
                if isinstance(content, str) and content.strip():
                    final_text = content.strip()
            except Exception as exc:
                logger.warning("Supervisor synthesis LLM failed; returning draft: %s", exc)

    return {
        "final_response": final_text,
        "messages": [AIMessage(content=final_text)],
    }
