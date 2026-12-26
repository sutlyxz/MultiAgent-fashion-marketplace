"""LangGraph StateGraph assembly for Clothify's Customer Support Chatbot.

Topology (single-agent routing for clear observability & debugging):

    supervisor --(product)--> product -----> synthesize --> END
               --(order)----> order -------> synthesize --> END
               --(faq)------> faq ---------> synthesize --> END
               --(general)--> synthesize --------------> END

The SQLAlchemy ``Session`` is injected via LangGraph's
``config={"configurable": {"db": db}}`` so database connections are never
serialized into graph state.
"""

import logging
import time
from functools import lru_cache
from typing import Any, Dict, Optional

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.services.chatbot.agents.faq_agent import faq_agent_node
from app.services.chatbot.agents.order_agent import order_agent_node
from app.services.chatbot.agents.product_agent import product_agent_node
from app.services.chatbot.agents.supervisor import (
    supervisor_router_node,
    supervisor_synthesize_node,
)
from app.services.chatbot.formatter import clean_yuzu_response
from app.services.chatbot.state import AgentRoute, ChatbotState, UserContext

logger = logging.getLogger(__name__)


def _route_from_supervisor(state: ChatbotState) -> str:
    """Conditional edge selector mapping ``next_agent`` to the target node."""
    route: AgentRoute = state.get("next_agent") or "general"
    if route in ("product", "order", "faq"):
        return route
    return "synthesize"


def build_chatbot_graph():
    """Compile and return the Supervisor-based Multi-Agent StateGraph."""
    workflow = StateGraph(ChatbotState)

    workflow.add_node("supervisor", supervisor_router_node)
    workflow.add_node("product", product_agent_node)
    workflow.add_node("order", order_agent_node)
    workflow.add_node("faq", faq_agent_node)
    workflow.add_node("synthesize", supervisor_synthesize_node)

    workflow.set_entry_point("supervisor")

    workflow.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "product": "product",
            "order": "order",
            "faq": "faq",
            "synthesize": "synthesize",
        },
    )

    workflow.add_edge("product", "synthesize")
    workflow.add_edge("order", "synthesize")
    workflow.add_edge("faq", "synthesize")
    workflow.add_edge("synthesize", END)

    return workflow.compile()


@lru_cache(maxsize=1)
def get_compiled_chatbot_graph():
    """Return a cached compiled instance of the chatbot StateGraph."""
    return build_chatbot_graph()


def run_chatbot(
    message: str,
    user_context: Optional[UserContext] = None,
    db: Optional[Session] = None,
    order_id: Optional[str] = None,
    session_id: Optional[str] = None,
    graph: Optional[Any] = None,
) -> Dict[str, Any]:
    """Convenience runner executing one turn through the compiled chatbot graph."""
    t_start = time.perf_counter()
    compiled = graph or get_compiled_chatbot_graph()
    initial_state: ChatbotState = {
        "messages": [{"role": "user", "content": message}],
        "user_context": user_context or {"is_authenticated": False},
        "agent_outputs": {},
        "sources": [],
        "requires_auth": False,
        "suggested_action": None,
        "order_id": order_id,
        "session_id": session_id,
    }
    config = {"configurable": {"db": db}} if db is not None else None
    result = compiled.invoke(initial_state, config=config)
    if isinstance(result.get("final_response"), str):
        result["final_response"] = clean_yuzu_response(result["final_response"])
    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info(
        "[chatbot] total=%.2fms route=%s llm_mode=%s",
        elapsed_ms,
        result.get("next_agent"),
        result.get("llm_mode"),
    )
    return result
