"""Unit tests for Phase 2 Clothify Multi-Agent Customer Support Chatbot."""

import pytest

from app.services.chatbot import graph as chatbot_graph
from app.services.chatbot import llm as chatbot_llm
from app.services.chatbot.agents import faq_agent, order_agent, supervisor


@pytest.fixture(autouse=True)
def force_offline_fallback(monkeypatch):
    """Ensure Phase 2 unit tests never make live Gemini network calls."""
    monkeypatch.setattr(chatbot_llm.settings, "GEMINI_API_KEY", "mock-gemini-key")


# ---------------------------------------------------------------------------
# LLM factory configuration & fallback honesty
# ---------------------------------------------------------------------------

def test_llm_factory_rejects_mock_and_empty_key():
    assert chatbot_llm.is_gemini_configured("") is False
    assert chatbot_llm.is_gemini_configured("   ") is False
    assert chatbot_llm.is_gemini_configured("mock-gemini-key") is False
    assert chatbot_llm.create_gemini_llm(api_key="mock-gemini-key") is None

    status = chatbot_llm.get_llm_status(api_key="mock-gemini-key")
    assert status["configured"] is False
    assert status["mode"] == "fallback_no_key"

    with pytest.raises(chatbot_llm.LLMConfigurationError):
        chatbot_llm.create_gemini_llm(api_key="mock-gemini-key", raise_on_missing=True)


# ---------------------------------------------------------------------------
# Supervisor routing logic (English & Thai)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "query,expected_route",
    [
        # English - Product
        ("Do you have a black jacket in size M?", "product"),
        ("What is the price of this shirt?", "product"),
        ("Recommend a minimal hoodie outfit", "product"),
        # Thai - Product
        ("มีเสื้อแจ็คเก็ตสีดำไซซ์ M ไหมครับ", "product"),
        ("ราคาเสื้อเชิ้ตเท่าไหร่คะ", "product"),
        ("ช่วยแนะนำกางเกงหน่อย", "product"),
        # English - Order
        ("Where is my order #12345?", "order"),
        ("Please check my tracking number", "order"),
        ("Has my payment slip been verified yet?", "order"),
        ("I want to cancel my order", "order"),
        # Thai - Order
        ("เช็กสถานะออเดอร์ของฉันให้หน่อย", "order"),
        ("พัสดุส่งถึงไหนแล้วครับ", "order"),
        ("ตรวจสถานะสลิปของฉันให้หน่อย", "order"),
        ("ขอยกเลิกคำสั่งซื้อ", "order"),
        # English - FAQ
        ("What is your warranty policy?", "faq"),
        ("How do refunds work?", "faq"),
        ("How long does standard shipping take?", "faq"),
        ("How to register an account?", "faq"),
        # Thai - FAQ
        ("นโยบายการรับประกันสินค้ากี่วันครับ", "faq"),
        ("ขั้นตอนการคืนเงินเป็นยังไง", "faq"),
        ("จัดส่งมาตรฐานใช้เวลากี่วัน", "faq"),
        ("วิธีสมัครสมาชิกทำยังไง", "faq"),
        # English & Thai - General / out-of-scope
        ("Hello there!", "general"),
        ("What is the weather in Tokyo today?", "general"),
        ("สวัสดีครับ", "general"),
        ("ช่วยเขียนโค้ด Fibonacci ให้หน่อย", "general"),
    ],
)
def test_supervisor_routing_bilingual(query: str, expected_route: str):
    assert supervisor.classify_intent_rule_based(query) == expected_route


# ---------------------------------------------------------------------------
# Order Agent strict authentication guard
# ---------------------------------------------------------------------------

def test_order_agent_blocks_unauthenticated_user_en():
    result = chatbot_graph.run_chatbot(
        "Where is my order?",
        user_context={"is_authenticated": False},
    )
    assert result["next_agent"] == "order"
    assert result["requires_auth"] is True
    assert result["suggested_action"] == "SIGN_IN"
    assert result["agent_outputs"]["order"]["status"] == "auth_required"
    assert "sign in" in result["final_response"].lower()


