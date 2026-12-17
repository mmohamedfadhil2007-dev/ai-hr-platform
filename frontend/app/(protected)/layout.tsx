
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
  UsersRound,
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
  const [profileOpen, setProfileOpen] = useState(false);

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
      ? [
          { label: "Administration", href: "/administration", icon: UsersRound },
          { label: "Settings", href: "/settings", icon: Settings },
        ]
      : []),
  ];

  return (
    <div className={`app-layout ${menuOpen ? "sidebar-open" : ""}`}>
      <button
        type="button"
        className="sidebar-toggle"
        onClick={() => setMenuOpen((open) => !open)}
        aria-label={menuOpen ? "Close navigation" : "Open navigation"}
        aria-expanded={menuOpen}
      >
        <Menu size={20} />
      </button>
      {menuOpen && (
        <button
          aria-label="Close navigation menu"
          className="sidebar-backdrop"
          onClick={() => setMenuOpen(false)}
        />
      )}

      <aside
        className={`sidebar sidebar-drawer ${menuOpen ? "sidebar-drawer-open" : ""}`}
      >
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
          {profileOpen && (
            <div className="profile-popover" role="menu">
              <button className="profile-logout" onClick={handleLogout} role="menuitem">
                <LogOut size={16} />
                Logout
              </button>
            </div>
          )}
          <button
            type="button"
            className="user-chip"
            onClick={() => setProfileOpen((open) => !open)}
            aria-expanded={profileOpen}
            aria-haspopup="menu"
          >
            <div className="avatar">
              {user.username.slice(0, 1).toUpperCase()}
            </div>

            <div>
              <strong>{user.username}</strong>
              <small>{user.role} access</small>
            </div>
          </button>
        </div>
      </aside>

      <main className="main-content">{children}</main>
    </div>
  );
}
