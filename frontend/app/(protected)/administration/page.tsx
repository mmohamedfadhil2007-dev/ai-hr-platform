"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Building2, Loader2, Plus, Search, ShieldCheck, Trash2, Users } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { getStoredUser } from "@/lib/auth";

type AppUser = { id: number; username: string; role: "admin" | "sales" | "authority"; active: boolean };
type DraftUser = { username: string; password: string; role: AppUser["role"] };

export default function AdministrationPage() {
  const router = useRouter();
  const [authorized, setAuthorized] = useState(false);
  const [tab, setTab] = useState<"users" | "workspace">("users");
  const [users, setUsers] = useState<AppUser[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [draft, setDraft] = useState<DraftUser>({ username: "", password: "", role: "sales" });
  const [error, setError] = useState("");

  useEffect(() => {
    if (!error) return;
    const timer = window.setTimeout(() => setError(""), 5000);
    return () => window.clearTimeout(timer);
  }, [error]);

  async function loadUsers() {
    setLoading(true);
    try {
      setUsers(await apiRequest<AppUser[]>("/api/admin/users"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load users.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (getStoredUser()?.role !== "admin") {
      router.replace("/dashboard");
      return;
    }
    const timer = window.setTimeout(() => setAuthorized(true), 0);
    return () => window.clearTimeout(timer);
  }, [router]);

  useEffect(() => {
    if (!authorized) return;
    const timer = window.setTimeout(() => void loadUsers(), 0);
    return () => window.clearTimeout(timer);
  }, [authorized]);

  const filteredUsers = useMemo(() => users.filter((user) => user.username.toLowerCase().includes(query.toLowerCase()) || user.role.includes(query.toLowerCase())), [query, users]);

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      await apiRequest("/api/admin/users", { method: "POST", body: JSON.stringify(draft) });
      setDraft({ username: "", password: "", role: "sales" });
      setModalOpen(false);
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create user.");
    }
  }

  async function updateRole(user: AppUser, role: AppUser["role"]) {
    setBusyId(user.id); setError("");
    try {
      await apiRequest(`/api/admin/users/${user.id}`, { method: "PATCH", body: JSON.stringify({ role }) });
      await loadUsers();
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to update role."); }
    finally { setBusyId(null); }
  }

  async function deleteUser(user: AppUser) {
    if (!window.confirm(`Delete ${user.username}?`)) return;
    setBusyId(user.id); setError("");
    try { await apiRequest(`/api/admin/users/${user.id}`, { method: "DELETE" }); await loadUsers(); }
    catch (err) { setError(err instanceof Error ? err.message : "Unable to delete user."); }
    finally { setBusyId(null); }
  }

  const currentUser = getStoredUser();
  if (!authorized) return <div className="settings-loading"><Loader2 className="animate-spin" size={22} /> Loading administration…</div>;

  return <div className="admin-page mx-auto max-w-6xl space-y-6">
    <header className="page-heading"><div><p className="eyebrow">ADMINISTRATION</p><h1 className="page-title">Users &amp; workspace</h1><p className="page-subtitle">Manage access and review the active recruitment workspace.</p></div>{tab === "users" && <button className="btn" onClick={() => setModalOpen(true)}><Plus size={16} /> Add User</button>}</header>
    {error && <div className="settings-alert settings-alert-error" role="alert">{error}</div>}
    <div className="admin-tabs"><button className={tab === "users" ? "active" : ""} onClick={() => setTab("users")}><Users size={16} /> Users</button><button className={tab === "workspace" ? "active" : ""} onClick={() => setTab("workspace")}><Building2 size={16} /> Workspace</button></div>

    {tab === "users" ? <section className="panel admin-console-card"><div className="admin-table-tools"><div><h2>Accounts</h2><p>{users.length} active accounts</p></div><label className="admin-search"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search users" /></label></div>{loading ? <div className="settings-loading"><Loader2 className="animate-spin" size={20} /> Loading users…</div> : <div className="admin-table-wrap"><table><thead><tr><th>User</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead><tbody>{filteredUsers.map((user) => <tr key={user.id}><td><strong>{user.username}</strong></td><td><span className={`admin-role admin-role-${user.role}`}><ShieldCheck size={13} /> {user.role}</span></td><td><span className="connection-status">Active</span></td><td className="admin-actions"><select value={user.role} disabled={busyId === user.id || user.id === currentUser?.id} onChange={(event) => void updateRole(user, event.target.value as AppUser["role"])}><option value="admin">Admin</option><option value="sales">Sales</option><option value="authority">Authority</option></select><button disabled={busyId === user.id || user.id === currentUser?.id} onClick={() => void deleteUser(user)} className="admin-icon-button" title="Delete user"><Trash2 size={16} /></button></td></tr>)}{filteredUsers.length === 0 && <tr><td colSpan={4} className="muted">No users match this search.</td></tr>}</tbody></table></div>}</section> : <section className="panel admin-console-card workspace-overview"><div className="admin-card-heading"><Building2 size={22} /><div><h2>Active Workspace</h2><p>Local recruitment workspace and runtime configuration.</p></div><span className="connection-status">Active</span></div><dl className="summary-list"><div><dt>Workspace</dt><dd>Local recruitment workspace</dd></div><div><dt>Candidate storage</dt><dd>PostgreSQL + pgvector</dd></div><div><dt>AI runtime</dt><dd>Local Ollama</dd></div><div><dt>Runtime limits</dt><dd>768-dimensional embeddings</dd></div></dl><Link href="/settings" className="btn admin-link-button">Open Settings</Link></section>}

    {modalOpen && <div className="admin-modal-backdrop"><form className="admin-modal" onSubmit={createUser}><div><p className="eyebrow">TEAM ACCESS</p><h2>Add User</h2><p>Create an account with the appropriate workspace role.</p></div><label className="field-label">Username<input required minLength={2} className="field" value={draft.username} onChange={(event) => setDraft({ ...draft, username: event.target.value })} /></label><label className="field-label">Password<input required minLength={6} type="password" className="field" value={draft.password} onChange={(event) => setDraft({ ...draft, password: event.target.value })} /></label><label className="field-label">Role<select className="field" value={draft.role} onChange={(event) => setDraft({ ...draft, role: event.target.value as AppUser["role"] })}><option value="sales">Sales</option><option value="authority">Authority</option><option value="admin">Admin</option></select></label><div className="admin-modal-actions"><button type="button" onClick={() => setModalOpen(false)}>Cancel</button><button className="btn" type="submit">Create User</button></div></form></div>}
  </div>;
}
