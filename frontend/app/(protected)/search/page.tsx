
"use client";

import { useEffect, useState } from "react";
import {
  Search,
  Loader2,
  FileText,
  Download,
  Sparkles,
  Clock,
} from "lucide-react";
import { apiRequest, TOKEN_KEY } from "@/lib/api";

type CandidateMatch = {
  id: number;
  candidate_name?: string;
  filename?: string;
  match_score?: number;
  score?: number;
  matching_skills?: string[];
  skills?: string[];
  match_reason?: string;
  summary?: string;
  status?: string;
};

type SearchResult = {
  search_id?: number;
  results?: CandidateMatch[];
  candidates?: CandidateMatch[];
};

type SearchHistoryItem = {
  id?: number;
  search_id?: number;
  jd_text?: string;
  role_title?: string;
  results?: CandidateMatch[];
  created_at?: string;
};

export default function CandidateSearchPage() {
  const [jdText, setJdText] = useState("");
  const [results, setResults] = useState<CandidateMatch[]>([]);
  const [searchId, setSearchId] = useState<number | null>(null);
  const [history, setHistory] = useState<SearchHistoryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError] = useState("");
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState("");
  const [searched, setSearched] = useState(false);

  async function loadHistory() {
    setHistoryLoading(true);
    setHistoryError("");

    try {
      const data = await apiRequest<SearchHistoryItem[]>(
        "/api/search/history"
      );
      setHistory(Array.isArray(data) ? data : []);
    } catch {
      setHistory([]);
      setHistoryError("Search history is currently unavailable");
    } finally {
      setHistoryLoading(false);
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadHistory();

      const savedJD = sessionStorage.getItem("hiresight_generated_jd");

      if (savedJD) {
        setJdText(savedJD);
        sessionStorage.removeItem("hiresight_generated_jd");
      }
    }, 0);

    return () => window.clearTimeout(timer);
  }, []);

  async function searchCandidates() {
    if (!jdText.trim()) {
      setError("Please enter a job description first.");
      return;
    }

    setLoading(true);
    setError("");
    setResults([]);
    setSearchId(null);
    setSearched(false);

    try {
      const data = await apiRequest<SearchResult>("/api/search", {
        method: "POST",
        body: JSON.stringify({ jd_text: jdText }),
      });

      const candidates = data.results ?? data.candidates ?? [];

      setResults(candidates);
      setSearchId(data.search_id ?? null);
      setSearched(true);
      await loadHistory();
    } catch (err) {
      setError(
        err instanceof Error &&
          err.message !== "Something went wrong. Please try again."
          ? err.message
          : "Candidate search is currently unavailable because the search service is not connected."
      );
    } finally {
      setLoading(false);
    }
  }

  async function downloadReport(reportId: number | null = searchId) {
    if (!reportId) {
      setError("No search report is available for download.");
      return;
    }

    setDownloading(true);
    setError("");

    try {
      const baseUrl =
        process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
      const token = localStorage.getItem(TOKEN_KEY);

      const response = await fetch(
        `${baseUrl}/api/reports/${reportId}/download`,
        {
          headers: token
            ? { Authorization: `Bearer ${token}` }
            : {},
        }
      );

      if (!response.ok) {
        throw new Error("Unable to download the report.");
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");

      anchor.href = url;
      anchor.download = `candidate-search-${reportId}.csv`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Report download failed."
      );
    } finally {
      setDownloading(false);
    }
  }

  function displayScore(candidate: CandidateMatch) {
    return candidate.match_score ?? candidate.score ?? null;
  }

  function loadHistoricSearch(item: SearchHistoryItem) {
    const historicId = item.id ?? item.search_id;
    if (!historicId) return;

    setJdText(item.jd_text ?? "");
    setResults(item.results ?? []);
    setSearchId(historicId);
    setSearched(true);
    setError("");
  }

  return (
    <div className="search-page mx-auto max-w-7xl space-y-8">
      <div className="search-page-header">
        <p className="eyebrow">AI RECRUITMENT</p>
        <h1 className="page-title">Candidate Search</h1>
        <p className="page-subtitle">
          Discover suitable candidates based on your job requirements.
        </p>
      </div>

      {error && <div role="alert" className="search-alert search-alert-error">{error}</div>}

      <section className="panel search-composer">
        <div className="search-section-heading">
          <div className="search-section-icon search-section-icon-blue"><Sparkles size={22} /></div>
          <div>
            <h2>Search with Job Description</h2>
            <p>Paste the job description to find matching resumes.</p>
          </div>
        </div>

        <label htmlFor="job-description" className="search-input-label">Job description</label>
        <textarea
          id="job-description"
          value={jdText}
          onChange={(event) => setJdText(event.target.value)}
          placeholder="Paste the job description here...

Example:
We are looking for a Python Developer with experience in Python, Flask, SQL, REST APIs, and problem-solving."
          rows={9}
          className="field search-jd-input"
        />

        <div className="search-composer-footer">
          <p>Provide detailed skills, experience, and role requirements.</p>
          <button
            onClick={() => void searchCandidates()}
            disabled={loading || !jdText.trim()}
            className="btn search-submit disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading ? <Loader2 size={17} className="animate-spin" /> : <Search size={17} />}
            {loading ? "Searching..." : "Search Candidates"}
          </button>
        </div>
      </section>

      {searched && (
        <section className="search-results-section">
          <div className="search-results-header">
            <div>
              <h2>Search Results</h2>
              <p>{results.length} matching candidates returned.</p>
            </div>
            {searchId !== null && (
              <button
                onClick={() => void downloadReport()}
                disabled={downloading}
                className="search-download-button disabled:opacity-50"
              >
                {downloading ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
                Download Report
              </button>
            )}
          </div>

          {results.length === 0 ? (
            <div className="search-empty-state">
              <div className="search-empty-icon"><Search size={30} /></div>
              <p className="search-empty-title">No matching candidates found</p>
              <p className="search-empty-description">Try changing the job description and searching again.</p>
            </div>
          ) : (
            <div className="search-results-list">
              {results.map((candidate, index) => {
                const score = displayScore(candidate);
                const skills = candidate.matching_skills ?? candidate.skills ?? [];

                return (
                  <article key={candidate.id ?? index} className="search-result-card">
                    <div className="search-result-topline">
                      <div className="search-candidate-heading">
                        <div className="search-candidate-icon"><FileText size={19} /></div>
                        <div>
                          <p className="search-rank">RANK #{index + 1}</p>
                          <h3>{candidate.candidate_name || candidate.filename || `Candidate ${index + 1}`}</h3>
                          {candidate.filename && <p className="search-filename">{candidate.filename}</p>}
                        </div>
                      </div>
                      <div className="search-score">
                        <p>{score !== null ? `${score}%` : "N/A"}</p>
                        <span>Match Score</span>
                      </div>
                    </div>

                    {candidate.summary && <p className="search-result-summary">{candidate.summary}</p>}

                    {skills.length > 0 && (
                      <div className="search-result-block">
                        <p className="search-block-label">Matching Skills</p>
                        <div className="search-skills">
                          {skills.map((skill, skillIndex) => (
                            <span key={`${skill}-${skillIndex}`} className="search-skill">{skill}</span>
                          ))}
                        </div>
                      </div>
                    )}

                    {candidate.match_reason && (
                      <div className="search-result-block">
                        <p className="search-block-label">Match Reason</p>
                        <p className="search-result-summary">{candidate.match_reason}</p>
                      </div>
                    )}

                    {candidate.status && (
                      <p className="search-current-status">
                        Current status: <span className="search-status-badge">{candidate.status}</span>
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}

      <section className="panel search-history">
        <div className="search-section-heading">
          <div className="search-section-icon search-section-icon-indigo"><Clock size={20} /></div>
          <div>
            <h2>Recent Search History</h2>
            <p>Review previous candidate search requests.</p>
          </div>
        </div>

        {historyLoading ? (
          <div className="search-history-loading"><Loader2 className="animate-spin" size={18} /> Loading search history...</div>
        ) : historyError ? (
          <div className="search-history-unavailable">
            <Clock size={24} />
            <p className="search-history-unavailable-title">{historyError}</p>
            <p className="search-history-unavailable-description">
              Previous searches will appear here once the history service is available.
            </p>
          </div>
        ) : history.length === 0 ? (
          <div className="search-history-empty">
            <FileText size={28} />
            <p>No search history available.</p>
          </div>
        ) : (
          <div className="search-history-list">
            {history.map((item, index) => {
              const historicId = item.id ?? item.search_id;
              return (
              <div key={historicId ?? index} className="search-history-row">
                <div>
                  <p className="search-history-title">{item.role_title || item.jd_text?.slice(0, 100) || `Search ${index + 1}`}</p>
                  {item.created_at && <p className="search-history-date">{new Date(item.created_at).toLocaleString()}</p>}
                </div>
                <div className="flex items-center gap-2">
                  <span className="search-history-id">ID: {historicId ?? "—"}</span>
                  <button
                    type="button"
                    onClick={() => loadHistoricSearch(item)}
                    disabled={!historicId}
                    className="search-download-button disabled:opacity-50"
                  >
                    View
                  </button>
                  <button
                    type="button"
                    onClick={() => void downloadReport(historicId ?? null)}
                    disabled={!historicId || downloading}
                    className="search-download-button disabled:opacity-50"
                  >
                    <Download size={15} /> CSV
                  </button>
                </div>
              </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
