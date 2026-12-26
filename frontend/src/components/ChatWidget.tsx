import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { chatService, type ChatSource } from "../services/chatService";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  timestamp: string;
  agentUsed?: string | null;
  sources?: ChatSource[];
  mode?: string | null;
  requiresAuth?: boolean;
  suggestedAction?: string | null;
  isError?: boolean;
}

const STORAGE_MESSAGES_KEY = "clothify_chat_messages";
const STORAGE_SESSION_KEY = "clothify_chat_session_id";

const QUICK_SUGGESTIONS: Array<{
  label: string;
  prompt: string;
  instantReply?: {
    content: string;
    suggestedAction?: string;
    agentUsed?: string;
  };
}> = [
  {
    label: "ค้นหาสินค้า",
    prompt: "ค้นหาสินค้า",
    instantReply: {
      content:
        "ยูซุยินดีช่วยค้นหาสินค้าค้าบ\nนุดพิมพ์ประเภทสินค้า สี หรือช่วงราคา\nที่สนใจได้เยย",
      suggestedAction: "BROWSE_CATALOG",
      agentUsed: "product",
    },
  },
  {
    label: "เช็กสต็อก",
    prompt: "เช็กสต็อก",
    instantReply: {
      content:
        "ยูซุจะเช็กสต็อกแบบเรียลไทม์ให้เลยค้าบ\nนุดพิมพ์ชื่อสินค้า พร้อมสีหรือไซซ์\nที่ต้องการเช็กมาเลยน้าบ",
      agentUsed: "product",
    },
  },
  { label: "เช็กออเดอร์", prompt: "เช็กสถานะออเดอร์ของฉันให้หน่อย" },
  { label: "นโยบายการจัดส่ง", prompt: "จัดส่งมาตรฐานใช้เวลากี่วัน" },
];

function createId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function loadOrCreateSessionId(): string {
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      const existing = window.localStorage.getItem(STORAGE_SESSION_KEY);
      if (existing && existing.trim()) {
        return existing;
      }
      const next = createId("session");
      window.localStorage.setItem(STORAGE_SESSION_KEY, next);
      return next;
    }
  } catch {
    // Ignore storage access errors
  }
  return createId("session");
}

function loadSavedMessages(): ChatMessage[] {
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      const raw = window.localStorage.getItem(STORAGE_MESSAGES_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.filter(
          (item): item is ChatMessage =>
            item &&
            typeof item.id === "string" &&
            (item.role === "user" || item.role === "assistant") &&
            typeof item.content === "string",
        );
      }
    }
  } catch {
    // Ignore corrupt localStorage data
  }
  return [];
}

function formatAgentLabel(agent: string | null | undefined): string | null {
  if (!agent) return null;
  switch (agent.toLowerCase()) {
    case "product":
      return "Catalog";
    case "order":
      return "Order";
    case "faq":
      return "Policy";
    case "general":
      return "Concierge";
    default:
      return agent;
  }
}

