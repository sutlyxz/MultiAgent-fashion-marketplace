"""Shared LangGraph state definitions for Clothify's Customer Support Chatbot."""

from typing import Annotated, Any, Dict, List, Literal, Optional
from typing_extensions import TypedDict

from langgraph.graph.message import add_messages

AgentRoute = Literal["product", "order", "faq", "general"]


class UserContext(TypedDict, total=False):
    """Authenticated user metadata injected by the API layer (JWT-verified)."""

    user_id: Optional[str]
    email: Optional[str]
    role: Optional[str]
    name: Optional[str]
    is_authenticated: bool


class ChatbotState(TypedDict, total=False):
    """State carried across the Supervisor -> Specialist -> Synthesize graph."""

    messages: Annotated[List[Any], add_messages]
    user_context: UserContext
    next_agent: AgentRoute
    agent_outputs: Dict[str, Any]
    sources: List[Dict[str, Any]]
    final_response: str
    llm_mode: Literal["live", "fallback_no_key"]
    requires_auth: bool
    suggested_action: Optional[str]
    order_id: Optional[str]
    session_id: Optional[str]


def get_latest_user_message(messages: Optional[List[Any]]) -> str:
    """Extract the text content of the most recent user/human message."""
    if not messages:
        return ""

    for msg in reversed(messages):
        if isinstance(msg, dict):
            role = str(msg.get("role") or msg.get("type") or "").lower()
            if role in ("user", "human"):
                return str(msg.get("content") or "").strip()
        else:
            msg_type = getattr(msg, "type", "").lower()
            if msg_type in ("human", "user"):
                content = getattr(msg, "content", "")
                if isinstance(content, str):
                    return content.strip()
                return str(content).strip()

    # Fallback: read the last message regardless of role
    last = messages[-1]
    if isinstance(last, dict):
        return str(last.get("content") or "").strip()
    return str(getattr(last, "content", "")).strip()
