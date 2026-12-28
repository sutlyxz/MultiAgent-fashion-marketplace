import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorMessage, Loading } from "../../components/Feedback";
import { adminService } from "../../services/adminService";
import type { AdminProduct, AdminStatsResponse } from "../../types/admin";

function formatCurrency(amount: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
  }).format(amount);
}

export function AdminOverviewPage() {
  const [stats, setStats] = useState<AdminStatsResponse | null>(null);
  const [lowStockProducts, setLowStockProducts] = useState<AdminProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);

    Promise.all([
      adminService.getStats(5),
      adminService.listProducts({ low_stock_only: true, low_stock_threshold: 5, limit: 10 }),
    ])
      .then(([statsData, lowStockData]) => {
        if (!active) return;
        setStats(statsData);
        setLowStockProducts(lowStockData);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load admin overview.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, []);

  if (loading) return <Loading label="Loading dashboard metrics…" />;
  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!stats) return null;

  return (
    <div className="space-y-8">
      <div>
        <p className="eyebrow">Dashboard</p>
        <h1 className="mt-2 font-display text-3xl sm:text-4xl text-ink tracking-tight">
          Overview
        </h1>
      </div>

      {/* KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
        <div className="border border-borderIvory bg-white/70 p-6">
          <p className="eyebrow">Total Revenue (Paid)</p>
          <p className="mt-3 font-display text-3xl text-ink">
            {formatCurrency(stats.total_revenue)}
          </p>
        </div>

        <div className="border border-borderIvory bg-white/70 p-6">
          <p className="eyebrow">Total Orders</p>
          <p className="mt-3 font-display text-3xl text-ink">{stats.total_orders}</p>
          <div className="mt-3 space-y-1 text-xs text-ink/65">
            {Object.entries(stats.orders_by_status).map(([status, count]) => (
              <div key={status} className="flex justify-between">
                <span>{status}</span>
                <span className="font-medium text-ink">{count}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="border border-borderIvory bg-white/70 p-6">
          <p className="eyebrow">Total Users</p>
          <p className="mt-3 font-display text-3xl text-ink">{stats.total_users}</p>
          <div className="mt-3 space-y-1 text-xs text-ink/65">
            {Object.entries(stats.users_by_role).map(([role, count]) => (
              <div key={role} className="flex justify-between capitalize">
                <span>{role}</span>
                <span className="font-medium text-ink">{count}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="border border-borderIvory bg-white/70 p-6">
          <p className="eyebrow">Low Stock Products</p>
          <p className="mt-3 font-display text-3xl text-ink">
            {stats.low_stock_product_count}
          </p>
          <p className="mt-3 text-xs text-ink/65">
            Stock ≤ {stats.low_stock_threshold} units
          </p>
        </div>
      </div>

      {/* Low Stock Quick List */}
      <section className="border border-borderIvory bg-white/70">
        <div className="flex items-center justify-between px-6 py-4 border-b border-borderIvory">
          <div>
            <h2 className="font-display text-xl text-ink">Low Stock Alerts</h2>
            <p className="text-xs text-ink/60 mt-0.5">
              Products with {stats.low_stock_threshold} or fewer units remaining
            </p>
          </div>
          <Link
            to="/admin/products"
            className="text-xs font-semibold uppercase tracking-[0.14em] text-ink underline underline-offset-4 hover:opacity-75"
          >
            Manage all
          </Link>
        </div>

        {lowStockProducts.length === 0 ? (
          <p className="px-6 py-10 text-center text-sm text-ink/60">
            All products are adequately stocked.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-borderIvory text-[11px] uppercase tracking-[0.16em] text-ink/60 bg-paper/60">
                <tr>
                  <th className="px-6 py-3">Product</th>
                  <th className="px-6 py-3">Store</th>
                  <th className="px-6 py-3">Price</th>
                  <th className="px-6 py-3">Stock</th>
                  <th className="px-6 py-3">Status</th>
                  <th className="px-6 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-borderIvory/70">
                {lowStockProducts.map((product) => (
                  <tr key={product.id} className="hover:bg-paper/40">
                    <td className="px-6 py-3.5 font-medium text-ink">{product.name}</td>
                    <td className="px-6 py-3.5 text-ink/70">
                      {product.store_name || product.seller_name || "—"}
                    </td>
                    <td className="px-6 py-3.5">{formatCurrency(product.price)}</td>
                    <td className="px-6 py-3.5 font-semibold text-red-800">
                      {product.stock_quantity}
                    </td>
                    <td className="px-6 py-3.5">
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
                    <td className="px-6 py-3.5 text-right">
                      <Link
                        to="/admin/products"
                        className="text-xs font-semibold uppercase tracking-[0.12em] text-ink hover:underline"
                      >
                        Edit stock
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
