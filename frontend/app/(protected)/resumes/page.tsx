
"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  FileText, Search, Upload, Download, Trash2, Loader2,
  X, RefreshCw, Users, BriefcaseBusiness
} from "lucide-react";
import { apiRequest, TOKEN_KEY } from "@/lib/api";
import { getStoredUser } from "@/lib/auth";
import CandidateDrawer, { type DrawerCandidate } from "@/components/CandidateDrawer";

type Resume = {
  id: number;
  filename: string;
  candidate_name: string;
  skills: string[] | string;
  experience_years: number;
  summary: string;
  status: "new" | "shortlisted" | "selected" | "rejected";
  uploaded_at?: string;
};

type Filter = "all" | Resume["status"];

const filters: Filter[] = [
  "all", "new", "shortlisted", "selected", "rejected"
];

const statusStyles: Record<Resume["status"], string> = {
  new: "resume-status-new",
  shortlisted: "resume-status-shortlisted",
  selected: "resume-status-selected",
  rejected: "resume-status-rejected",
};

export default function ResumesPage() {
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [pendingCandidateId, setPendingCandidateId] = useState<number | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const statusParam = params.get("status");
    const qParam = params.get("q");
    const candParam = params.get("candidate");
    const timer = window.setTimeout(() => {
      if (statusParam && ["all", "new", "shortlisted", "selected", "rejected"].includes(statusParam)) {
        setFilter(statusParam as Filter);
      }
      if (qParam) setSearch(qParam);
      if (candParam && !Number.isNaN(Number(candParam))) {
        setPendingCandidateId(Number(candParam));
      }
    }, 0);

    function onGlobalSearchClear() {
      setSearch("");
      setPendingCandidateId(null);
    }
    window.addEventListener("global-search-clear", onGlobalSearchClear);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("global-search-clear", onGlobalSearchClear);
    };
  }, []);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [uploadProgress, setUploadProgress] = useState<{ current: number; total: number } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [message, setMessage] = useState("");
  const [isAllSelected, setIsAllSelected] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(() => new Set());
  const [excludedIds, setExcludedIds] = useState<Set<number>>(() => new Set());
  const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [activeCandidate, setActiveCandidate] = useState<DrawerCandidate | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const cancelRequestedRef = useRef(false);
  const selectAllRef = useRef<HTMLInputElement | null>(null);

  const user = getStoredUser();
  const role = user?.role;
  const canUpload = role === "admin" || role === "sales";

  const loadResumes = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const query = filter === "all" ? "" : `?status_filter=${filter}`;
      const data = await apiRequest<Resume[]>(`/api/resumes${query}`);
      setResumes(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load resumes.");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadResumes();
    }, 0);

    return () => window.clearTimeout(timer);
  }, [loadResumes]);

  useEffect(() => {
    if (!pendingCandidateId || resumes.length === 0) return;
    const found = resumes.find((r) => r.id === pendingCandidateId);
    if (found) {
      const timer = window.setTimeout(() => {
        setActiveCandidate(found);
        setPendingCandidateId(null);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [pendingCandidateId, resumes]);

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

  function handleFilePick(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const picked = Array.from(fileList);
    const valid: File[] = [];
    const rejected: string[] = [];

    for (const file of picked) {
      const extension = file.name.split(".").pop()?.toLowerCase();
      if (extension === "pdf" || extension === "docx") valid.push(file);
      else rejected.push(file.name);
    }

    if (rejected.length > 0) {
      setError(`Only PDF and DOCX files are supported (skipped: ${rejected.join(", ")}).`);
    } else {
      setError("");
    }

    if (valid.length > 0) {
      setSelectedFiles((prev) => {
        const seen = new Set(prev.map((f) => `${f.name}:${f.size}`));
        return [...prev, ...valid.filter((f) => !seen.has(`${f.name}:${f.size}`))];
      });
    }
  }

  function removeSelectedFile(index: number) {
    setSelectedFiles((prev) => prev.filter((_, i) => i !== index));
  }

  function cancelUpload() {
    if (uploading) {
      cancelRequestedRef.current = true;
      abortControllerRef.current?.abort();
    } else {
      setSelectedFiles([]);
      setUploadOpen(false);
    }
  }

  async function uploadResumes() {
    if (selectedFiles.length === 0) {
      setError("Please choose at least one PDF or DOCX file.");
      return;
    }

    setUploading(true);
    setError("");
    setMessage("");
    cancelRequestedRef.current = false;
    setUploadProgress({ current: 0, total: selectedFiles.length });

    let succeeded = 0;
    const failed: string[] = [];

    try {
      for (let i = 0; i < selectedFiles.length; i++) {
        if (cancelRequestedRef.current) break;
        const file = selectedFiles[i];
        setUploadProgress({ current: i + 1, total: selectedFiles.length });
        const controller = new AbortController();
        abortControllerRef.current = controller;
        try {
          const formData = new FormData();
          formData.append("file", file);
          await apiRequest("/api/resumes/upload", {
            method: "POST",
            body: formData,
            signal: controller.signal,
          });
          succeeded += 1;
        } catch (err) {
          if (cancelRequestedRef.current || (err instanceof DOMException && err.name === "AbortError")) {
            break;
          }
          failed.push(file.name);
        } finally {
          if (abortControllerRef.current === controller) {
            abortControllerRef.current = null;
          }
        }
      }

      if (cancelRequestedRef.current) {
        setMessage(
          succeeded > 0
            ? `Upload cancelled after ${succeeded} ${succeeded === 1 ? "resume" : "resumes"} uploaded.`
            : "Upload cancelled."
        );
        if (succeeded > 0) await loadResumes();
        setSelectedFiles([]);
        setUploadOpen(false);
        return;
      }

      if (succeeded > 0) {
        setMessage(
          succeeded === 1
            ? "Resume uploaded successfully."
            : `${succeeded} resumes uploaded successfully.`
        );
        await loadResumes();
      }

      if (failed.length > 0) {
        setError(`Failed to upload: ${failed.join(", ")}.`);
        setSelectedFiles((prev) => prev.filter((f) => failed.includes(f.name)));
      } else {
        setSelectedFiles([]);
        setUploadOpen(false);
      }
    } finally {
      abortControllerRef.current = null;
      cancelRequestedRef.current = false;
      setUploading(false);
      setUploadProgress(null);
    }
  }

  async function updateStatus(resumeId: number, status: Resume["status"]) {
    setBusyId(resumeId);
    setError("");
    setMessage("");
    try {
      await apiRequest(`/api/resumes/${resumeId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setMessage("Candidate status updated.");
      await loadResumes();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Status update failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function deleteResume(resumeId: number) {
    if (!window.confirm("Are you sure you want to delete this resume?")) return;

    setBusyId(resumeId);
    setError("");
    setMessage("");
    try {
      await apiRequest(`/api/resumes/${resumeId}`, { method: "DELETE" });
      setMessage("Resume deleted successfully.");
      await loadResumes();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resume deletion failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function downloadResume(resume: Resume) {
    setError("");
    try {
      const baseUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
      const token = localStorage.getItem(TOKEN_KEY);
      const response = await fetch(
        `${baseUrl}/api/resumes/${resume.id}/download`,
        { headers: token ? { Authorization: `Bearer ${token}` } : {} }
      );
      if (!response.ok) throw new Error("Unable to download this resume.");

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = resume.filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed.");
    }
  }

  function allowedStatuses(): Resume["status"][] {
    if (role === "admin") return ["new", "shortlisted", "selected", "rejected"];
    if (role === "sales") return ["shortlisted"];
    if (role === "authority") return ["selected", "rejected"];
    return [];
  }

  const visibleResumes = resumes.filter((resume) => {
    const term = search.toLowerCase();
    const skills = Array.isArray(resume.skills)
      ? resume.skills.join(" ")
      : resume.skills;
    return (
      resume.candidate_name.toLowerCase().includes(term) ||
      resume.filename.toLowerCase().includes(term) ||
      skills.toLowerCase().includes(term)
    );
  });

  const canDelete = role === "admin";

  function clearSelection() {
    setIsAllSelected(false);
    setSelectedIds(new Set());
    setExcludedIds(new Set());
  }

  function isRowSelected(id: number): boolean {
    return isAllSelected ? !excludedIds.has(id) : selectedIds.has(id);
  }

  function toggleRowSelection(id: number) {
    if (isAllSelected) {
      setExcludedIds((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
    } else {
      setSelectedIds((prev) => {
        const next = new Set(prev);
        if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
      });
    }
  }

  const selectedCount = isAllSelected
    ? visibleResumes.reduce((acc, r) => acc + (excludedIds.has(r.id) ? 0 : 1), 0)
    : visibleResumes.reduce((acc, r) => acc + (selectedIds.has(r.id) ? 1 : 0), 0);

  const allVisibleSelected =
    visibleResumes.length > 0 && selectedCount === visibleResumes.length;
  const someVisibleSelected = selectedCount > 0 && !allVisibleSelected;

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someVisibleSelected;
    }
  }, [someVisibleSelected]);

  function toggleSelectAll() {
    if (allVisibleSelected) {
      clearSelection();
    } else {
      setIsAllSelected(true);
      setExcludedIds(new Set());
      setSelectedIds(new Set());
    }
  }

  async function confirmBulkDelete() {
    if (selectedCount === 0) return;
    setBulkDeleting(true);
    setError("");
    setMessage("");
    try {
      const payload = isAllSelected
        ? {
            select_all: true,
            exclude_ids: Array.from(excludedIds),
            status_filter: filter === "all" ? null : filter,
            search: search.trim() || null,
          }
        : { ids: Array.from(selectedIds) };

      const result = await apiRequest<{ deleted_count: number; failed_ids: number[] }>(
        "/api/resumes/bulk-delete",
        {
          method: "POST",
          body: JSON.stringify(payload),
        }
      );

      setBulkDeleteOpen(false);
      clearSelection();
      if (result.failed_ids.length > 0) {
        setError(
          `Deleted ${result.deleted_count} resume(s), but ${result.failed_ids.length} failed.`
        );
      } else {
        setMessage(
          result.deleted_count === 1
            ? "1 resume deleted successfully."
            : `${result.deleted_count} resumes deleted successfully.`
        );
      }
      await loadResumes();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bulk deletion failed.");
      setBulkDeleteOpen(false);
    } finally {
      setBulkDeleting(false);
    }
  }

  const counts = {
    all: resumes.length,
    new: resumes.filter((r) => r.status === "new").length,
    shortlisted: resumes.filter((r) => r.status === "shortlisted").length,
    selected: resumes.filter((r) => r.status === "selected").length,
    rejected: resumes.filter((r) => r.status === "rejected").length,
  };

  return (
    <div className="resumes-page mx-auto max-w-7xl space-y-7">
      <div className="page-heading">
        <div>
          <p className="eyebrow">RECRUITMENT</p>
          <h1 className="page-title">All CVs</h1>
          <p className="page-subtitle">
            Manage candidate resumes and recruitment statuses.
          </p>
        </div>

        <div className="resumes-header-actions">
          <button
            onClick={() => void loadResumes()}
            disabled={loading}
            className="icon-button"
            title="Refresh"
          >
            <RefreshCw size={18} className={loading ? "animate-spin" : ""} />
          </button>
          {canUpload && (
            <button
              onClick={() => { setError(""); setUploadOpen(true); }}
              className="btn resumes-upload-button"
            >
              <Upload size={17} /> Upload Resume
            </button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="resumes-alert resumes-alert-error">
          {error}
        </div>
      )}
      {message && (
        <div className="resumes-alert resumes-alert-success">
          {message}
        </div>
      )}

      <div className="resumes-stat-grid">
        <div className="stat-card resumes-stat-card">
          <div className="flex items-center justify-between">
            <span className="stat-label">Total candidates</span>
            <span className="resumes-stat-icon resumes-stat-icon-blue"><Users size={18} /></span>
          </div>
          <p className="stat-value">{counts.all}</p>
          <p className="stat-foot">Resumes in your database</p>
        </div>
        <div className="stat-card resumes-stat-card">
          <div className="flex items-center justify-between">
            <span className="stat-label">New</span>
            <span className="resumes-stat-icon resumes-stat-icon-indigo"><FileText size={18} /></span>
          </div>
          <p className="stat-value">{counts.new}</p>
          <p className="stat-foot">Awaiting review</p>
        </div>
        <div className="stat-card resumes-stat-card">
          <div className="flex items-center justify-between">
            <span className="stat-label">Shortlisted</span>
            <span className="resumes-stat-icon resumes-stat-icon-amber"><BriefcaseBusiness size={18} /></span>
          </div>
          <p className="stat-value">{counts.shortlisted}</p>
          <p className="stat-foot">Candidates shortlisted</p>
        </div>
        <div className="stat-card resumes-stat-card">
          <div className="flex items-center justify-between">
            <span className="stat-label">Selected</span>
            <span className="resumes-stat-icon resumes-stat-icon-green"><Users size={18} /></span>
          </div>
          <p className="stat-value">{counts.selected}</p>
          <p className="stat-foot">Successfully selected</p>
        </div>
      </div>

      <div className="panel resumes-panel">
        <div>
          <h2 className="panel-title">Candidate Resumes</h2>
          <p className="panel-subtitle">
            Browse, search and manage uploaded candidate profiles.
          </p>
        </div>

        <div className="resumes-toolbar">
          <div className="resumes-filter-list">
            {filters.map((item) => (
              <button
                key={item}
                onClick={() => { setFilter(item); clearSelection(); }}
                className={`resume-filter ${
                  filter === item
                    ? "resume-filter-active"
                    : "resume-filter-inactive"
                }`}
              >
                {item === "all" ? "All Candidates" : item}
                <span className="resume-filter-count">
                  {counts[item]}
                </span>
              </button>
            ))}
          </div>

          <div className="resume-search-wrap">
            <Search size={17} className="resume-search-icon" />
            <input
              value={search}
              onChange={(event) => {
                const next = event.target.value;
                setSearch(next);
                if (!next.trim() && typeof window !== "undefined") {
                  const params = new URLSearchParams(window.location.search);
                  if (params.has("q")) {
                    params.delete("q");
                    const qs = params.toString();
                    window.history.replaceState(null, "", qs ? `/resumes?${qs}` : "/resumes");
                  }
                }
              }}
              placeholder="Search candidates or skills..."
              className="field resume-search-input"
            />
          </div>
        </div>

        {canDelete && selectedCount > 0 && (
          <div className="resume-bulk-bar" role="region" aria-label="Bulk actions">
            <span className="resume-bulk-count">
              {selectedCount} selected
            </span>
            <div className="resume-bulk-actions">
              <button
                type="button"
                onClick={clearSelection}
                disabled={bulkDeleting}
                className="resume-bulk-clear"
              >
                Clear
              </button>
              <button
                type="button"
                onClick={() => setBulkDeleteOpen(true)}
                disabled={bulkDeleting}
                className="resume-bulk-delete"
              >
                <Trash2 size={15} /> Delete Selected
              </button>
            </div>
          </div>
        )}

        <div className="resume-list">
          <div className="resume-list-header">
            <div className="resume-list-header-left">
              {canDelete && visibleResumes.length > 0 && (
                <input
                  ref={selectAllRef}
                  type="checkbox"
                  checked={allVisibleSelected}
                  onChange={toggleSelectAll}
                  className="resume-checkbox"
                  aria-label="Select all visible resumes"
                />
              )}
              <h3>Candidate list</h3>
            </div>
            <span>{visibleResumes.length} candidates</span>
          </div>

          {loading ? (
            <div className="resume-state">
              <Loader2 className="animate-spin" size={22} />
              Loading resumes...
            </div>
          ) : visibleResumes.length === 0 ? (
            <div className="resume-state">
              <div className="resume-empty-icon">
                <FileText size={27} />
              </div>
              <p className="resume-state-title">No resumes found</p>
              <p className="resume-state-description">
                Try another filter or upload a resume.
              </p>
            </div>
          ) : (
            <div>
              {visibleResumes.map((resume) => (
                <div
                  key={resume.id}
                  className={`resume-row ${canDelete && isRowSelected(resume.id) ? "resume-row-selected" : ""}`}
                >
                  <div className="resume-row-main">
                    <div className="resume-row-content">
                      <div className="resume-candidate-heading">
                        {canDelete && (
                          <input
                            type="checkbox"
                            checked={isRowSelected(resume.id)}
                            onChange={() => toggleRowSelection(resume.id)}
                            className="resume-checkbox"
                            aria-label={`Select ${resume.candidate_name}`}
                          />
                        )}
                        <div className="resume-file-icon">
                          <FileText size={20} />
                        </div>
                        <div
                          className="resume-candidate-name-wrap resume-candidate-clickable"
                          onClick={() => setActiveCandidate(resume)}
                          role="button"
                          tabIndex={0}
                          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setActiveCandidate(resume); } }}
                        >
                          <h3>{resume.candidate_name}</h3>
                          <p>
                            <FileText size={13} /> {resume.filename}
                          </p>
                        </div>
                        <span className={`resume-status-badge ${statusStyles[resume.status]}`}>
                          {resume.status}
                        </span>
                      </div>

                      <div className="resume-meta">
                        <span>Experience <strong>{resume.experience_years} years</strong></span>
                      </div>

                      <p className="resume-summary">
                        {resume.summary || "No summary available."}
                      </p>

                      <div className="resume-skills">
                        {(Array.isArray(resume.skills)
                          ? resume.skills
                          : resume.skills.split(",").map((skill) => skill.trim())
                        ).filter(Boolean).map((skill, index) => (
                          <span key={`${skill}-${index}`} className="resume-skill">
                            {skill}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="resume-actions">
                      <button
                        onClick={() => void downloadResume(resume)}
                        className="resume-action-button"
                      >
                        <Download size={15} /> Download
                      </button>

                      {allowedStatuses().length > 0 && (
                        <select
                          value=""
                          disabled={busyId === resume.id}
                          onChange={(event) => {
                            if (event.target.value) {
                              void updateStatus(resume.id, event.target.value as Resume["status"]);
                            }
                          }}
                          className="resume-status-select"
                        >
                          <option value="" disabled>Update status</option>
                          {allowedStatuses().map((status) => (
                            <option key={status} value={status}>
                              {status.charAt(0).toUpperCase() + status.slice(1)}
                            </option>
                          ))}
                        </select>
                      )}

                      {role === "admin" && (
                        <button
                          onClick={() => void deleteResume(resume.id)}
                          disabled={busyId === resume.id}
                          className="resume-delete-button"
                          title="Delete resume"
                        >
                          {busyId === resume.id
                            ? <Loader2 size={17} className="animate-spin" />
                            : <Trash2 size={17} />}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {bulkDeleteOpen && (
        <div className="resume-modal-backdrop">
          <div className="resume-modal" role="dialog" aria-modal="true" aria-labelledby="bulk-delete-title">
            <div className="resume-modal-header">
              <div>
                <p className="eyebrow">CONFIRM DELETION</p>
                <h2 id="bulk-delete-title">
                  Delete {selectedCount} {selectedCount === 1 ? "resume" : "resumes"}?
                </h2>
              </div>
              <button
                onClick={() => setBulkDeleteOpen(false)}
                disabled={bulkDeleting}
                className="resume-modal-close"
                aria-label="Close confirmation dialog"
              >
                <X size={21} />
              </button>
            </div>

            <p className="resume-modal-description">
              This will permanently remove{" "}
              <strong>
                {selectedCount} {selectedCount === 1 ? "candidate resume" : "candidate resumes"}
              </strong>{" "}
              from the database and delete their uploaded files from disk. This action cannot be undone.
            </p>

            <div className="resume-modal-actions">
              <button
                onClick={() => setBulkDeleteOpen(false)}
                disabled={bulkDeleting}
                className="resume-cancel-button"
              >
                Cancel
              </button>
              <button
                onClick={() => void confirmBulkDelete()}
                disabled={bulkDeleting}
                className="resume-modal-danger-btn"
              >
                {bulkDeleting ? (
                  <>
                    <Loader2 size={15} className="animate-spin" /> Deleting...
                  </>
                ) : (
                  <>
                    <Trash2 size={15} /> Delete {selectedCount}
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      {uploadOpen && (
        <div className="resume-modal-backdrop">
          <div className="resume-modal">
            <div className="resume-modal-header">
              <div>
                <p className="eyebrow">CANDIDATE DOCUMENTS</p>
                <h2>Upload Resume</h2>
              </div>
              <button
                onClick={cancelUpload}
                className="resume-modal-close"
                aria-label={uploading ? "Cancel upload and close dialog" : "Close upload dialog"}
              >
                <X size={21} />
              </button>
            </div>

            <p className="resume-modal-description">
              Select one or more candidate resumes in PDF or DOCX format.
            </p>

            <label className={`resume-dropzone ${uploading ? "pointer-events-none opacity-60" : ""}`}>
              <div className="resume-dropzone-icon">
                <Upload size={24} />
              </div>
              <span className="resume-dropzone-title">Choose files to upload</span>
              <span className="resume-dropzone-caption">PDF or DOCX files supported (multi-select enabled)</span>
              <input
                type="file"
                accept=".pdf,.docx"
                multiple
                className="hidden"
                disabled={uploading}
                onChange={(event) => {
                  handleFilePick(event.target.files);
                  event.target.value = "";
                }}
              />
            </label>

            {selectedFiles.length > 0 && (
              <ul className="resume-selected-list" aria-label="Selected files">
                {selectedFiles.map((file, index) => (
                  <li key={`${file.name}:${file.size}`} className="resume-selected-file">
                    <span>{file.name}</span>
                    {!uploading && (
                      <button
                        type="button"
                        onClick={() => removeSelectedFile(index)}
                        className="resume-selected-remove"
                        aria-label={`Remove ${file.name}`}
                      >
                        <X size={14} />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}

            <div className="resume-modal-actions">
              <button
                onClick={cancelUpload}
                className="resume-cancel-button"
              >
                {uploading ? "Cancel Upload" : "Cancel"}
              </button>
              <button
                onClick={() => void uploadResumes()}
                disabled={selectedFiles.length === 0 || uploading}
                className="btn resumes-upload-button disabled:cursor-not-allowed disabled:opacity-50"
              >
                {uploading ? (
                  <>
                    <span>
                      Uploading{uploadProgress && uploadProgress.total > 1 ? ` ${uploadProgress.current}/${uploadProgress.total}` : ""}
                    </span>
                    <span className="loading-dots" aria-hidden="true"><i /><i /><i /></span>
                  </>
                ) : selectedFiles.length > 1 ? (
                  `Upload ${selectedFiles.length} Resumes`
                ) : (
                  "Upload Resume"
                )}
              </button>
            </div>
            {uploading && (
              <div className="upload-skeleton-panel" role="status">
                <div className="search-progress">
                  <span className="progress-pulse" /> Uploading &amp; parsing
                  {uploadProgress && uploadProgress.total > 1
                    ? ` resume ${uploadProgress.current} of ${uploadProgress.total}`
                    : " resume"}…
                </div>
                <div className="content-skeleton-lines"><i /><i /><i /></div>
              </div>
            )}
          </div>
        </div>
      )}
      <CandidateDrawer
        candidate={activeCandidate}
        showOpenLink={false}
        onClose={() => setActiveCandidate(null)}
        onUpdated={(updated) => {
          setActiveCandidate(updated);
          setResumes((prev) =>
            prev.map((r) =>
              r.id === updated.id
                ? {
                    ...r,
                    candidate_name: updated.candidate_name || r.candidate_name,
                    skills: Array.isArray(updated.skills) ? updated.skills : r.skills,
                    experience_years: updated.experience_years ?? r.experience_years,
                    summary: updated.summary ?? r.summary,
                    status: updated.status,
                    uploaded_at: updated.uploaded_at ?? r.uploaded_at,
                  }
                : r
            )
          );
        }}
      />
    </div>
  );
}
