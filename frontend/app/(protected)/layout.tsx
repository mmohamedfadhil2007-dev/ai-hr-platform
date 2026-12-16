
"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import {
  LayoutDashboard,
  FileText,
  Search,
  BriefcaseBusiness,
  Settings,
  LogOut,
  Menu,
  Loader2,
} from "lucide-react";
import { getStoredUser, logout, type User } from "@/lib/auth";
import { TOKEN_KEY } from "@/lib/api";

const navigation = [
  { label: "Dashboard", href: "/dashboard", icon: LayoutDashboard },
  { label: "All CVs", href: "/resumes", icon: FileText },
  { label: "Candidate Search", href: "/search", icon: Search },
  { label: "JD Builder", href: "/jd-builder", icon: BriefcaseBusiness },
];

export default function ProtectedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();

  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY);
    const storedUser = getStoredUser();

    if (!token || !storedUser) {
      logout();
      router.replace("/login");
      return;
    }

    const timer = window.setTimeout(() => {
      setUser(storedUser);
      setChecking(false);
    }, 0);

    return () => window.clearTimeout(timer);
  }, [router]);

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  if (checking || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-white">
        <Loader2 className="animate-spin text-blue-600" size={32} />
      </div>
    );
  }

  const links = [
    ...navigation,
    ...(user.role === "admin"
      ? [{ label: "Settings", href: "/settings", icon: Settings }]
      : []),
  ];

  return (
    <div className="app-layout">
      {menuOpen && (
        <button
          aria-label="Close navigation menu"
          className="fixed inset-0 z-40 bg-black/60 md:hidden"
          onClick={() => setMenuOpen(false)}
        />
      )}

      <aside
        className={`sidebar ${
          menuOpen ? "translate-x-0" : "-translate-x-full"
        } md:translate-x-0`}
      >
        <Link href="/dashboard" className="brand">
          <span className="brand-mark">
            <BriefcaseBusiness size={19} />
          </span>

          <span>
            HireSight<span className="brand-ai"> AI</span>
            <small>INTELLIGENT HR PLATFORM</small>
          </span>
        </Link>

        <div className="workspace-label">WORKSPACE</div>

        <nav className="nav-list">
          {links.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;

            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMenuOpen(false)}
                className={`nav-link ${active ? "active" : ""}`}
              >
                <Icon size={18} />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="user-chip">
            <div className="avatar">
              {user.username.slice(0, 1).toUpperCase()}
            </div>

            <div>
              <strong>{user.username}</strong>
              <small>{user.role} access</small>
            </div>
          </div>

          <button className="logout" onClick={handleLogout}>
            <LogOut size={16} />
            Sign out
          </button>
        </div>
      </aside>

      <header className="flex h-16 items-center border-b border-slate-200 bg-white px-5 md:hidden">
        <button
          onClick={() => setMenuOpen(true)}
          aria-label="Open navigation menu"
          className="text-slate-700"
        >
          <Menu size={24} />
        </button>

        <span className="ml-4 font-bold text-slate-900">
          HireSight <span className="text-blue-600">AI</span>
        </span>
      </header>

      <main className="main-content">{children}</main>
    </div>
  );
}
