"use client";

import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import Link from "next/link";
import {
  BriefcaseBusiness,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  Mail,
  Phone,
  Sparkles,
  X,
} from "lucide-react";
import { apiRequest, TOKEN_KEY } from "@/lib/api";
import styles from "./candidate-drawer.module.css";

export type DrawerCandidate = {
  id: number;
  filename: string;
  candidate_name: string;
  email?: string | null;
  phone?: string | null;
  skills?: string[] | string;
  experience_years?: number;
  summary?: string;
  status: "new" | "shortlisted" | "selected" | "rejected";
  pipeline_status?: string;
  uploaded_at?: string | null;
};

const STATUS_STYLE: Record<DrawerCandidate["status"], { label: string; bg: string; color: string }> = {
  new: { label: "New", bg: "#dbeafe", color: "#2563eb" },
  shortlisted: { label: "Shortlisted", bg: "#e6e0fd", color: "#5b3fe0" },
  selected: { label: "Selected", bg: "#d6f6e8", color: "#0e9f6e" },
  rejected: { label: "Rejected", bg: "#ffdce4", color: "#e11d48" },
};

function initials(name: string) {
  return (
    name
      .split(" ")
      .filter(Boolean)
      .map((p) => p[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "?"
  );
}

export default function CandidateDrawer({
  candidate,
  onClose,
  onUpdated,
  showOpenLink = true,
}: {
  candidate: DrawerCandidate | null;
  onClose: () => void;
  onUpdated?: (updated: DrawerCandidate) => void;
  showOpenLink?: boolean;
}) {
  const [enriching, setEnriching] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [feedbackState, setFeedbackState] = useState<{ id: number | null; text: string }>({ id: null, text: "" });
  const [errorState, setErrorState] = useState<{ id: number | null; text: string }>({ id: null, text: "" });
  const feedback = candidate && feedbackState.id === candidate.id ? feedbackState.text : "";
  const error = candidate && errorState.id === candidate.id ? errorState.text : "";

  useEffect(() => {
    if (!candidate) return;
    document.body.setAttribute("data-overlay-open", "true");
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.removeAttribute("data-overlay-open");
      document.removeEventListener("keydown", onKey);
    };
  }, [candidate, onClose]);

  if (!candidate || typeof document === "undefined") return null;

  const badge = STATUS_STYLE[candidate.status] ?? STATUS_STYLE.new;
  const skills = Array.isArray(candidate.skills)
    ? candidate.skills.filter(Boolean)
    : typeof candidate.skills === "string"
      ? candidate.skills.split(",").map((s) => s.trim()).filter(Boolean)
      : [];

  async function handleDownload() {
    if (!candidate) return;
    setDownloading(true);
    setErrorState({ id: candidate.id, text: "" });
    try {
      const baseUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
      const token = localStorage.getItem(TOKEN_KEY);
      const res = await fetch(`${baseUrl}/api/resumes/${candidate.id}/download`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error("Unable to download resume.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = candidate.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setErrorState({ id: candidate.id, text: err instanceof Error ? err.message : "Download failed." });
    } finally {
      setDownloading(false);
    }
  }

  async function handleEnrich() {
    if (!candidate) return;
    setEnriching(true);
    setErrorState({ id: candidate.id, text: "" });
    setFeedbackState({ id: candidate.id, text: "" });
    try {
      const updated = await apiRequest<DrawerCandidate>(
        `/api/resumes/${candidate.id}/enrich`,
        { method: "POST" }
      );
      setFeedbackState({ id: candidate.id, text: "AI profile refreshed successfully." });
      onUpdated?.(updated);
    } catch (err) {
      setErrorState({ id: candidate.id, text: err instanceof Error ? err.message : "AI enrichment failed." });
    } finally {
      setEnriching(false);
    }
  }

  return createPortal(
    <div className={styles.overlay} onClick={onClose} role="presentation">
      <aside
        className={styles.drawer}
        role="dialog"
        aria-modal="true"
        aria-label={`${candidate.candidate_name} profile`}
        onClick={(e) => e.stopPropagation()}
      >
        <header className={styles.header}>
          <div className={styles.identity}>
            <span className={styles.avatar} style={{ background: badge.bg, color: badge.color }}>
              {initials(candidate.candidate_name || candidate.filename)}
            </span>
            <div className={styles.titleBlock}>
              <h2>{candidate.candidate_name || candidate.filename}</h2>
              <p className={styles.filename}>
                <FileText size={13} /> {candidate.filename}
              </p>
            </div>
          </div>
          <button type="button" className={styles.closeBtn} onClick={onClose} aria-label="Close profile drawer">
            <X size={19} />
          </button>
        </header>

        <div className={styles.badges}>
          <span className={styles.badge} style={{ background: badge.bg, color: badge.color }}>
            {badge.label}
          </span>
          {candidate.pipeline_status && (
            <span className={styles.pipelineBadge}>
              {candidate.pipeline_status === "enriched"
                ? "AI Enriched"
                : candidate.pipeline_status === "embedded"
                  ? "Searchable"
                  : candidate.pipeline_status}
            </span>
          )}
        </div>

        {(error || feedback) && (
          <div className={error ? styles.alertError : styles.alertOk} role="status">
            {error || feedback}
          </div>
        )}

        <section className={styles.infoGrid}>
          <div className={styles.infoTile}>
            <span className={styles.infoLabel}>
              <BriefcaseBusiness size={14} /> Experience
            </span>
            <strong>{candidate.experience_years ?? 0} yrs</strong>
          </div>
          <div className={styles.infoTile}>
            <span className={styles.infoLabel}>
              <Mail size={14} /> Email
            </span>
            <strong>{candidate.email || "Not provided"}</strong>
          </div>
          <div className={styles.infoTile}>
            <span className={styles.infoLabel}>
              <Phone size={14} /> Phone
            </span>
            <strong>{candidate.phone || "Not provided"}</strong>
          </div>
        </section>

        <section className={styles.section}>
          <h3>Summary</h3>
          <p className={styles.summary}>
            {candidate.summary || "No summary extracted yet. Click AI Enrich to generate one."}
          </p>
        </section>

        <section className={styles.section}>
          <h3>Skills ({skills.length})</h3>
          {skills.length === 0 ? (
            <p className={styles.muted}>No skills extracted yet.</p>
          ) : (
            <div className={styles.skills}>
              {skills.map((skill, idx) => (
                <span key={`${skill}-${idx}`} className={styles.skillPill}>
                  {skill}
                </span>
              ))}
            </div>
          )}
        </section>

        <footer className={styles.actions}>
          <button
            type="button"
            className={styles.primaryBtn}
            onClick={() => void handleDownload()}
            disabled={downloading}
          >
            {downloading ? <Loader2 size={15} className={styles.spin} /> : <Download size={15} />}
            Download CV
          </button>
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={() => void handleEnrich()}
            disabled={enriching}
          >
            {enriching ? <Loader2 size={15} className={styles.spin} /> : <Sparkles size={15} />}
            {enriching ? "Enriching..." : "AI Enrich"}
          </button>
          {showOpenLink && (
            <Link
              href={`/resumes?q=${encodeURIComponent(candidate.candidate_name || candidate.filename)}`}
              className={styles.ghostLink}
              onClick={onClose}
            >
              View in All CVs <ExternalLink size={14} />
            </Link>
          )}
        </footer>
      </aside>
    </div>,
    document.body
  );
}
