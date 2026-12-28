import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMarketplace } from "../features/marketplace/MarketplaceContext";

const ADMIN_NAV = [
  { to: "/admin", label: "Overview", end: true },
  { to: "/admin/products", label: "Products", end: false },
  { to: "/admin/orders", label: "Orders", end: false },
  { to: "/admin/users", label: "Users", end: false },
];

export function AdminLayout() {
  const { user, signOut } = useMarketplace();
  const navigate = useNavigate();

  return (
    <div className="min-h-screen bg-paper text-ink flex flex-col lg:flex-row">
      {/* Sidebar (desktop) / Top bar (mobile) */}
      <aside className="lg:w-64 lg:shrink-0 border-b lg:border-b-0 lg:border-r border-borderIvory bg-[#ECE8DF]/70 flex flex-col">
        <div className="px-6 py-5 border-b border-borderIvory flex items-center justify-between lg:block">
          <Link
            to="/admin"
            className="font-display text-2xl font-medium tracking-[0.2em] uppercase text-ink"
          >
            CLOTHIFY
          </Link>
          <p className="eyebrow mt-1 hidden lg:block">Admin Console</p>
        </div>

        <nav
          aria-label="Admin navigation"
          className="flex lg:flex-col gap-1 px-3 py-3 lg:py-5 overflow-x-auto no-scrollbar"
        >
          {ADMIN_NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `px-4 py-2.5 text-xs font-semibold uppercase tracking-[0.16em] whitespace-nowrap transition-colors ${
                  isActive
                    ? "bg-ink text-paper"
                    : "text-ink/70 hover:bg-ink/5 hover:text-ink"
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="hidden lg:flex mt-auto flex-col gap-3 px-6 py-5 border-t border-borderIvory text-xs">
          <div>
            <p className="font-medium text-ink truncate">{user?.name || "Admin"}</p>
            <p className="text-ink/60 truncate">{user?.email}</p>
          </div>
          <button
            type="button"
            onClick={() => {
              signOut();
              navigate("/");
            }}
            className="text-left text-red-800/80 hover:text-red-900 uppercase tracking-[0.14em] transition"
          >
            Sign out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="lg:hidden flex items-center justify-end px-4 py-3 border-b border-borderIvory bg-paper text-xs">
          <button
            type="button"
            onClick={() => {
              signOut();
              navigate("/");
            }}
            className="uppercase tracking-[0.14em] text-red-800/80 hover:text-red-900"
          >
            Sign out
          </button>
        </header>

        <main className="flex-1 p-5 sm:p-8 lg:p-10 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
