
"use client";

import { useEffect, useState } from "react";
import {
  Settings,
  Users,
  Save,
  Plus,
  Loader2,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { apiRequest } from "@/lib/api";
import { getStoredUser } from "@/lib/auth";
import { useRouter } from "next/navigation";

type SettingsData = Record<string, string>;

type AppUser = {
  id: number;
  username: string;
  role: "admin" | "sales" | "authority";
};

type NewUser = {
  username: string;
  password: string;
  role: "admin" | "sales" | "authority";
};

export default function SettingsPage() {
  const router = useRouter();
  const [settings, setSettings] = useState<SettingsData>({});
  const [users, setUsers] = useState<AppUser[]>([]);
  const [newUser, setNewUser] = useState<NewUser>({
    username: "",
    password: "",
    role: "sales",
  });

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [authorized, setAuthorized] = useState(false);

  useEffect(() => {
    if (getStoredUser()?.role !== "admin") {
      router.replace("/dashboard");
      return;
    }
    const timer = window.setTimeout(() => setAuthorized(true), 0);
    return () => window.clearTimeout(timer);
  }, [router]);

  async function loadData() {
    setLoading(true);
    setError("");

    try {
      const [settingsData, usersData] = await Promise.all([
        apiRequest<SettingsData>("/api/settings"),
        apiRequest<AppUser[]>("/api/users"),
      ]);

      setSettings(settingsData);
      setUsers(usersData);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to load admin settings."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!authorized) return;
    const timer = window.setTimeout(() => {
      void loadData();
    }, 0);

    return () => window.clearTimeout(timer);
  }, [authorized]);

  function updateSetting(key: string, value: string) {
    setSettings((current) => ({
      ...current,
      [key]: value,
    }));
  }

  async function saveSettings() {
    setSaving(true);
    setError("");
    setMessage("");

    try {
      await apiRequest("/api/settings", {
        method: "PUT",
        body: JSON.stringify(settings),
      });

      setMessage("System settings saved successfully.");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to save settings."
      );
    } finally {
      setSaving(false);
    }
  }

  async function createUser(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!newUser.username.trim() || !newUser.password.trim()) {
      setError("Username and password are required.");
      return;
    }

    setCreating(true);
    setError("");
    setMessage("");

    try {
      await apiRequest("/api/users", {
        method: "POST",
        body: JSON.stringify(newUser),
      });

      setNewUser({
        username: "",
        password: "",
        role: "sales",
      });

      setMessage("User created successfully.");
      await loadData();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to create user."
      );
    } finally {
      setCreating(false);
    }
  }

  const settingFields = [
    {
      key: "ollama_chat_model",
      label: "Ollama Chat Model",
      placeholder: "Enter chat model name",
    },
    {
      key: "ollama_embed_model",
      label: "Ollama Embedding Model",
      placeholder: "Enter embedding model name",
    },
    {
      key: "watched_folder",
      label: "Watched Folder",
      placeholder: "Enter folder path",
    },
    {
      key: "similarity_threshold",
      label: "Similarity Threshold",
      placeholder: "Enter threshold value",
    },
  ];

  if (!authorized) {
    return <div className="settings-loading"><Loader2 className="animate-spin" size={22} /></div>;
  }

  return (
    <div className="settings-page mx-auto max-w-6xl space-y-8">
      <div className="settings-page-header">
        <div>
          <p className="eyebrow">ADMINISTRATION</p>
          <h1 className="page-title">Settings</h1>
          <p className="page-subtitle">Manage platform configuration and user accounts.</p>
        </div>
        <button onClick={() => void loadData()} disabled={loading} className="settings-refresh-button">
          <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          Refresh
        </button>
      </div>

      {error && <div role="alert" className="settings-alert settings-alert-error">{error}</div>}
      {message && <div className="settings-alert settings-alert-success">{message}</div>}

      {loading ? (
        <div className="settings-loading"><Loader2 className="animate-spin" size={22} /> Loading settings...</div>
      ) : (
        <div className="settings-sections">
          <section className="panel settings-card">
            <div className="settings-card-heading">
              <div className="settings-card-icon settings-card-icon-blue"><Settings size={21} /></div>
              <div>
                <h2>System Configuration</h2>
                <p>Configure AI models and platform settings.</p>
              </div>
            </div>

            <div className="settings-fields">
              {settingFields.map((field) => (
                <div key={field.key} className="settings-field-group">
                  <label htmlFor={field.key} className="field-label">{field.label}</label>
                  <input
                    id={field.key}
                    value={settings[field.key] ?? ""}
                    onChange={(event) => updateSetting(field.key, event.target.value)}
                    placeholder={field.placeholder}
                    className="field"
                  />
                  <p>{field.key === "similarity_threshold" ? "Controls how closely candidates must match search requirements." : "This value is used by the recruitment platform configuration."}</p>
                </div>
              ))}
            </div>

            <div className="settings-card-footer">
              <p>Changes apply to future recruitment operations.</p>
              <button onClick={() => void saveSettings()} disabled={saving} className="btn settings-primary-button">
                {saving ? <Loader2 size={17} className="animate-spin" /> : <Save size={17} />}
                {saving ? "Saving..." : "Save Changes"}
              </button>
            </div>
          </section>

          <section className="panel settings-card">
            <div className="settings-card-heading">
              <div className="settings-card-icon settings-card-icon-purple"><Users size={21} /></div>
              <div>
                <h2>User Management</h2>
                <p>Create accounts and manage platform access.</p>
              </div>
            </div>

            <div className="settings-user-table-wrap">
              <table className="settings-user-table">
                <thead><tr><th>Username</th><th>Role</th></tr></thead>
                <tbody>
                  {users.map((user) => (
                    <tr key={user.id}>
                      <td><div className="settings-user-cell"><span className="settings-avatar">{user.username.slice(0, 1).toUpperCase()}</span><span>{user.username}</span></div></td>
                      <td><span className={`settings-role-badge settings-role-${user.role}`}><ShieldCheck size={13} />{user.role}</span></td>
                    </tr>
                  ))}
                  {users.length === 0 && <tr><td colSpan={2}><div className="settings-empty">No users found.</div></td></tr>}
                </tbody>
              </table>
            </div>

            <div className="settings-add-user">
              <div className="settings-add-user-heading">
                <div><h3>Add User</h3><p>Create a new account with the appropriate access level.</p></div>
                <span className="settings-add-icon"><Plus size={17} /></span>
              </div>
              <form onSubmit={createUser} className="settings-user-form">
                <div className="settings-field-group">
                  <label htmlFor="new-username" className="field-label">Username</label>
                  <input id="new-username" value={newUser.username} onChange={(event) => setNewUser({ ...newUser, username: event.target.value })} placeholder="Enter username" autoComplete="off" className="field" required minLength={2} />
                </div>
                <div className="settings-field-group">
                  <label htmlFor="new-password" className="field-label">Password</label>
                  <input id="new-password" type="password" value={newUser.password} onChange={(event) => setNewUser({ ...newUser, password: event.target.value })} placeholder="Create a password" autoComplete="new-password" className="field" required minLength={6} />
                </div>
                <div className="settings-field-group">
                  <label htmlFor="new-role" className="field-label">Role</label>
                  <select id="new-role" value={newUser.role} onChange={(event) => setNewUser({ ...newUser, role: event.target.value as NewUser["role"] })} className="field settings-role-select">
                    <option value="sales">Sales</option><option value="authority">Authority</option><option value="admin">Admin</option>
                  </select>
                </div>
                <button type="submit" disabled={creating} className="btn settings-secondary-button">
                  {creating ? <Loader2 size={17} className="animate-spin" /> : <Plus size={17} />}
                  {creating ? "Creating..." : "Add User"}
                </button>
              </form>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
