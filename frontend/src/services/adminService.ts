import type {
  AdminDeleteResponse,
  AdminOrder,
  AdminOrderListParams,
  AdminOrderStatus,
  AdminProduct,
  AdminProductCreatePayload,
  AdminProductDeleteResponse,
  AdminProductListParams,
  AdminProductUpdatePayload,
  AdminStatsResponse,
  AdminUser,
  AdminUserCreatePayload,
  AdminUserListParams,
  AdminUserUpdatePayload,
} from "../types/admin";
import type { UserRole } from "../types/marketplace";
import { apiUrl } from "./apiClient";
import { authService } from "./authService";

function getAuthHeaders(includeJson = false): HeadersInit {
  const token = authService.getToken();
  if (!token) {
    throw new Error("Authentication required. Please sign in as an admin.");
  }
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };
  if (includeJson) {
    headers["Content-Type"] = "application/json";
  }
  return headers;
}

async function handleResponse<T>(response: Response, fallbackMessage: string): Promise<T> {
  if (!response.ok) {
    let detail = fallbackMessage;
    try {
      const errorData = await response.json();
      if (errorData?.detail) {
        detail = Array.isArray(errorData.detail)
          ? errorData.detail.map((d: { msg?: string }) => d.msg || "").join(", ")
          : String(errorData.detail);
      }
    } catch {
      // Keep fallback message
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function buildQuery(params: Record<string, string | number | boolean | undefined>): string {
  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") {
      searchParams.set(key, String(value));
    }
  }
  const query = searchParams.toString();
  return query ? `?${query}` : "";
}

export const adminService = {
  async getStats(lowStockThreshold = 5): Promise<AdminStatsResponse> {
    const query = buildQuery({ low_stock_threshold: lowStockThreshold });
    const response = await fetch(apiUrl(`/api/admin/stats${query}`), {
      method: "GET",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminStatsResponse>(response, "Failed to load dashboard stats.");
  },

  async listProducts(params: AdminProductListParams = {}): Promise<AdminProduct[]> {
    const query = buildQuery({
      search: params.search?.trim(),
      is_active: params.is_active,
      low_stock_only: params.low_stock_only,
      low_stock_threshold: params.low_stock_threshold,
      limit: params.limit,
      offset: params.offset,
    });
    const response = await fetch(apiUrl(`/api/admin/products${query}`), {
      method: "GET",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminProduct[]>(response, "Failed to load products.");
  },

  async createProduct(payload: AdminProductCreatePayload): Promise<AdminProduct> {
    const response = await fetch(apiUrl("/api/admin/products"), {
      method: "POST",
      headers: getAuthHeaders(true),
      body: JSON.stringify(payload),
    });
    return handleResponse<AdminProduct>(response, "Failed to create product.");
  },

  async updateProduct(
    productId: string,
    payload: AdminProductUpdatePayload,
  ): Promise<AdminProduct> {
    const response = await fetch(apiUrl(`/api/admin/products/${productId}`), {
      method: "PATCH",
      headers: getAuthHeaders(true),
      body: JSON.stringify(payload),
    });
    return handleResponse<AdminProduct>(response, "Failed to update product.");
  },

  async deactivateProduct(
    productId: string,
    hard = false,
  ): Promise<AdminProductDeleteResponse> {
    const query = hard ? "?hard=true" : "";
    const response = await fetch(apiUrl(`/api/admin/products/${productId}${query}`), {
      method: "DELETE",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminProductDeleteResponse>(
      response,
      "Failed to delete product.",
    );
  },

  async listOrders(params: AdminOrderListParams = {}): Promise<AdminOrder[]> {
    const query = buildQuery({
      status: params.status,
      limit: params.limit,
      offset: params.offset,
    });
    const response = await fetch(apiUrl(`/api/admin/orders${query}`), {
      method: "GET",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminOrder[]>(response, "Failed to load orders.");
  },

  async getOrder(orderId: string): Promise<AdminOrder> {
    const response = await fetch(apiUrl(`/api/admin/orders/${orderId}`), {
      method: "GET",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminOrder>(response, "Failed to load order details.");
  },

  async updateOrderStatus(
    orderId: string,
    status: AdminOrderStatus,
  ): Promise<AdminOrder> {
    const response = await fetch(apiUrl(`/api/admin/orders/${orderId}/status`), {
      method: "PATCH",
      headers: getAuthHeaders(true),
      body: JSON.stringify({ status }),
    });
    return handleResponse<AdminOrder>(response, "Failed to update order status.");
  },

  async listUsers(params: AdminUserListParams = {}): Promise<AdminUser[]> {
    const query = buildQuery({
      role: params.role,
      search: params.search?.trim(),
      limit: params.limit,
      offset: params.offset,
    });
    const response = await fetch(apiUrl(`/api/admin/users${query}`), {
      method: "GET",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminUser[]>(response, "Failed to load users.");
  },

  async createUser(payload: AdminUserCreatePayload): Promise<AdminUser> {
    const response = await fetch(apiUrl("/api/admin/users"), {
      method: "POST",
      headers: getAuthHeaders(true),
      body: JSON.stringify(payload),
    });
    return handleResponse<AdminUser>(response, "Failed to create user.");
  },

  async updateUser(
    userId: string,
    payload: AdminUserUpdatePayload,
  ): Promise<AdminUser> {
    const response = await fetch(apiUrl(`/api/admin/users/${userId}`), {
      method: "PATCH",
      headers: getAuthHeaders(true),
      body: JSON.stringify(payload),
    });
    return handleResponse<AdminUser>(response, "Failed to update user.");
  },

  async updateUserRole(userId: string, role: UserRole): Promise<AdminUser> {
    const response = await fetch(apiUrl(`/api/admin/users/${userId}/role`), {
      method: "PATCH",
      headers: getAuthHeaders(true),
      body: JSON.stringify({ role }),
    });
    return handleResponse<AdminUser>(response, "Failed to update user role.");
  },

  async deleteUser(userId: string): Promise<AdminDeleteResponse> {
    const response = await fetch(apiUrl(`/api/admin/users/${userId}`), {
      method: "DELETE",
      headers: getAuthHeaders(),
    });
    return handleResponse<AdminDeleteResponse>(response, "Failed to delete user.");
  },
};
