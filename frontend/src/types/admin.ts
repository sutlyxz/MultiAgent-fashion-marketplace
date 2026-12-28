import type { UserRole } from "./marketplace";

export type AdminOrderStatus =
  | "PENDING_PAYMENT"
  | "PAID"
  | "MANUAL_RESOLUTION_REQUIRED"
  | "CANCELLED";

export const ADMIN_ORDER_STATUSES: AdminOrderStatus[] = [
  "PENDING_PAYMENT",
  "PAID",
  "MANUAL_RESOLUTION_REQUIRED",
  "CANCELLED",
];

/**
 * Valid status transitions matching backend/app/routers/admin.py.
 * PAID and CANCELLED are terminal states.
 */
export const ALLOWED_ORDER_TRANSITIONS: Record<AdminOrderStatus, AdminOrderStatus[]> = {
  PENDING_PAYMENT: ["PAID", "MANUAL_RESOLUTION_REQUIRED", "CANCELLED"],
  MANUAL_RESOLUTION_REQUIRED: ["PAID", "CANCELLED"],
  PAID: [],
  CANCELLED: [],
};

export interface AdminStatsResponse {
  total_revenue: number;
  total_orders: number;
  orders_by_status: Record<string, number>;
  total_users: number;
  users_by_role: Record<string, number>;
  low_stock_product_count: number;
  low_stock_threshold: number;
}

export interface AdminProductVariant {
  id: string;
  product_id: string;
  variant_key: string;
  available_quantity: number;
  updated_at: string;
}

export interface AdminProduct {
  id: string;
  name: string;
  description: string;
  price: number;
  stock_quantity: number;
  category: string;
  seller_id: string;
  is_active: boolean;
  image_url: string | null;
  color: string | null;
  store_name: string | null;
  seller_name: string | null;
  variants?: AdminProductVariant[];
}

export interface AdminProductListParams {
  search?: string;
  is_active?: boolean;
  low_stock_only?: boolean;
  low_stock_threshold?: number;
  limit?: number;
  offset?: number;
}

export interface AdminProductCreatePayload {
  name: string;
  description: string;
  category: string;
  price: number;
  stock_quantity: number;
  seller_id: string;
  image_url?: string | null;
  color?: string | null;
  is_active?: boolean;
}

export interface AdminProductUpdatePayload {
  name?: string;
  description?: string;
  category?: string;
  stock_quantity?: number;
  price?: number;
  image_url?: string | null;
  color?: string | null;
  is_active?: boolean;
  seller_id?: string;
}

export interface AdminProductDeleteResponse {
  success: boolean;
  id: string;
  is_active?: boolean;
  deleted?: boolean;
  message: string;
}

export interface AdminOrderItem {
  id: string;
  product_id: string;
  stock_id: string;
  variant_key: string;
  quantity: number;
  unit_price: number;
  product_name?: string | null;
  seller_id?: string | null;
  seller_store_name?: string | null;
  seller_email?: string | null;
}

export interface AdminOrder {
  id: string;
  user_id: string;
  buyer_name?: string | null;
  buyer_email?: string | null;
  status: AdminOrderStatus;
  total_amount: number;
  created_at: string;
  updated_at: string;
  items: AdminOrderItem[];
  payment?: Record<string, unknown> | null;
  shipment?: Record<string, unknown> | null;
  shipments?: Record<string, unknown>[] | null;
}

export interface AdminOrderListParams {
  status?: AdminOrderStatus;
  limit?: number;
  offset?: number;
}

export interface AdminUser {
  id: string;
  email: string;
  role: UserRole;
  created_at: string;
  name: string | null;
  store_name: string | null;
}

export interface AdminUserCreatePayload {
  email: string;
  password: string;
  name?: string | null;
  role: UserRole;
  store_name?: string | null;
}

export interface AdminUserUpdatePayload {
  email?: string;
  password?: string;
  name?: string | null;
  role?: UserRole;
  store_name?: string | null;
}

export interface AdminDeleteResponse {
  success: boolean;
  id: string;
  message: string;
}

export interface AdminUserListParams {
  role?: UserRole;
  search?: string;
  limit?: number;
  offset?: number;
}