export function ChatWidget() {
  const [isOpen, setIsOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>(() => loadSavedMessages());
  const [sessionId, setSessionId] = useState<string>(() => loadOrCreateSessionId());
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const endOfMessagesRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  // Persist conversation history across page navigation
  useEffect(() => {
    try {
      if (typeof window !== "undefined" && window.localStorage) {
        if (messages.length === 0) {
          window.localStorage.removeItem(STORAGE_MESSAGES_KEY);
        } else {
          window.localStorage.setItem(STORAGE_MESSAGES_KEY, JSON.stringify(messages));
        }
      }
    } catch {
      // Ignore storage write errors
    }
  }, [messages]);

  useEffect(() => {
    try {
      if (typeof window !== "undefined" && window.localStorage) {
        window.localStorage.setItem(STORAGE_SESSION_KEY, sessionId);
      }
    } catch {
      // Ignore storage write errors
    }
  }, [sessionId]);

  useEffect(() => {
    if (isOpen) {
      endOfMessagesRef.current?.scrollIntoView({ behavior: "smooth" });
      inputRef.current?.focus();
    }
  }, [isOpen, messages, isLoading]);

  const handleClearChat = () => {
    const freshSessionId = createId("session");
    setMessages([]);
    setSessionId(freshSessionId);
    setInput("");
    try {
      if (typeof window !== "undefined" && window.localStorage) {
        window.localStorage.removeItem(STORAGE_MESSAGES_KEY);
        window.localStorage.setItem(STORAGE_SESSION_KEY, freshSessionId);
      }
    } catch {
      // Ignore storage errors
    }
  };

  const submitMessage = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed || isLoading) return;

    const userMsg: ChatMessage = {
      id: createId("user"),
      role: "user",
      content: trimmed,
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setIsLoading(true);

    try {
      const result = await chatService.sendMessage({
        message: trimmed,
        session_id: sessionId,
      });

      if (result.session_id && result.session_id !== sessionId) {
        setSessionId(result.session_id);
      }

      const botMsg: ChatMessage = {
        id: createId("bot"),
        role: "assistant",
        content: result.response,
        timestamp: new Date().toISOString(),
        agentUsed: result.agent_used,
        sources: result.sources,
        mode: result.mode,
        requiresAuth: result.requires_auth,
        suggestedAction: result.suggested_action,
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch (err) {
      const fallbackText =
        err instanceof Error
          ? err.message
          : "Unable to reach Clothify Concierge right now. Please try again.";
      const errorMsg: ChatMessage = {
        id: createId("err"),
        role: "assistant",
        content: fallbackText,
        timestamp: new Date().toISOString(),
        isError: true,
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleQuickTopic = (item: (typeof QUICK_SUGGESTIONS)[number]) => {
    if (!item.instantReply) {
      void submitMessage(item.prompt);
      return;
    }
    if (isLoading) return;

    const now = new Date().toISOString();
    const userMsg: ChatMessage = {
      id: createId("user"),
      role: "user",
      content: item.prompt,
      timestamp: now,
    };
    const botMsg: ChatMessage = {
      id: createId("bot"),
      role: "assistant",
      content: item.instantReply.content,
      timestamp: now,
      agentUsed: item.instantReply.agentUsed,
      suggestedAction: item.instantReply.suggestedAction,
    };
    setMessages((prev) => [...prev, userMsg, botMsg]);
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    void submitMessage(input);
  };

  const showMockBanner = messages.some((m) => m.role === "assistant" && m.mode === "mock");

  return (
    <>
      {/* Expandable Editorial Chat Drawer */}
      {isOpen && (
        <section
          aria-label="Clothify Concierge Chat"
          className="fixed bottom-20 right-4 sm:right-6 z-40 flex h-[min(560px,calc(100vh-7.5rem))] w-[calc(100vw-2rem)] sm:w-[390px] flex-col border border-borderIvory bg-paper shadow-2xl"
        >
          {/* Header */}
          <header className="flex items-center justify-between border-b border-borderIvory bg-white/95 px-5 py-4">
            <div className="flex items-center gap-3 min-w-0">
              <img
                src="/yuzu-avatar.png"
                alt="Yuzu"
                className="h-8 w-8 shrink-0 rounded-full border border-borderIvory bg-white object-cover"
              />
              <div className="flex items-center gap-2 min-w-0">
                <p className="font-display text-lg font-medium uppercase tracking-[0.18em] text-ink">
                  YUZU
                </p>
                {showMockBanner && (
                  <span
                    className="border border-borderIvory bg-paper px-1.5 py-0.5 text-[9px] uppercase tracking-[0.14em] text-ink/60"
                    title="Running without live Gemini API key; responses are grounded directly in Clothify DB & policies."
                  >
                    Mock Mode
                  </span>
                )}
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              {messages.length > 0 && (
                <button
                  type="button"
                  onClick={handleClearChat}
                  title="New chat"
                  className="px-2 py-1 text-[10px] uppercase tracking-[0.14em] text-ink/60 transition hover:text-ink"
                >
                  Clear
                </button>
              )}
              <button
                type="button"
                aria-label="Close chat drawer"
                onClick={() => setIsOpen(false)}
                className="p-1.5 text-ink/65 transition hover:text-ink"
              >
                <svg className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
          </header>

          {/* Messages Area */}
          <div className="flex-1 overflow-y-auto px-4 py-4 space-y-3 bg-paper">
            {messages.length === 0 && (
              <div className="space-y-4 py-2">
                <div className="h-auto w-full border border-borderIvory bg-white px-5 py-5 text-sm leading-[1.8] tracking-normal text-ink">
                  <p className="eyebrow mb-1.5 text-ink/50">Welcome</p>
                  <p className="break-words">
                    สวัสดีค้าบ นี่ยูซุเองน้า นุดสามารถสอบถามเรื่องสินค้า สต็อก สถานะคำสั่งซื้อ หรือนโยบายร้านค้าทั้งภาษาไทยและอังกฤษกับเค้าได้เลยนะงับ
                  </p>
                </div>

                <div>
                  <p className="mb-2 text-[10px] uppercase tracking-[0.18em] text-ink/50">
                    Quick Topics
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {QUICK_SUGGESTIONS.map((item) => (
                      <button
                        key={item.label}
                        type="button"
                        onClick={() => handleQuickTopic(item)}
                        className="border border-borderIvory bg-white/90 px-3 py-1.5 text-xs text-ink/85 transition hover:border-ink hover:text-ink"
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {messages.map((msg) => {
              const isUser = msg.role === "user";
              const agentLabel = formatAgentLabel(msg.agentUsed);
              const needsSignIn =
                msg.requiresAuth || msg.suggestedAction === "SIGN_IN";

              return (
                <div
                  key={msg.id}
                  className={
                    isUser
                      ? "flex flex-col items-end"
                      : "flex items-start gap-2.5"
                  }
                >
                  {!isUser && (
                    <img
                      src="/yuzu-avatar.png"
                      alt="Yuzu"
                      className="mt-0.5 h-7 w-7 shrink-0 rounded-full border border-borderIvory bg-white object-cover"
                    />
                  )}
                  <div
                    className={
                      isUser
                        ? "flex max-w-[88%] flex-col items-end"
                        : "flex min-w-0 flex-1 flex-col items-start"
                    }
                  >
                    <div
                      className={`max-w-[92%] whitespace-pre-line px-4 py-3 text-[13px] leading-[1.8] ${
                        isUser
                          ? "max-w-full bg-ink text-paper"
                          : msg.isError
                            ? "border border-clay/50 bg-white text-ink"
                            : "border border-borderIvory bg-white text-ink"
                      }`}
                    >
                      {msg.content}
                    </div>

                    {/* Action button for unauthenticated order queries */}
                    {!isUser && needsSignIn && (
                      <Link
                        to="/login"
                        onClick={() => setIsOpen(false)}
                        className="mt-2 inline-flex items-center gap-1.5 border border-ink bg-ink px-3.5 py-2 text-[11px] font-medium uppercase tracking-[0.16em] text-paper transition hover:bg-[#383a34]"
                      >
                        <span>Sign In / เข้าสู่ระบบ</span>
                        <svg className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" d="M13.5 4.5L21 12m0 0l-7.5 7.5M21 12H3" />
                        </svg>
                      </Link>
                    )}

                    {/* Subtle contextual links */}
                    {!isUser && !needsSignIn && msg.suggestedAction === "BROWSE_CATALOG" && (
                      <Link
                        to="/products"
                        onClick={() => setIsOpen(false)}
                        className="mt-1.5 text-[11px] uppercase tracking-[0.14em] text-ink/70 underline underline-offset-4 transition hover:text-ink"
                      >
                        Browse Shop
                      </Link>
                    )}
                    {!isUser && !needsSignIn && msg.suggestedAction === "VIEW_MY_ORDERS" && (
                      <Link
                        to="/account/orders"
                        onClick={() => setIsOpen(false)}
                        className="mt-1.5 text-[11px] uppercase tracking-[0.14em] text-ink/70 underline underline-offset-4 transition hover:text-ink"
                      >
                        View My Orders
                      </Link>
                    )}

                    {/* Subtle metadata: agent label + sources */}
                    {!isUser && (agentLabel || (msg.sources && msg.sources.length > 0)) && (
                      <div className="mt-1.5 flex max-w-[92%] flex-wrap items-center gap-1.5 text-[10px] text-ink/55">
                        {agentLabel && (
                          <span className="border border-borderIvory/80 bg-white/70 px-1.5 py-0.5 uppercase tracking-[0.14em]">
                            {agentLabel}
                          </span>
                        )}
                        {msg.sources?.map((src, idx) => {
                          const key = `${msg.id}-src-${idx}`;
                          if (src.type === "product" && src.product_id) {
                            return (
                              <Link
                                key={key}
                                to={`/products/${src.product_id}`}
                                onClick={() => setIsOpen(false)}
                                className="border border-borderIvory bg-white/80 px-1.5 py-0.5 transition hover:border-ink hover:text-ink"
                              >
                                {src.name || "Product"}
                              </Link>
                            );
                          }
                          if (src.type === "order" && src.order_id) {
                            return (
                              <Link
                                key={key}
                                to={`/account/orders/${src.order_id}`}
                                onClick={() => setIsOpen(false)}
                                className="border border-borderIvory bg-white/80 px-1.5 py-0.5 transition hover:border-ink hover:text-ink"
                              >
                                Order #{src.order_id.slice(0, 8)}
                              </Link>
                            );
                          }
                          if (src.type === "faq" && src.title) {
                            return (
                              <span
                                key={key}
                                className="border border-borderIvory/70 bg-paper px-1.5 py-0.5 text-ink/60"
                              >
                                {src.title}
                              </span>
                            );
                          }
                          return null;
                        })}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}

            {isLoading && (
              <div className="flex items-start gap-2.5">
                <img
                  src="/yuzu-avatar.png"
                  alt="Yuzu"
                  className="mt-0.5 h-7 w-7 shrink-0 rounded-full border border-borderIvory bg-white object-cover"
                />
                <div
                  aria-live="polite"
                  className="inline-flex items-center gap-1.5 border border-borderIvory bg-white px-4 py-3 text-ink/60"
                >
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ink/45" />
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ink/45 [animation-delay:150ms]" />
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-ink/45 [animation-delay:300ms]" />
                </div>
              </div>
            )}

            <div ref={endOfMessagesRef} />
          </div>

          {/* Input Form */}
          <form
            onSubmit={handleSubmit}
            className="flex items-center gap-2 border-t border-borderIvory bg-white/95 p-3"
          >
            <input
              ref={inputRef}
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={isLoading}
              placeholder="สอบถามสินค้า ออเดอร์ หรือนโยบาย..."
              aria-label="Message Clothify Concierge"
              className="field flex-1 py-2.5 text-[13px]"
            />
            <button
              type="submit"
              disabled={isLoading || !input.trim()}
              aria-label="Send message"
              className="button-primary shrink-0 px-4 py-2.5 text-[11px]"
            >
              Send
            </button>
          </form>
        </section>
      )}

      {/* Floating Chat Toggle Button (bottom-right) */}
      <button
        type="button"
        id="clothify-chat-toggle"
        aria-label={isOpen ? "Close Clothify Concierge" : "Open Clothify Concierge"}
        aria-expanded={isOpen}
        onClick={() => setIsOpen((prev) => !prev)}
        className="fixed bottom-5 right-4 sm:right-6 z-40 inline-flex h-12 items-center gap-2.5 border border-ink bg-ink px-4 text-paper shadow-lg transition hover:bg-[#383a34]"
      >
        {isOpen ? (
          <svg className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
          </svg>
        ) : (
          <svg className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.5" viewBox="0 0 24 24">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M8.625 9.75a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H8.25m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0H12m4.125 0a.375.375 0 11-.75 0 .375.375 0 01.75 0zm0 0h-.375m-13.5 3.01c0 1.6 1.123 2.994 2.707 3.227 1.087.16 2.185.283 3.293.369V21l4.184-4.183a1.14 1.14 0 01.778-.332 48.294 48.294 0 005.83-.498c1.585-.233 2.708-1.626 2.708-3.228V6.741c0-1.602-1.123-2.995-2.707-3.228A48.394 48.394 0 0012 3c-2.392 0-4.744.175-7.043.513C3.373 3.746 2.25 5.14 2.25 6.741v6.018z"
            />
          </svg>
        )}
        <span className="font-sans text-[11px] font-medium uppercase tracking-[0.18em]">
          {isOpen ? "Close" : "Concierge"}
        </span>
      </button>
    </>
  );
}
