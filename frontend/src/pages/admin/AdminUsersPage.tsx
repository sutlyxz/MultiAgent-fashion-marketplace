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
  const [saving, setSaving] = useState(false);

  // Create modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newName, setNewName] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("buyer");
  const [newStoreName, setNewStoreName] = useState("");

  // Edit modal state
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [editEmail, setEditEmail] = useState("");
  const [editName, setEditName] = useState("");
  const [editRole, setEditRole] = useState<UserRole>("buyer");
  const [editStoreName, setEditStoreName] = useState("");
  const [editPassword, setEditPassword] = useState("");

  // Delete modal state
  const [confirmDelete, setConfirmDelete] = useState<AdminUser | null>(null);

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

  function openCreateModal() {
    setNewEmail("");
    setNewPassword("");
    setNewName("");
    setNewRole("buyer");
    setNewStoreName("");
    setError(null);
    setFeedback(null);
    setCreateOpen(true);
  }

  function openEditModal(target: AdminUser) {
    setEditing(target);
    setEditEmail(target.email);
    setEditName(target.name || "");
    setEditRole(target.role);
    setEditStoreName(target.store_name || "");
    setEditPassword("");
    setError(null);
    setFeedback(null);
  }

  async function handleCreateUser(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const created = await adminService.createUser({
        email: newEmail.trim(),
        password: newPassword,
        name: newName.trim() || null,
        role: newRole,
        store_name: newRole === "seller" ? newStoreName.trim() || null : null,
      });
      setUsers((prev) => [created, ...prev]);
      setCreateOpen(false);
      setFeedback(`Created user "${created.email}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!editing) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await adminService.updateUser(editing.id, {
        email: editEmail.trim(),
        name: editName.trim() || null,
        role: editRole,
        store_name: editRole === "seller" ? editStoreName.trim() || null : null,
        password: editPassword.trim() ? editPassword : undefined,
      });
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setEditing(null);
      setFeedback(`Updated user "${updated.email}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user.");
    } finally {
      setSaving(false);
    }
  }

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

  async function handleDeleteUser() {
    if (!confirmDelete) return;
    setSaving(true);
    setError(null);
    try {
      await adminService.deleteUser(confirmDelete.id);
      setUsers((prev) => prev.filter((u) => u.id !== confirmDelete.id));
      setFeedback(`Deleted user "${confirmDelete.email}".`);
      setConfirmDelete(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete user.");
    } finally {
      setSaving(false);
    }
  }

  const editingSelf = editing !== null && currentUser?.id === editing.id;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Access Control</p>
          <h1 className="mt-2 font-display text-3xl sm:text-4xl text-ink tracking-tight">
            Users
          </h1>
        </div>
        <button
          type="button"
          onClick={openCreateModal}
          className="button-primary py-2.5 px-5 self-start sm:self-auto"
        >
          + Add User
        </button>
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
                <th className="px-5 py-3 text-right">Actions</th>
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
                    <td className="px-5 py-3.5 text-right whitespace-nowrap space-x-3">
                      <button
                        type="button"
                        onClick={() => openEditModal(u)}
                        className="text-xs font-semibold uppercase tracking-[0.12em] text-ink hover:underline"
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        disabled={isSelf}
                        title={isSelf ? "Admins cannot delete their own account." : undefined}
                        onClick={() => setConfirmDelete(u)}
                        className="text-xs font-semibold uppercase tracking-[0.12em] text-red-800 hover:underline disabled:opacity-35 disabled:cursor-not-allowed disabled:no-underline"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Create User Modal */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="create-user-title"
        >
          <div className="bg-paper border border-borderIvory w-full max-w-md p-6 shadow-xl">
            <h2 id="create-user-title" className="font-display text-2xl text-ink">
              Add User
            </h2>
            <form onSubmit={handleCreateUser} className="mt-5 space-y-4">
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="new-user-email">
                  Email
                </label>
                <input
                  id="new-user-email"
                  type="email"
                  required
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  className="field"
                />
              </div>
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="new-user-password">
                  Password
                </label>
                <input
                  id="new-user-password"
                  type="password"
                  required
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="field"
                />
              </div>
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="new-user-name">
                  Full Name
                </label>
                <input
                  id="new-user-name"
                  type="text"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="field"
                />
              </div>
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="new-user-role">
                  Role
                </label>
                <select
                  id="new-user-role"
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as UserRole)}
                  className="field capitalize"
                >
                  {ROLE_OPTIONS.map((role) => (
                    <option key={role} value={role}>
                      {role}
                    </option>
                  ))}
                </select>
              </div>
              {newRole === "seller" && (
                <div>
                  <label className="eyebrow block mb-1.5" htmlFor="new-user-store">
                    Store Name
                  </label>
                  <input
                    id="new-user-store"
                    type="text"
                    value={newStoreName}
                    onChange={(e) => setNewStoreName(e.target.value)}
                    className="field"
                  />
                </div>
              )}
              <div className="flex justify-end gap-3 pt-3">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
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
                  {saving ? "Creating…" : "Create User"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit User Modal */}
      {editing && (
        <div
          className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="edit-user-title"
        >
          <div className="bg-paper border border-borderIvory w-full max-w-md p-6 shadow-xl">
            <h2 id="edit-user-title" className="font-display text-2xl text-ink">
              Edit User
            </h2>
            <p className="text-xs text-ink/60 mt-1">{editing.email}</p>
            <form onSubmit={handleSaveEdit} className="mt-5 space-y-4">
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="edit-user-email">
                  Email
                </label>
                <input
                  id="edit-user-email"
                  type="email"
                  required
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  className="field"
                />
              </div>
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="edit-user-name">
                  Full Name
                </label>
                <input
                  id="edit-user-name"
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  className="field"
                />
              </div>
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="edit-user-role">
                  Role
                </label>
                <select
                  id="edit-user-role"
                  value={editRole}
                  disabled={editingSelf}
                  onChange={(e) => setEditRole(e.target.value as UserRole)}
                  className="field capitalize disabled:opacity-50"
                >
                  {ROLE_OPTIONS.map((role) => (
                    <option key={role} value={role}>
                      {role}
                    </option>
                  ))}
                </select>
                {editingSelf && (
                  <p className="text-xs text-ink/55 mt-1">
                    You cannot demote your own admin account.
                  </p>
                )}
              </div>
              {editRole === "seller" && (
                <div>
                  <label className="eyebrow block mb-1.5" htmlFor="edit-user-store">
                    Store Name
                  </label>
                  <input
                    id="edit-user-store"
                    type="text"
                    value={editStoreName}
                    onChange={(e) => setEditStoreName(e.target.value)}
                    className="field"
                  />
                </div>
              )}
              <div>
                <label className="eyebrow block mb-1.5" htmlFor="edit-user-password">
                  New Password (optional)
                </label>
                <input
                  id="edit-user-password"
                  type="password"
                  placeholder="Leave blank to keep current password"
                  value={editPassword}
                  onChange={(e) => setEditPassword(e.target.value)}
                  className="field"
                />
              </div>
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
                  {saving ? "Saving…" : "Save Changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      {confirmDelete && (
        <div
          className="fixed inset-0 z-50 bg-ink/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-user-title"
        >
          <div className="bg-paper border border-borderIvory w-full max-w-md p-6 shadow-xl">
            <h2 id="delete-user-title" className="font-display text-2xl text-ink">
              Delete User?
            </h2>
            <p className="text-sm text-ink/70 mt-2">
              Permanently delete <strong className="text-ink">{confirmDelete.email}</strong>?
              Accounts referenced by existing orders, products, or claims cannot be deleted.
            </p>
            <div className="flex justify-end gap-3 mt-6">
              <button
                type="button"
                onClick={() => setConfirmDelete(null)}
                className="button-secondary py-2.5 px-5"
                disabled={saving}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleDeleteUser()}
                className="inline-flex items-center justify-center bg-red-800 px-5 py-2.5 text-xs font-semibold uppercase tracking-[0.16em] text-white hover:bg-red-900 disabled:opacity-50"
                disabled={saving}
              >
                {saving ? "Deleting…" : "Delete User"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
