
"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  BriefcaseBusiness,
  Eye,
  EyeOff,
  Loader2,
} from "lucide-react";
import { login, getStoredUser } from "@/lib/auth";
import { TOKEN_KEY } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY);
    const user = getStoredUser();

    if (token && user) {
      router.replace("/dashboard");
    } else {
      const timer = window.setTimeout(() => setChecking(false), 0);
      return () => window.clearTimeout(timer);
    }
  }, [router]);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError("");
    setLoading(true);

    try {
      await login(username, password);
      router.replace("/dashboard");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Login failed. Please try again."
      );
      setLoading(false);
    }
  }

  if (checking) {
    return (
      <div className="login-page login-page-loading">
        <Loader2 className="login-spinner" size={28} />
      </div>
    );
  }

  return (
    <main className="login-page">
      <div className="login-shell">
        <section className="login-brand-panel">
          <div className="login-orb login-orb-top" />
          <div className="login-orb login-orb-bottom" />

          <div className="login-brand-panel-content">
            <div className="login-brand">
              <div className="login-brand-mark">
                <BriefcaseBusiness size={20} />
              </div>
              <div>
                <div className="login-brand-name">
                  HireSight<span className="login-brand-ai"> AI</span>
                </div>
                <div className="login-brand-caption">
                  INTELLIGENT HR PLATFORM
                </div>
              </div>
            </div>

            <div className="login-brand-copy">
              <p className="login-kicker">
                SMARTER RECRUITMENT
              </p>
              <h1 className="login-brand-title">
                Find the people who move your business forward.
              </h1>
              <p className="login-brand-description">
                Organize your candidate pipeline, surface the strongest matches,
                and make confident hiring decisions from one focused workspace.
              </p>
            </div>
          </div>

          <p className="login-brand-footer">
            AI-powered recruitment, thoughtfully organized.
          </p>
        </section>

        <section className="login-form-panel">
          <div className="login-mobile-brand">
            <div className="login-brand-mark">
              <BriefcaseBusiness size={20} />
            </div>
            <div>
              <div className="login-mobile-brand-name">
                HireSight<span className="login-mobile-brand-ai"> AI</span>
              </div>
              <div className="login-mobile-brand-caption">
                INTELLIGENT HR PLATFORM
              </div>
            </div>
          </div>

          <div className="login-form-header">
            <p className="eyebrow">WELCOME BACK</p>
            <h2 className="page-title login-title">Sign in to your workspace</h2>
            <p className="page-subtitle mt-2">
            Sign in to access your recruitment dashboard.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="login-form">
            <div className="login-field-group">
              <label htmlFor="username" className="field-label">
                Username
              </label>
              <input
                id="username"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Enter your username"
                autoComplete="username"
                required
                className="field"
              />
            </div>

            <div className="login-field-group">
              <label htmlFor="password" className="field-label">
                Password
              </label>
              <div className="login-password-wrap">
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                  required
                  className="field login-input-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="login-password-toggle"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={19} /> : <Eye size={19} />}
                </button>
              </div>
            </div>

            {error && (
              <div role="alert" className="login-error">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="btn login-submit disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading && <Loader2 size={18} className="animate-spin" />}
              {loading ? "Signing in..." : "Sign in"}
            </button>
          </form>

          <p className="login-form-footer">
            HireSight AI <span className="mx-1 text-[#c4cad5]">·</span> AI-powered recruitment platform
          </p>
        </section>
      </div>
    </main>
  );
}
