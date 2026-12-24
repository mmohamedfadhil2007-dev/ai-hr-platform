"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { usePathname, useRouter } from "next/navigation";
import { BriefcaseBusiness, ChevronDown, Loader2, LogOut, Search, Snowflake, User as UserIcon, X } from "lucide-react";
import { apiRequest } from "@/lib/api";
import type { User } from "@/lib/auth";
import Snowfall from "@/components/Snowfall";
import styles from "./sidebar-v2.module.css";

type QuickCandidate = {
  id: number;
  candidate_name: string;
  filename: string;
  status: string;
  skills: string[];
  experience_years: number;
};

type QuickJob = {
  id: number;
  title: string;
  preview: string;
  created_at?: string | null;
};

type QuickResults = {
  candidates: QuickCandidate[];
  jobs: QuickJob[];
};

export default function TopbarV2({ user, onLogout }: { user: User; onLogout: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const [profileOpen, setProfileOpen] = useState(false);
  const [snowing, setSnowing] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<QuickResults>({ candidates: [], jobs: [] });
  const [searching, setSearching] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const searchRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) return;

    const timer = window.setTimeout(async () => {
      setSearching(true);
      try {
        const data = await apiRequest<QuickResults>(
          `/api/search/quick?q=${encodeURIComponent(trimmed)}`
        );
        setResults({
          candidates: Array.isArray(data?.candidates) ? data.candidates : [],
          jobs: Array.isArray(data?.jobs) ? data.jobs : [],
        });
      } catch {
        setResults({ candidates: [], jobs: [] });
      } finally {
        setSearching(false);
      }
    }, 220);

    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    function onDown(e: MouseEvent) {
      if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setSearchOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  function clearUrlQueryParam() {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.has("q") || params.has("candidate")) {
      params.delete("q");
      params.delete("candidate");
      const nextUrl = params.toString() ? `${pathname}?${params.toString()}` : pathname;
      window.history.replaceState(null, "", nextUrl);
    }
    window.dispatchEvent(new CustomEvent("global-search-clear"));
  }

  function closeSearch() {
    setSearchOpen(false);
    setQuery("");
    setResults({ candidates: [], jobs: [] });
    setSearching(false);
    clearUrlQueryParam();
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      clearUrlQueryParam();
      setSearchOpen(false);
      return;
    }
    setSearchOpen(false);
    router.push(`/resumes?q=${encodeURIComponent(trimmed)}`);
  }

  function goToCandidate(id: number) {
    setSearchOpen(false);
    setQuery("");
    setResults({ candidates: [], jobs: [] });
    router.push(`/resumes?candidate=${id}`);
  }

  function goToJob(id: number) {
    setSearchOpen(false);
    setQuery("");
    setResults({ candidates: [], jobs: [] });
    router.push(`/search?history=${id}`);
  }

  const hasQuery = query.trim().length >= 2;
  const showResults = searchOpen && hasQuery;
  const hideProfileArea = searchOpen && query.length > 0;
  const hasAny = results.candidates.length > 0 || results.jobs.length > 0;

  return (
    <>
      <Snowfall active={snowing} />
      <header className={styles.topbar}>
        <div
          className={`${styles.searchWrap} ${showResults ? styles.searchWrapActive : ""}`}
          ref={searchRef}
        >
          <form className={styles.topSearch} onSubmit={handleSubmit} role="search">
            <Search size={17} className={styles.searchLeadIcon} aria-hidden="true" />
            <input
              type="text"
              autoComplete="off"
              value={query}
              onChange={(e) => {
                const next = e.target.value;
                setQuery(next);
                if (next.length === 0) {
                  setResults({ candidates: [], jobs: [] });
                  setSearching(false);
                  setSearchOpen(false);
                  clearUrlQueryParam();
                } else if (next.trim().length < 2) {
                  setResults({ candidates: [], jobs: [] });
                  setSearching(false);
                  setSearchOpen(true);
                  setProfileOpen(false);
                } else {
                  setSearchOpen(true);
                  setProfileOpen(false);
                }
              }}
              onFocus={() => {
                if (query.length > 0) {
                  setSearchOpen(true);
                  setProfileOpen(false);
                }
              }}
              aria-label="Search candidates and jobs"
              placeholder="Search candidates, jobs..."
            />
            {searching ? (
              <Loader2 size={15} className={styles.searchSpinner} aria-label="Searching" />
            ) : query.length > 0 || showResults ? (
              <button
                type="button"
                className={styles.searchCloseBtn}
                onClick={closeSearch}
                aria-label="Clear and close search"
              >
                <X size={14} strokeWidth={2.5} aria-hidden="true" />
              </button>
            ) : null}
          </form>

          {showResults && (
            <div className={styles.searchDropdown} role="listbox" aria-label="Search suggestions">
              {searching && !hasAny ? (
                <div className={styles.searchEmpty}>Searching workspace...</div>
              ) : !hasAny ? (
                <div className={styles.searchEmpty}>
                  No candidates or jobs match &ldquo;{query.trim()}&rdquo;
                </div>
              ) : (
                <>
                  {results.candidates.length > 0 && (
                    <div className={styles.searchGroup}>
                      <span className={styles.searchGroupLabel}>Candidates</span>
                      {results.candidates.map((c) => (
                        <button
                          key={`cand-${c.id}`}
                          type="button"
                          className={styles.searchOption}
                          onClick={() => goToCandidate(c.id)}
                        >
                          <span className={styles.searchOptionIcon}>
                            <UserIcon size={14} />
                          </span>
                          <span className={styles.searchOptionText}>
                            <strong>{c.candidate_name}</strong>
                            <small>
                              {c.skills.length > 0 ? c.skills.slice(0, 3).join(", ") : c.filename}
                            </small>
                          </span>
                          <span className={styles.searchOptionTag}>{c.status}</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {results.jobs.length > 0 && (
                    <div className={styles.searchGroup}>
                      <span className={styles.searchGroupLabel}>Jobs &amp; Recent Searches</span>
                      {results.jobs.map((j) => (
                        <button
                          key={`job-${j.id}`}
                          type="button"
                          className={styles.searchOption}
                          onClick={() => goToJob(j.id)}
                        >
                          <span className={`${styles.searchOptionIcon} ${styles.searchOptionJob}`}>
                            <BriefcaseBusiness size={14} />
                          </span>
                          <span className={styles.searchOptionText}>
                            <strong>{j.title}</strong>
                            <small>{j.preview}</small>
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  <button
                    type="button"
                    className={styles.searchViewAll}
                    onClick={() => {
                      const trimmed = query.trim();
                      setSearchOpen(false);
                      router.push(`/resumes?q=${encodeURIComponent(trimmed)}`);
                    }}
                  >
                    View all results for &ldquo;{query.trim()}&rdquo;
                  </button>
                </>
              )}
            </div>
          )}
        </div>

        <div
          className={`${styles.topActions} ${hideProfileArea ? styles.topActionsHidden : ""}`}
          aria-hidden={hideProfileArea}
        >
          {!hideProfileArea && (
            <>
              <button
                type="button"
                className={`${styles.snowBubble} ${snowing ? styles.snowBubbleActive : ""}`}
                onClick={() => setSnowing((on) => !on)}
                aria-label={snowing ? "Turn snowfall off" : "Turn snowfall on"}
                aria-pressed={snowing}
                title={snowing ? "Stop snow" : "Let it snow"}
              >
                <Snowflake size={18} />
              </button>
              <div className={styles.topProfile}>
                <button
                  className={styles.topUserButton}
                  onClick={() => setProfileOpen((open) => !open)}
                  aria-expanded={profileOpen}
                  aria-haspopup="menu"
                >
                  <span className={styles.topAvatar}>{user.username.slice(0, 1).toUpperCase()}</span>
                  <span className={styles.topUserText}>
                    <strong>{user.username}</strong>
                    <small>{user.role} access</small>
                  </span>
                  <ChevronDown size={16} />
                </button>
                {profileOpen && (
                  <div className={styles.topProfileMenu} role="menu">
                    <strong>{user.username}</strong>
                    <span>{user.role} access</span>
                    <button onClick={onLogout} role="menuitem">
                      <LogOut size={15} /> Logout
                    </button>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </header>
    </>
  );
}
