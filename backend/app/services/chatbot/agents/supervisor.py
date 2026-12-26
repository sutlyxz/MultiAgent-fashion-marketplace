"""Supervisor Router & Final Response Synthesizer for Clothify Chatbot."""

import logging
import re
import time
from typing import Any, Dict, Literal, Optional, cast

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.services.chatbot.formatter import clean_yuzu_response
from app.services.chatbot.llm import create_gemini_llm, is_gemini_configured
from app.services.chatbot.prompts import (
    FAQ_AGENT_PROMPT,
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
    "ยกเลิกออเดอร์ยังไง",
    "ยกเลิกคำสั่งซื้อยังไง",
    "เปลี่ยนสินค้า",
    "เปลี่ยนไซซ์",
    "เปลี่ยนไซส์",
    "จ่ายเงินทางไหน",
    "ช่องทางชำระเงิน",
    "ช่องทางการชำระเงิน",
    "พร้อมเพย์",
    "ซัก",
    "ดูแลรักษา",
    "ถนอมผ้า",
    "ฝ่ายบริการลูกค้า",
    "เวลาทำการ",
    "ติดต่อแอดมิน",
    "ติดต่อฝ่าย",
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


def _extract_text_content(content: Any) -> str:
    """Normalize LangChain message content (str or list of text blocks) to str."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text" and item.get("text"):
                parts.append(str(item["text"]))
        return "".join(parts).strip()
    return ""


def _classify_intent_with_llm(query: str, llm: Any) -> Optional[AgentRoute]:
    """Attempt single-token intent routing using Gemini; return None on failure."""
    t_llm = time.perf_counter()
    try:
        result = llm.invoke(
            [
                SystemMessage(content=SUPERVISOR_ROUTER_PROMPT),
                HumanMessage(content=query),
            ]
        )
        llm_ms = (time.perf_counter() - t_llm) * 1000.0
        raw = _extract_text_content(getattr(result, "content", ""))
        token = raw.lower().strip(".\"'`")
        logger.info(
            "[chatbot.supervisor.router.llm] elapsed=%.2fms token=%s",
            llm_ms,
            token or "<empty>",
        )
        if token in VALID_ROUTES:
            return cast(AgentRoute, token)
    except Exception as exc:
        llm_ms = (time.perf_counter() - t_llm) * 1000.0
        status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
        logger.warning(
            "[chatbot.supervisor.router.llm] failed elapsed=%.2fms error=%s status=%s detail=%s",
            llm_ms,
            type(exc).__name__,
            status_code,
            str(exc)[:300],
        )
    return None


def supervisor_router_node(state: ChatbotState) -> Dict[str, Any]:
    """Route the customer's latest message to a single specialist agent.

    Uses fast rule-based intent classification first to avoid an unnecessary
    LLM round-trip when the intent is unambiguous (product, order, or faq).
    Falls back to Gemini only for ambiguous queries when a live key is set.
    """
    t_start = time.perf_counter()
    query = get_latest_user_message(state.get("messages"))
    fast_route = classify_intent_rule_based(query)
    configured = is_gemini_configured()

    if fast_route != "general":
        llm_mode = "live" if configured else "fallback_no_key"
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        logger.info(
            "[chatbot.supervisor.router] elapsed=%.2fms method=fast_rule route=%s llm_mode=%s",
            elapsed_ms,
            fast_route,
            llm_mode,
        )
        return {"next_agent": fast_route, "llm_mode": llm_mode}

    if configured:
        llm = create_gemini_llm(temperature=0.0)
        if llm is not None:
            llm_route = _classify_intent_with_llm(query, llm)
            if llm_route is not None:
                elapsed_ms = (time.perf_counter() - t_start) * 1000.0
                logger.info(
                    "[chatbot.supervisor.router] elapsed=%.2fms method=llm route=%s llm_mode=live",
                    elapsed_ms,
                    llm_route,
                )
                return {"next_agent": llm_route, "llm_mode": "live"}

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info(
        "[chatbot.supervisor.router] elapsed=%.2fms method=rule_fallback route=%s llm_mode=fallback_no_key",
        elapsed_ms,
        fast_route,
    )
    return {"next_agent": fast_route, "llm_mode": "fallback_no_key"}


def _build_general_response(query: str) -> str:
    if detect_language(query) == "th":
        return (
            "สวัสดีค้าบ นี่ยูซุเองน้า นุดสามารถสอบถามเรื่องสินค้าและสต็อก "
            "สถานะคำสั่งซื้อ หรือนโยบายการรับประกัน การคืนเงิน และการจัดส่งกับเค้าได้เลยนะงับ"
        )
    return (
        "Welcome to Clothify Client Care. I can assist you with garments and availability, "
        "your order status, or our warranty, refund, and shipping policies."
    )


def supervisor_synthesize_node(state: ChatbotState) -> Dict[str, Any]:
    """Combine the active specialist's output into the final customer reply.

    - ``product`` and ``order`` outputs pass through deterministically to
      preserve exact DB values, auth gates, and low latency.
    - ``faq`` (when excerpts matched) and ``general`` use a single live LLM
      call when Gemini is configured, falling back to the grounded draft.
    """
    t_start = time.perf_counter()
    query = get_latest_user_message(state.get("messages"))
    route = state.get("next_agent") or "general"
    agent_outputs = state.get("agent_outputs") or {}
    active_output = agent_outputs.get(route) or {}

    base_message = active_output.get("message") if isinstance(active_output, dict) else None
    if not base_message:
        base_message = _build_general_response(query)

    llm_mode = state.get("llm_mode") or "fallback_no_key"
    final_text = base_message
    method = "passthrough"

    faq_matches = active_output.get("matches") if isinstance(active_output, dict) else None
    should_synthesize_faq = (
        llm_mode == "live"
        and route == "faq"
        and isinstance(faq_matches, list)
        and len(faq_matches) > 0
    )
    should_polish_general = llm_mode == "live" and route == "general"

    if should_synthesize_faq or should_polish_general:
        temperature = 0.1 if should_synthesize_faq else 0.2
        llm = create_gemini_llm(temperature=temperature)
        if llm is not None:
            if should_synthesize_faq:
                context_block = "\n\n".join(
                    f"[{m['title']}]\n{m['content']}" for m in faq_matches
                )
                messages = [
                    SystemMessage(content=FAQ_AGENT_PROMPT),
                    HumanMessage(
                        content=(
                            f"Customer question: {query}\n\n"
                            f"Retrieved policy excerpts:\n{context_block}"
                        )
                    ),
                ]
            else:
                messages = [
                    SystemMessage(content=SUPERVISOR_SYNTHESIZE_PROMPT),
                    HumanMessage(
                        content=(
                            f"Customer message: {query}\n"
                            f"Scope: {route}\n"
                            f"Draft guidance: {base_message}"
                        )
                    ),
                ]
            t_llm = time.perf_counter()
            try:
                reply = llm.invoke(messages)
                llm_ms = (time.perf_counter() - t_llm) * 1000.0
                text = _extract_text_content(getattr(reply, "content", ""))
                logger.info(
                    "[chatbot.supervisor.synthesize.llm] elapsed=%.2fms route=%s chars=%d",
                    llm_ms,
                    route,
                    len(text),
                )
                if text:
                    final_text = text
                    method = "llm"
            except Exception as exc:
                llm_ms = (time.perf_counter() - t_llm) * 1000.0
                status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
                logger.warning(
                    "[chatbot.supervisor.synthesize.llm] failed elapsed=%.2fms route=%s error=%s status=%s detail=%s",
                    llm_ms,
                    route,
                    type(exc).__name__,
                    status_code,
                    str(exc)[:300],
                )
                method = "llm_fallback"

    final_text = clean_yuzu_response(final_text)

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info(
        "[chatbot.supervisor.synthesize] elapsed=%.2fms route=%s method=%s",
        elapsed_ms,
        route,
        method,
    )

    return {
        "final_response": final_text,
        "messages": [AIMessage(content=final_text)],
    }
