"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { CheckCircle2, Database, Loader2, Save, Settings2, Users } from "lucide-react";
import { apiRequest } from "@/lib/api";
import { getStoredUser } from "@/lib/auth";

type SettingsData = Record<string, string>;
type AppUser = { id: number; username: string; role: string };

const fields = [
  { key: "ollama_chat_model", label: "Ollama Chat Model", fallback: "llama3.2:3b" },
  { key: "ollama_embed_model", label: "Ollama Embedding Model", fallback: "nomic-embed-text" },
  { key: "watched_folder", label: "Watched Folder", fallback: "../uploads/incoming" },
  { key: "similarity_threshold", label: "Similarity Threshold", fallback: "0.5" },
];

export default function SettingsPage() {
  const router = useRouter();
  const [authorized, setAuthorized] = useState(false);
  const [settings, setSettings] = useState<SettingsData>({});
  const [userCount, setUserCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!message) return;
    const timer = window.setTimeout(() => setMessage(""), 5000);
    return () => window.clearTimeout(timer);
  }, [message]);

  useEffect(() => {
    if (!error) return;
    const timer = window.setTimeout(() => setError(""), 5000);
    return () => window.clearTimeout(timer);
  }, [error]);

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
    const timer = window.setTimeout(async () => {
      try {
        const [savedSettings, users] = await Promise.all([
          apiRequest<SettingsData>("/api/settings"),
          apiRequest<AppUser[]>("/api/users"),
        ]);
        setSettings(savedSettings);
        setUserCount(users.length);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Unable to load settings.");
      } finally {
        setLoading(false);
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [authorized]);

  async function saveSettings() {
    setSaving(true);
    setError("");
    setMessage("");
    try {
      await apiRequest("/api/settings", { method: "PUT", body: JSON.stringify(settings) });
      setMessage("Configuration saved. New AI requests will use these values.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save settings.");
    } finally {
      setSaving(false);
    }
  }

  if (!authorized || loading) {
    return <div className="settings-loading"><Loader2 className="animate-spin" size={22} /> Loading administration settings…</div>;
  }

  return (
    <div className="settings-page mx-auto max-w-6xl space-y-6">
      <header className="page-heading"><div><p className="eyebrow">ADMINISTRATION</p><h1 className="page-title">Settings</h1><p className="page-subtitle">Manage AI connections and workspace pipeline settings.</p></div></header>
      {error && <div role="alert" className="settings-alert settings-alert-error">{error}</div>}
      {message && <div className="settings-alert settings-alert-success">{message}</div>}

      <section className="panel admin-console-card">
        <div className="admin-card-heading"><Settings2 size={21} /><div><h2>AI &amp; Pipeline Connections</h2><p>Runtime configuration is read from the backend for each new operation.</p></div><span className="connection-status"><CheckCircle2 size={15} /> Configured</span></div>
        <div className="settings-fields">{fields.map((field) => <label key={field.key} className="settings-field-group"><span className="field-label">{field.label}</span><input className="field" value={settings[field.key] ?? field.fallback} onChange={(event) => setSettings((current) => ({ ...current, [field.key]: event.target.value }))} /></label>)}</div>
        <div className="settings-card-footer"><span>Changes affect new uploads, searches, and JD generation.</span><button onClick={() => void saveSettings()} disabled={saving} className="btn">{saving ? <><span>Saving</span><span className="loading-dots" aria-hidden="true"><i /><i /><i /></span></> : <><Save size={16} /> Save Changes</>}</button></div>
      </section>

      <section className="admin-summary-grid">
        <article className="panel admin-console-card"><div className="admin-card-heading"><Users size={21} /><div><h2>Team Administration</h2><p>{userCount} active users in this workspace.</p></div></div><Link href="/administration" className="btn admin-link-button">Manage Users</Link></article>
        <article className="panel admin-console-card"><div className="admin-card-heading"><Database size={21} /><div><h2>System &amp; Pipeline Summary</h2><p>Database and vector search are configured for this workspace.</p></div></div><dl className="summary-list"><div><dt>Chat model</dt><dd>{settings.ollama_chat_model ?? "llama3.2:3b"}</dd></div><div><dt>Embedding model</dt><dd>{settings.ollama_embed_model ?? "nomic-embed-text"}</dd></div><div><dt>Similarity threshold</dt><dd>{settings.similarity_threshold ?? "0.5"}</dd></div></dl></article>
      </section>
    </div>
  );
}
