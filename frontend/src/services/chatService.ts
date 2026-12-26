import { apiUrl } from "./apiClient";
import { authService } from "./authService";

export interface ChatSource {
  type?: "product" | "order" | "faq" | string;
  title?: string;
  source?: string;
  name?: string;
  category?: string;
  product_id?: string;
  order_id?: string;
  status?: string;
  score?: number;
  [key: string]: unknown;
}

export interface ChatRequestPayload {
  message: string;
  session_id?: string | null;
  order_id?: string | null;
}

export interface ChatResponseData {
  response: string;
  escalation_required: boolean;
  suggested_action: string | null;
  agent_used: string | null;
  sources: ChatSource[];
  mode: string | null;
  session_id: string | null;
  requires_auth: boolean;
}

function containsThai(text: string): boolean {
  return /[\u0E00-\u0E7F]/.test(text);
}

export const chatService = {
  async sendMessage(payload: ChatRequestPayload): Promise<ChatResponseData> {
    const cleanMessage = payload.message.trim();
    if (!cleanMessage) {
      throw new Error("Please enter a message before sending.");
    }

    const isThai = containsThai(cleanMessage);
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };

    const token = authService.getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    const body: Record<string, string> = {
      message: cleanMessage,
    };
    if (payload.session_id) {
      body.session_id = payload.session_id;
    }
    if (payload.order_id) {
      body.order_id = payload.order_id;
    }

    let response: Response;
    try {
      response = await fetch(apiUrl("/api/agent/chat"), {
        method: "POST",
        headers,
        body: JSON.stringify(body),
      });
    } catch {
      throw new Error(
        isThai
          ? "ไม่สามารถเชื่อมต่อบริการผู้ช่วยได้ในขณะนี้ กรุณาลองใหม่อีกครั้ง"
          : "Unable to reach Clothify Concierge right now. Please try again shortly.",
      );
    }

    if (!response.ok) {
      let detail = isThai
        ? `เกิดข้อผิดพลาดจากเซิร์ฟเวอร์ (${response.status})`
        : `Unable to process your request (${response.status}).`;
      try {
        const errorData = await response.json();
        if (typeof errorData?.detail === "string" && errorData.detail.trim()) {
          detail = errorData.detail;
        }
      } catch {
        // Keep friendly fallback error message
      }
      throw new Error(detail);
    }

    const data = await response.json();
    return {
      response: String(data?.response ?? ""),
      escalation_required: Boolean(data?.escalation_required),
      suggested_action: data?.suggested_action ?? null,
      agent_used: data?.agent_used ?? null,
      sources: Array.isArray(data?.sources) ? data.sources : [],
      mode: data?.mode ?? null,
      session_id: data?.session_id ?? payload.session_id ?? null,
      requires_auth: Boolean(data?.requires_auth),
    };
  },
};
