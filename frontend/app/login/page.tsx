
"use client";

import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Eye, EyeOff } from "lucide-react";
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
        <div className="loading-dots" aria-label="Loading"><i /><i /><i /></div>
      </div>
    );
  }

  return (
    <main className="login-page">
      <div className="login-shell">
        <section className="login-form-panel">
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
                  className="field login-input-password box-border w-full pr-10"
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
              {loading ? <><span>Signing in</span><span className="loading-dots" aria-hidden="true"><i /><i /><i /></span></> : "Sign in"}
            </button>
          </form>

          <p className="login-form-footer">AI-powered recruitment workspace</p>
        </section>
      </div>
    </main>
  );
}
