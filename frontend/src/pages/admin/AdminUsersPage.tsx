import { useCallback, useEffect, useState } from "react";
import { ErrorMessage, Loading } from "../../components/Feedback";
import { useMarketplace } from "../../features/marketplace/MarketplaceContext";
import { adminService } from "../../services/adminService";
import type { AdminUser } from "../../types/admin";
import type { UserRole } from "../../types/marketplace";

const ROLE_OPTIONS: UserRole[] = ["buyer", "seller", "admin"];

export function AdminUsersPage() {
  const { user: currentUser } = useMarketplace();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [roleFilter, setRoleFilter] = useState<"" | UserRole>("");
  const [search, setSearch] = useState("");
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const fetchUsers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await adminService.listUsers({
        role: roleFilter || undefined,
        search: search || undefined,
        limit: 100,
      });
      setUsers(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users.");
    } finally {
      setLoading(false);
    }
  }, [roleFilter, search]);

  useEffect(() => {
    void fetchUsers();
  }, [fetchUsers]);

  async function handleRoleChange(targetUser: AdminUser, nextRole: UserRole) {
    if (targetUser.role === nextRole) return;
    setUpdatingId(targetUser.id);
    setError(null);
    setFeedback(null);
    try {
      const updated = await adminService.updateUserRole(targetUser.id, nextRole);
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setFeedback(`Updated role for ${updated.email} to "${updated.role}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user role.");
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="eyebrow">Access Control</p>
        <h1 className="mt-2 font-display text-3xl sm:text-4xl text-ink tracking-tight">
          Users
        </h1>
      </div>

      {/* Filters */}
      <div className="flex flex-col sm:flex-row gap-3 sm:items-center border border-borderIvory bg-white/70 p-4">
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by email or name…"
          className="field sm:max-w-xs"
        />
        <select
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value as "" | UserRole)}
          className="field sm:w-44"
          aria-label="Filter users by role"
        >
          <option value="">All roles</option>
          {ROLE_OPTIONS.map((role) => (
            <option key={role} value={role}>
              {role}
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
          <Loading label="Loading users…" />
        ) : users.length === 0 ? (
          <p className="px-6 py-12 text-center text-sm text-ink/60">
            No users match the current filters.
          </p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="border-b border-borderIvory text-[11px] uppercase tracking-[0.16em] text-ink/60 bg-paper/60">
              <tr>
                <th className="px-5 py-3">User</th>
                <th className="px-5 py-3">Store</th>
                <th className="px-5 py-3">Joined</th>
                <th className="px-5 py-3">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-borderIvory/70">
              {users.map((u) => {
                const isSelf = currentUser?.id === u.id;
                return (
                  <tr key={u.id} className="hover:bg-paper/40">
                    <td className="px-5 py-3.5">
                      <p className="font-medium text-ink">
                        {u.name || "—"}{" "}
                        {isSelf && (
                          <span className="ml-1.5 text-[10px] uppercase tracking-[0.12em] text-ink/50">
                            (You)
                          </span>
                        )}
                      </p>
                      <p className="text-xs text-ink/60">{u.email}</p>
                    </td>
                    <td className="px-5 py-3.5 text-ink/75">{u.store_name || "—"}</td>
                    <td className="px-5 py-3.5 text-xs text-ink/65">
                      {new Date(u.created_at).toLocaleDateString()}
                    </td>
                    <td className="px-5 py-3.5">
                      <select
                        aria-label={`Role for ${u.email}`}
                        value={u.role}
                        disabled={isSelf || updatingId === u.id}
                        title={
                          isSelf ? "Admins cannot demote their own account." : undefined
                        }
                        onChange={(e) =>
                          void handleRoleChange(u, e.target.value as UserRole)
                        }
                        className="border border-borderIvory bg-white px-2.5 py-1.5 text-xs capitalize focus:border-ink focus:outline-none disabled:opacity-50 disabled:cursor-not-allowed"
                      >
                        {ROLE_OPTIONS.map((role) => (
                          <option key={role} value={role}>
                            {role}
                          </option>
                        ))}
                      </select>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
