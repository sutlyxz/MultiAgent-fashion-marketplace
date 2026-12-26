"""FAQ Agent with a pluggable knowledge retrieval interface.

Phase 3 reads ``knowledge/faq_policies.md`` directly using a lightweight
keyword/section matcher returning exact policy text and section citations.
The ``KnowledgeRetriever`` protocol allows swapping in a Vector DB / RAG
retriever (e.g., ChromaDB or pgvector) later without rewriting the graph.
"""

from __future__ import annotations

import logging
import re
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol

from app.services.chatbot.state import ChatbotState, get_latest_user_message

logger = logging.getLogger(__name__)

DEFAULT_FAQ_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "faq_policies.md"

_DEFECT_ACTION_KEYWORDS = (
    "broken",
    "damaged",
    "defect",
    "torn",
    "ชำรุด",
    "เสียหาย",
    "มีตำหนิ",
)


class KnowledgeRetriever(Protocol):
    """Protocol for FAQ / policy retrieval backends (Markdown today, RAG later)."""

    def search(self, query: str, top_k: int = 2) -> List[Dict[str, Any]]:
        ...


def _parse_markdown_sections(markdown_text: str, source_name: str) -> List[Dict[str, Any]]:
    """Split a Markdown document into searchable ``##`` sections."""
    sections: List[Dict[str, Any]] = []
    current_title: Optional[str] = None
    current_lines: List[str] = []
    current_keywords: List[str] = []

    def _flush() -> None:
        if current_title is None:
            return
        body = "\n".join(current_lines).strip()
        body = re.sub(r"\n?---\s*$", "", body).strip()
        if not body:
            return
        sections.append(
            {
                "title": current_title,
                "keywords": current_keywords,
                "content": body,
                "source": source_name,
            }
        )

    for line in markdown_text.splitlines():
        if line.startswith("## "):
            _flush()
            current_title = line[3:].strip()
            current_lines = []
            current_keywords = []
        elif current_title is not None:
            if line.lower().startswith("keywords:"):
                raw_kw = line.split(":", 1)[1]
                current_keywords = [kw.strip().lower() for kw in raw_kw.split(",") if kw.strip()]
            else:
                current_lines.append(line)

    _flush()
    return sections


def _tokenize_english(text: str) -> List[str]:
    """Extract lowercase alphanumeric tokens for English keyword overlap."""
    return re.findall(r"[a-z0-9]{2,}", text.lower())


@lru_cache(maxsize=8)
def _load_parsed_faq_sections(path_str: str, mtime_ns: int) -> List[Dict[str, Any]]:
    """Read and parse ``faq_policies.md`` once per file path and mtime."""
    faq_path = Path(path_str)
    raw = faq_path.read_text(encoding="utf-8")
    return _parse_markdown_sections(raw, faq_path.name)


def clear_faq_cache() -> None:
    """Clear the cached FAQ policy sections."""
    _load_parsed_faq_sections.cache_clear()


class MarkdownSectionRetriever:
    """Simple, deterministic retriever backed by ``faq_policies.md``."""

    def __init__(self, faq_path: Optional[Path] = None):
        self.faq_path = Path(faq_path) if faq_path else DEFAULT_FAQ_PATH
        self._sections: Optional[List[Dict[str, Any]]] = None

    @property
    def sections(self) -> List[Dict[str, Any]]:
        if not self.faq_path.exists():
            logger.warning("FAQ knowledge base file not found: %s", self.faq_path)
            self._sections = []
            return self._sections

        mtime_ns = self.faq_path.stat().st_mtime_ns
        self._sections = _load_parsed_faq_sections(str(self.faq_path.resolve()), mtime_ns)
        return self._sections

    def reload(self) -> None:
        """Clear cached sections so updates to the Markdown file take effect."""
        self._sections = None
        clear_faq_cache()

    def search(self, query: str, top_k: int = 2) -> List[Dict[str, Any]]:
        """Score sections by keyword substring matches (works for Thai & English)."""
        query_lower = (query or "").strip().lower()
        if not query_lower:
            return []

        en_tokens = set(_tokenize_english(query_lower))
        scored: List[Dict[str, Any]] = []

        for section in self.sections:
            score = 0
            title_lower = section["title"].lower()
            content_lower = section["content"].lower()

            # 1. Curated keywords (strongest signal; handles Thai without spaces)
            for kw in section["keywords"]:
                if kw in query_lower:
                    score += 4 if len(kw) >= 4 else 2

            # 2. Title token / phrase overlap
            if any(tok in title_lower for tok in en_tokens):
                score += 2

            # 3. Content token overlap
            for tok in en_tokens:
                if tok in content_lower:
                    score += 1

            if score > 0:
                scored.append(
                    {
                        "title": section["title"],
                        "content": section["content"],
                        "source": section["source"],
                        "score": score,
                    }
                )

        scored.sort(key=lambda item: (-item["score"], item["title"]))
        return scored[:top_k]


