"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { getStoredUser, logout, type User } from "@/lib/auth";
import { TOKEN_KEY } from "@/lib/api";
import SidebarV2 from "@/components/sidebar-v2/SidebarV2";
import TopbarV2 from "@/components/sidebar-v2/TopbarV2";
import sidebarStyles from "@/components/sidebar-v2/sidebar-v2.module.css";

const SIDEBAR_KEY = "sidebar-state";

export default function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [sidebarOpen, setSidebarOpen] = useState(true);

  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY);
    const storedUser = getStoredUser();

    if (!token || !storedUser) {
      logout();
      router.replace("/login");
      return;
    }

    const timer = window.setTimeout(() => {
      const saved = localStorage.getItem(SIDEBAR_KEY);
      setSidebarOpen(window.innerWidth <= 900 ? false : saved !== "closed");
      setUser(storedUser);
      setChecking(false);
    }, 0);

    return () => window.clearTimeout(timer);
  }, [router]);

  function toggleSidebar() {
    setSidebarOpen((open) => {
      const next = !open;
      if (window.innerWidth > 900) localStorage.setItem(SIDEBAR_KEY, next ? "open" : "closed");
      return next;
    });
  }

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  if (checking || !user) {
    return <div className="flex min-h-screen items-center justify-center bg-white"><Loader2 className="animate-spin text-blue-600" size={32} /></div>;
  }

  return <div className={`app-layout sidebar-v2-layout ${sidebarStyles.shell} ${sidebarOpen ? "" : sidebarStyles.collapsed}`}>
    <div className={sidebarStyles.waves} style={{ backgroundImage: "url(/header-waves.svg)" }} aria-hidden="true" />
    <SidebarV2 user={user} pathname={pathname} open={sidebarOpen} onToggle={toggleSidebar} onNavigate={() => { if (window.innerWidth <= 900) setSidebarOpen(false); }} />
    <TopbarV2 user={user} onLogout={handleLogout} />
    <main className={`main-content ${sidebarStyles.main}`}>{children}</main>
  </div>;
}

