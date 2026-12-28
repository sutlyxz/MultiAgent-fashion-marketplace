import { useCallback, useEffect, useState } from "react";
import { ErrorMessage, Loading } from "../../components/Feedback";
import { adminService } from "../../services/adminService";
import type { AdminProduct } from "../../types/admin";

function formatCurrency(amount: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(amount);
}

export function AdminProductsPage() {
  const [products, setProducts] = useState<AdminProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [activeFilter, setActiveFilter] = useState<"all" | "active" | "inactive">("all");
  const [lowStockOnly, setLowStockOnly] = useState(false);

  const [editing, setEditing] = useState<AdminProduct | null>(null);
  const [editStock, setEditStock] = useState("");
  const [editPrice, setEditPrice] = useState("");
  const [editActive, setEditActive] = useState(true);
  const [saving, setSaving] = useState(false);

  const [confirmDeactivate, setConfirmDeactivate] = useState<AdminProduct | null>(null);

  const fetchProducts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await adminService.listProducts({
        search: search || undefined,
        is_active: activeFilter === "all" ? undefined : activeFilter === "active",
        low_stock_only: lowStockOnly,
        low_stock_threshold: 5,
        limit: 100,
      });
      setProducts(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load products.");
    } finally {
      setLoading(false);
    }
  }, [search, activeFilter, lowStockOnly]);

  useEffect(() => {
    void fetchProducts();
  }, [fetchProducts]);

  function openEditModal(product: AdminProduct) {
    setEditing(product);
    setEditStock(String(product.stock_quantity));
    setEditPrice(String(product.price));
    setEditActive(product.is_active);
    setFeedback(null);
    setError(null);
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    const stockVal = Number(editStock);
    const priceVal = Number(editPrice);
    if (!Number.isInteger(stockVal) || stockVal < 0) {
      setError("Stock quantity must be a non-negative integer.");
      return;
    }
    if (!Number.isFinite(priceVal) || priceVal < 0) {
      setError("Price must be a non-negative number.");
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const updated = await adminService.updateProduct(editing.id, {
        stock_quantity: stockVal,
        price: priceVal,
        is_active: editActive,
      });
      setProducts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      setEditing(null);
      setFeedback(`Updated "${updated.name}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update product.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeactivate() {
    if (!confirmDeactivate) return;
    setSaving(true);
    setError(null);
    try {
      await adminService.deactivateProduct(confirmDeactivate.id);
      setProducts((prev) =>
        prev.map((p) =>
          p.id === confirmDeactivate.id ? { ...p, is_active: false } : p,
        ),
      );
      setFeedback(`Deactivated "${confirmDeactivate.name}".`);
      setConfirmDeactivate(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to deactivate product.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="eyebrow">Catalog & Inventory</p>
        <h1 className="mt-2 font-display text-3xl sm:text-4xl text-ink tracking-tight">
          Products
        </h1>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3 sm:items-center border border-borderIvory bg-white/70 p-4">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search product name or description…"
          className="field sm:max-w-xs"
        />
        <select
          value={activeFilter}
          onChange={(e) => setActiveFilter(e.target.value as "all" | "active" | "inactive")}
          className="field sm:w-44"
          aria-label="Filter by visibility"
        >
          <option value="all">All statuses</option>
          <option value="active">Active only</option>
          <option value="inactive">Inactive only</option>
        </select>
        <label className="inline-flex items-center gap-2 text-xs uppercase tracking-[0.14em] text-ink/80 cursor-pointer select-none sm:ml-auto">
          <input
            type="checkbox"
            checked={lowStockOnly}
            onChange={(e) => setLowStockOnly(e.target.checked)}
            className="accent-ink"
          />
          Low stock only (≤ 5)
        </label>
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
          <Loading label="Loading products…" />
        ) : products.length === 0 ? (
          <p className="px-6 py-12 text-center text-sm text-ink/60">
            No products match the current filters.
          </p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-borderIvory text-[11px] uppercase tracking-[0.16em] text-ink/60 bg-paper/60">
              <tr>
                <th className="px-5 py-3">Product</th>
                <th className="px-5 py-3">Category</th>
                <th className="px-5 py-3">Store</th>
                <th className="px-5 py-3">Price</th>
                <th className="px-5 py-3">Stock</th>
                <th className="px-5 py-3">Status</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borderIvory/70">
              {products.map((product) => (
                <tr key={product.id} className="hover:bg-paper/40">
                  <td className="px-5 py-3.5">
                    <p className="font-medium text-ink">{product.name}</p>
                    <p className="text-xs text-ink/50 truncate max-w-[220px]">
                      {product.id}
                    </p>
                  </td>
                  <td className="px-5 py-3.5 text-ink/75">{product.category}</td>
                  <td className="px-5 py-3.5 text-ink/75">
                    {product.store_name || product.seller_name || "—"}
                  </td>
                  <td className="px-5 py-3.5">{formatCurrency(product.price)}</td>
                  <td
                    className={`px-5 py-3.5 font-medium ${
                      product.stock_quantity <= 5 ? "text-red-800" : "text-ink"
                    }`}
                  >
                    {product.stock_quantity}
                  </td>
                  <td className="px-5 py-3.5">
                    <span
                      className={`inline-block px-2 py-0.5 text-[11px] uppercase tracking-[0.12em] ${
                        product.is_active
                          ? "bg-emerald-50 text-emerald-800"
                          : "bg-stone-200 text-stone-700"
                      }`}
                    >
                      {product.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td className="px-5 py-3.5 text-right whitespace-nowrap space-x-3">
                    <button
                      type="button"
                      onClick={() => openEditModal(product)}
                      className="text-xs font-semibold uppercase tracking-[0.12em] text-ink hover:underline"
                    >
                      Edit
                    </button>
                    {product.is_active && (
                      <button
                        type="button"
                        onClick={() => setConfirmDeactivate(product)}
                        className="text-xs font-semibold uppercase tracking-[0.12em] text-red-800 hover:underline"
                      >
                        Deactivate
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Edit Product Modal */}
      {editing && (
        <div
          className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-product-title"
        >
          <div className="bg-paper border border-borderIvory w-full max-w-md p-6 shadow-xl">
            <h2 id="edit-product-title" className="font-display text-2xl text-ink">
              Edit Product
            </h2>
            <p className="text-xs text-ink/60 mt-1">{editing.name}</p>

            <form onSubmit={handleSaveEdit} className="mt-5 space-y-4">
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="edit-stock">
                  Stock Quantity
                </label>
                <input
                  id="edit-stock"
                  type="number"
                  min={0}
                  step={1}
                  required
                  value={editStock}
                  onChange={(e) => setEditStock(e.target.value)}
                  className="field"
                />
              </div>

              <div>
                <label className="eyebrow block mb-1.5" htmlFor="edit-price">
                  Price (USD)
                </label>
                <input
                  id="edit-price"
                  type="number"
                  min={0}
                  step="0.01"
                  required
                  value={editPrice}
                  onChange={(e) => setEditPrice(e.target.value)}
                  className="field"
                />
              </div>

              <label className="flex items-center gap-2 text-sm text-ink cursor-pointer">
                <input
                  type="checkbox"
                  checked={editActive}
                  onChange={(e) => setEditActive(e.target.checked)}
                  className="accent-ink"
                />
                Visible / Active in storefront
              </label>

              <div className="flex justify-end gap-3 pt-3">
                <button
                  type="button"
                  onClick={() => setEditing(null)}
                  className="button-secondary py-2.5 px-5"
                  disabled={saving}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="button-primary py-2.5 px-5"
                  disabled={saving}
                >
                  {saving ? "Saving…" : "Save changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Deactivate Confirmation Modal */}
      {confirmDeactivate && (
        <div
          className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="deactivate-title"
        >
          <div className="bg-paper border border-borderIvory w-full max-w-md p-6 shadow-xl">
            <h2 id="deactivate-title" className="font-display text-2xl text-ink">
              Deactivate Product?
            </h2>
            <p className="text-sm text-ink/70 mt-2">
              <strong className="text-ink">{confirmDeactivate.name}</strong> will be
              soft-hidden from the storefront. Existing order history will be preserved.
            </p>
            <div className="flex justify-end gap-3 mt-6">
              <button
                type="button"
                onClick={() => setConfirmDeactivate(null)}
                className="button-secondary py-2.5 px-5"
                disabled={saving}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleDeactivate()}
                className="inline-flex items-center justify-center bg-red-800 px-5 py-2.5 text-xs font-semibold uppercase tracking-[0.16em] text-white hover:bg-red-900 disabled:opacity-50"
                disabled={saving}
              >
                {saving ? "Deactivating…" : "Deactivate"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