default_faq_retriever = MarkdownSectionRetriever()


def _is_thai(text: str) -> bool:
    return bool(re.search(r"[\u0E00-\u0E7F]", text or ""))


def _format_retrieval_fallback(query: str, matches: List[Dict[str, Any]]) -> str:
    thai = _is_thai(query)
    if not matches:
        if thai:
            return (
                "ขอโทษนะงับ ตอนนี้ยูซุยังไม่พบข้อมูลนโยบายที่ตรงกับคำถามนี้ในเอกสาร FAQ ของ Clothify ค้าบ\n"
                "นุดติดต่อฝ่ายสนับสนุนลูกค้าเพื่อรับข้อมูลที่ยืนยันแล้วได้เลยน้าค้าบ"
            )
        return (
            "We could not find a matching policy in Clothify's current FAQ documentation. "
            "Please reach out to Clothify support for confirmed details."
        )

    parts: List[str] = []
    header = "ข้อมูลจากนโยบายของ Clothify น้าค้าบ:" if thai else "From Clothify's policy documentation:"
    parts.append(header)
    for item in matches:
        clean_content = item["content"].replace("**", "")
        parts.append(f"\n{item['title']}\n{clean_content}\n(Source: {item['source']} — {item['title']})")
    return "\n".join(parts).strip()


def _detect_suggested_action(query: str) -> Optional[str]:
    q_lower = (query or "").lower()
    if any(kw in q_lower for kw in _DEFECT_ACTION_KEYWORDS):
        return "SUBMIT_WARRANTY_CLAIM"
    return None


def faq_agent_node(
    state: ChatbotState,
    retriever: Optional[KnowledgeRetriever] = None,
) -> Dict[str, Any]:
    """Retrieve relevant FAQ policy excerpts and return structured matches.

    Does not invoke an LLM inside the sub-agent so the Supervisor synthesizer
    can perform a single grounded LLM call when live Gemini mode is active.
    """
    t_start = time.perf_counter()
    query = get_latest_user_message(state.get("messages"))
    active_retriever = retriever or default_faq_retriever
    matches = active_retriever.search(query, top_k=2)

    answer = _format_retrieval_fallback(query, matches)
    sources = [
        {"type": "faq", "title": m["title"], "source": m["source"], "score": m["score"]}
        for m in matches
    ]

    suggested_action = _detect_suggested_action(query)
    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    logger.info(
        "[chatbot.faq] retrieval=%.2fms matches=%d",
        elapsed_ms,
        len(matches),
    )

    agent_outputs = dict(state.get("agent_outputs") or {})
    agent_outputs["faq"] = {
        "agent": "faq",
        "status": "answered" if matches else "no_match",
        "mode": "retrieval_only",
        "message": answer,
        "matches": matches,
    }

    result: Dict[str, Any] = {
        "agent_outputs": agent_outputs,
        "sources": sources,
        "requires_auth": False,
    }
    if suggested_action:
        result["suggested_action"] = suggested_action
    return result