def test_order_agent_blocks_missing_user_id_th():
    result = chatbot_graph.run_chatbot(
        "เช็กสถานะออเดอร์ของฉันหน่อย",
        user_context={"is_authenticated": True, "user_id": ""},
    )
    assert result["next_agent"] == "order"
    assert result["requires_auth"] is True
    assert result["suggested_action"] == "SIGN_IN"
    assert result["agent_outputs"]["order"]["status"] == "auth_required"
    assert "เข้าสู่ระบบ" in result["final_response"]


def test_order_agent_allows_verified_user_into_skeleton():
    result = chatbot_graph.run_chatbot(
        "Check my order status",
        user_context={"is_authenticated": True, "user_id": "user-uuid-123"},
    )
    assert result["next_agent"] == "order"
    assert result["requires_auth"] is False
    assert result["agent_outputs"]["order"]["status"] == "db_unavailable"
    assert result["agent_outputs"]["order"]["user_id"] == "user-uuid-123"
    assert result["llm_mode"] == "fallback_no_key"


# ---------------------------------------------------------------------------
# FAQ Agent retrieval from faq_policies.md
# ---------------------------------------------------------------------------

def test_faq_retriever_loads_migrated_policies():
    retriever = faq_agent.MarkdownSectionRetriever()
    warranty_hits = retriever.search("warranty defect 30 days")
    assert len(warranty_hits) >= 1
    assert "warranty" in warranty_hits[0]["title"].lower()
    assert "30 days" in warranty_hits[0]["content"]

    refund_hits = retriever.search("นโยบายการคืนเงิน")
    assert len(refund_hits) >= 1
    assert "refund" in refund_hits[0]["title"].lower()

    shipping_hits = retriever.search("standard shipping tracking 48 hours")
    assert len(shipping_hits) >= 1
    assert "shipping" in shipping_hits[0]["title"].lower()
    assert "3-5 business days" in shipping_hits[0]["content"]


def test_faq_graph_end_to_end_returns_sources_and_fallback_mode():
    result = chatbot_graph.run_chatbot("นโยบายการรับประกันสินค้ามีกี่วัน")
    assert result["next_agent"] == "faq"
    assert result["llm_mode"] == "fallback_no_key"
    assert result["agent_outputs"]["faq"]["mode"] == "retrieval_only"
    assert len(result["sources"]) >= 1
    assert "30" in result["final_response"]


def test_product_and_general_graph_paths():
    product_res = chatbot_graph.run_chatbot("Do you have a linen shirt in stock?")
    assert product_res["next_agent"] == "product"
    assert product_res["agent_outputs"]["product"]["status"] == "db_unavailable"
    assert product_res["suggested_action"] == "BROWSE_CATALOG"
    assert product_res["llm_mode"] == "fallback_no_key"

    general_res = chatbot_graph.run_chatbot("Hello!")
    assert general_res["next_agent"] == "general"
    assert general_res["final_response"]
    assert general_res["llm_mode"] == "fallback_no_key"


def test_clean_yuzu_response_sanitizes_markdown_and_stray_thai_dash():
    from app.services.chatbot.formatter import clean_yuzu_response

    raw = "## **นโยบาย**\nคำ—สั่งซื้อ __รับประกัน__ 30 วัน\n\n\n- จัดส่งภายใน 3-5 วันค้าบ\n- รหัส #ord-alice-1001"
    cleaned = clean_yuzu_response(raw)
    assert "**" not in cleaned
    assert "__" not in cleaned
    assert "## " not in cleaned
    assert "คำสั่งซื้อ" in cleaned
    assert "รับประกัน 30 วัน" in cleaned
    assert "\n\n\n" not in cleaned
    assert "- จัดส่งภายใน 3-5 วันค้าบ" in cleaned
    assert "ord-alice-1001" in cleaned
