import { useCallback, useEffect, useState } from "react";
import { ErrorMessage, Loading } from "../../components/Feedback";
import { adminService } from "../../services/adminService";
import {
  ADMIN_ORDER_STATUSES,
  ALLOWED_ORDER_TRANSITIONS,
  type AdminOrder,
  type AdminOrderStatus,
} from "../../types/admin";

function formatCurrency(amount: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(amount);
}

function statusBadgeClass(status: AdminOrderStatus): string {
  switch (status) {
    case "PAID":
      return "bg-emerald-50 text-emerald-800";
    case "PENDING_PAYMENT":
      return "bg-amber-50 text-amber-800";
    case "MANUAL_RESOLUTION_REQUIRED":
      return "bg-orange-100 text-orange-900";
    case "CANCELLED":
      return "bg-stone-200 text-stone-700";
  }
}

function uniqueStores(order: AdminOrder): string {
  const stores = Array.from(
    new Set(
      order.items
        .map((i) => i.seller_store_name || i.seller_email)
        .filter((s): s is string => Boolean(s)),
    ),
  );
  return stores.length > 0 ? stores.join(", ") : "—";
}

export function AdminOrdersPage() {
  const [orders, setOrders] = useState<AdminOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"" | AdminOrderStatus>("");

  const [selectedOrder, setSelectedOrder] = useState<AdminOrder | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const fetchOrders = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await adminService.listOrders({
        status: statusFilter || undefined,
        limit: 100,
      });
      setOrders(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load orders.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void fetchOrders();
  }, [fetchOrders]);

  async function openOrderDetail(orderId: string) {
    setDetailLoading(true);
    setError(null);
    try {
      const detail = await adminService.getOrder(orderId);
      setSelectedOrder(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load order details.");
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleStatusChange(orderId: string, nextStatus: AdminOrderStatus) {
    setUpdatingId(orderId);
    setError(null);
    setFeedback(null);
    try {
      const updated = await adminService.updateOrderStatus(orderId, nextStatus);
      setOrders((prev) => prev.map((o) => (o.id === updated.id ? updated : o)));
      if (selectedOrder?.id === updated.id) {
        setSelectedOrder(updated);
      }
      setFeedback(`Order ${updated.id.slice(0, 8)} updated to ${updated.status}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update order status.");
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="eyebrow">Fulfillment</p>
        <h1 className="mt-2 font-display text-3xl sm:text-4xl text-ink tracking-tight">
          Orders
        </h1>
      </div>

      {/* Filter */}
      <div className="flex flex-col sm:flex-row gap-3 sm:items-center border border-borderIvory bg-white/70 p-4">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as "" | AdminOrderStatus)}
          className="field sm:w-64"
          aria-label="Filter orders by status"
        >
          <option value="">All statuses</option>
          {ADMIN_ORDER_STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {feedback && (
        <p className="border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {feedback}
        </p>
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}

      {/* Table */}
      <div className="border border-borderIvory bg-white/70 overflow-x-auto">
        {loading ? (
          <Loading label="Loading orders…" />
        ) : orders.length === 0 ? (
          <p className="px-6 py-12 text-center text-sm text-ink/60">
            No orders found for the selected filter.
          </p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-borderIvory text-[11px] uppercase tracking-[0.16em] text-ink/60 bg-paper/60">
              <tr>
                <th className="px-5 py-3">Order ID</th>
                <th className="px-5 py-3">Buyer</th>
                <th className="px-5 py-3">Store(s)</th>
                <th className="px-5 py-3">Total</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3">Transition</th>
                <th className="px-5 py-3 text-right">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borderIvory/70">
              {orders.map((order) => {
                const nextOptions = ALLOWED_ORDER_TRANSITIONS[order.status] || [];
                const isTerminal = nextOptions.length === 0;
                return (
                  <tr key={order.id} className="hover:bg-paper/40">
                    <td className="px-5 py-3.5 font-mono text-xs text-ink">
                      {order.id.slice(0, 12)}…
                    </td>
                    <td className="px-5 py-3.5">
                      <p className="font-medium text-ink">{order.buyer_name || "—"}</p>
                      <p className="text-xs text-ink/60">{order.buyer_email || order.user_id}</p>
                    </td>
                    <td className="px-5 py-3.5 text-ink/75 text-xs">
                      {uniqueStores(order)}
                    </td>
                    <td className="px-5 py-3.5 font-medium">
                      {formatCurrency(order.total_amount)}
                    </td>
                    <td className="px-5 py-3.5">
                      <span
                        className={`inline-block px-2 py-0.5 text-[11px] uppercase tracking-[0.12em] ${statusBadgeClass(
                          order.status,
                        )}`}
                      >
                        {order.status}
                      </span>
                    </td>
                    <td className="px-5 py-3.5">
                      {isTerminal ? (
                        <span className="text-xs text-ink/45">Terminal</span>
                      ) : (
                        <select
                          aria-label={`Update status for order ${order.id}`}
                          defaultValue=""
                          disabled={updatingId === order.id}
                          onChange={(e) => {
                            const value = e.target.value as AdminOrderStatus;
                            if (value) {
                              void handleStatusChange(order.id, value);
                              e.target.value = "";
                            }
                          }}
                          className="border border-borderIvory bg-white px-2.5 py-1.5 text-xs focus:border-ink focus:outline-none disabled:opacity-50"
                        >
                          <option value="">Change status…</option>
                          {nextOptions.map((opt) => (
                            <option key={opt} value={opt}>
                              → {opt}
                            </option>
                          ))}
                        </select>
                      )}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <button
                        type="button"
                        onClick={() => void openOrderDetail(order.id)}
                        className="text-xs font-semibold uppercase tracking-[0.12em] text-ink hover:underline"
                      >
                        View
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Order Detail Modal */}
      {(selectedOrder || detailLoading) && (
        <div
          className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="order-detail-title"
        >
          <div className="bg-paper border border-borderIvory w-full max-w-2xl max-h-[85vh] overflow-y-auto p-6 shadow-xl">
            <div className="flex items-start justify-between gap-4 border-b border-borderIvory pb-4">
              <div>
                <p className="eyebrow">Order Detail</p>
                <h2
                  id="order-detail-title"
                  className="font-mono text-sm sm:text-base text-ink mt-1 break-all"
                >
                  {selectedOrder?.id || "Loading…"}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSelectedOrder(null)}
                className="text-xs uppercase tracking-[0.14em] text-ink/65 hover:text-ink"
              >
                Close
              </button>
            </div>

            {detailLoading && !selectedOrder ? (
              <Loading label="Loading order details…" />
            ) : selectedOrder ? (
              <div className="mt-5 space-y-5 text-sm">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div>
                    <p className="eyebrow">Status</p>
                    <p className="mt-1 font-medium text-ink">{selectedOrder.status}</p>
                  </div>
                  <div>
                    <p className="eyebrow">Total</p>
                    <p className="mt-1 font-medium text-ink">
                      {formatCurrency(selectedOrder.total_amount)}
                    </p>
                  </div>
                  <div>
                    <p className="eyebrow">Buyer</p>
                    <p className="mt-1 font-medium text-ink">
                      {selectedOrder.buyer_name || "—"}
                    </p>
                    <p className="text-xs text-ink/60 break-all">
                      {selectedOrder.buyer_email || selectedOrder.user_id}
                    </p>
                  </div>
                </div>

                <div>
                  <p className="eyebrow mb-2">Items ({selectedOrder.items.length})</p>
                  <div className="border border-borderIvory divide-y divide-borderIvory/70 bg-white/70">
                    {selectedOrder.items.map((item) => (
                      <div
                        key={item.id}
                        className="px-4 py-3 flex items-start justify-between gap-4"
                      >
                        <div>
                          <p className="font-medium text-ink">
                            {item.product_name || item.product_id}
                          </p>
                          <p className="text-xs text-ink/65 mt-0.5">
                            Store:{" "}
                            <span className="font-medium text-ink">
                              {item.seller_store_name || item.seller_email || "—"}
                            </span>
                            {item.seller_email && item.seller_store_name
                              ? ` (${item.seller_email})`
                              : ""}
                          </p>
                          <p className="text-xs text-ink/60">
                            Variant: {item.variant_key} × {item.quantity}
                          </p>
                        </div>
                        <p className="font-medium shrink-0">
                          {formatCurrency(item.unit_price * item.quantity)}
                        </p>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <p className="eyebrow mb-2">Payment</p>
                  {selectedOrder.payment ? (
                    <pre className="border border-borderIvory bg-white/70 p-3 text-xs overflow-x-auto">
                      {JSON.stringify(selectedOrder.payment, null, 2)}
                    </pre>
                  ) : (
                    <p className="text-xs text-ink/60">No payment record yet.</p>
                  )}
                </div>

                <div>
                  <p className="eyebrow mb-2">Shipments</p>
                  {selectedOrder.shipments && selectedOrder.shipments.length > 0 ? (
                    <pre className="border border-borderIvory bg-white/70 p-3 text-xs overflow-x-auto">
                      {JSON.stringify(selectedOrder.shipments, null, 2)}
                    </pre>
                  ) : (
                    <p className="text-xs text-ink/60">No shipments created yet.</p>
                  )}
                </div>
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
