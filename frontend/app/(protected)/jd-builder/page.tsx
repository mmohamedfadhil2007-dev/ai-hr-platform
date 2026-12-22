
"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  BriefcaseBusiness,
  Sparkles,
  Copy,
  Search,
  Check,
  FileText,
} from "lucide-react";
import { apiRequest } from "@/lib/api";

type JDResponse = {
  jd_text?: string;
  job_description?: string;
};

export default function JDBuilderPage() {
  const router = useRouter();

  const [roleTitle, setRoleTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [generatedJD, setGeneratedJD] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!error) return;
    const timer = window.setTimeout(() => setError(""), 5000);
    return () => window.clearTimeout(timer);
  }, [error]);

  async function generateJD() {
    if (!roleTitle.trim()) {
      setError("Please enter a job title.");
      return;
    }

    setLoading(true);
    setError("");
    setGeneratedJD("");

    try {
      const data = await apiRequest<JDResponse>("/api/jd/generate", {
        method: "POST",
        body: JSON.stringify({
          role_title: roleTitle,
          notes,
        }),
      });

      setGeneratedJD(data.jd_text ?? data.job_description ?? "");
    } catch (err) {
      setError(
        err instanceof Error &&
          err.message !== "Something went wrong. Please try again." &&
          err.message !== "Not Found"
          ? err.message
          : "Job description generation is currently unavailable because the AI service is not connected."
      );
    } finally {
      setLoading(false);
    }
  }

  async function copyJD() {
    try {
      await navigator.clipboard.writeText(generatedJD);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Unable to copy. Please select and copy the text manually.");
    }
  }

  function useInSearch() {
    sessionStorage.setItem("generated_jd", generatedJD);
    router.push("/search");
  }

  return (
    <div className="jd-page mx-auto max-w-5xl space-y-8">
      <div className="jd-page-header">
        <p className="eyebrow">AI POWERED TOOL</p>
        <h1 className="page-title">AI Job Description Builder</h1>
        <p className="page-subtitle">
          Turn your role requirements into a clear, professional job description.
        </p>
      </div>

      {error && <div role="alert" className="jd-alert">{error}</div>}

      <section className="panel jd-form-card">
        <div className="jd-section-heading">
          <div className="jd-section-icon"><BriefcaseBusiness size={22} /></div>
          <div>
            <h2>Build a job description</h2>
            <p>Start with the role and add the details that matter most.</p>
          </div>
        </div>

        <div className="jd-form">
          <div className="jd-field-group">
            <label htmlFor="roleTitle" className="field-label">Job Title <span>*</span></label>
            <input
              id="roleTitle"
              value={roleTitle}
              onChange={(event) => setRoleTitle(event.target.value)}
              placeholder="e.g. Senior Python Developer"
              className="field"
              aria-required="true"
            />
            <p className="jd-field-hint">Use the title candidates will recognize and search for.</p>
          </div>

          <div className="jd-field-group">
            <label htmlFor="notes" className="field-label">Additional Notes / Requirements</label>
            <textarea
              id="notes"
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              rows={8}
              placeholder="Mention required skills, qualifications, experience, responsibilities, salary range, location, and other requirements..."
              className="field jd-notes-input"
            />
            <p className="jd-field-hint">The more context you provide, the more relevant the draft can be.</p>
          </div>

          <div className="jd-form-footer">
            <p><Sparkles size={14} /> AI-assisted drafting</p>
            <button
              onClick={() => void generateJD()}
              disabled={loading || !roleTitle.trim()}
              className="btn jd-generate-button disabled:cursor-not-allowed disabled:opacity-50"
            >
                {loading ? <><span>Generating</span><span className="loading-dots" aria-hidden="true"><i /><i /><i /></span></> : <><Sparkles size={18} /> Generate Job Description</>}
            </button>
          </div>
        </div>
      </section>

      {loading ? (
        <div className="content-skeleton-panel" role="status"><div className="search-progress"><span className="progress-pulse" /> Drafting job description…</div><div className="content-skeleton-lines"><i /><i /><i /><i /></div></div>
      ) : generatedJD ? (
        <section className="panel jd-preview-card">
          <div className="jd-preview-header">
            <div className="jd-section-heading">
              <div className="jd-section-icon jd-preview-icon"><FileText size={21} /></div>
              <div>
                <h2>Generated Job Description</h2>
                <p>Review and edit the generated content before using it.</p>
              </div>
            </div>
            <button onClick={() => void copyJD()} className="jd-copy-button">
              {copied ? <Check size={16} /> : <Copy size={16} />}
              {copied ? "Copied" : "Copy"}
            </button>
          </div>

          <textarea
            value={generatedJD}
            onChange={(event) => setGeneratedJD(event.target.value)}
            rows={16}
            aria-label="Generated job description"
            className="field jd-preview-input"
          />

          <button onClick={useInSearch} className="btn jd-search-button">
            <Search size={18} />
            Use in Candidate Search
          </button>
        </section>
      ) : (
        <div className="jd-empty-preview">
          <div className="jd-empty-icon"><FileText size={25} /></div>
          <p className="jd-empty-title">Your generated description will appear here</p>
          <p className="jd-empty-description">Enter a job title and requirements to create your first draft.</p>
        </div>
      )}
    </div>
  );
}
