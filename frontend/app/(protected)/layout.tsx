"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { getStoredUser, logout, type User } from "@/lib/auth";
import { TOKEN_KEY } from "@/lib/api";
import SidebarV2 from "@/components/sidebar-v2/SidebarV2";
import TopbarV2 from "@/components/sidebar-v2/TopbarV2";
import sidebarStyles from "@/components/sidebar-v2/sidebar-v2.module.css";

export default function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);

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
    return <div className="flex min-h-screen items-center justify-center bg-white"><Loader2 className="animate-spin text-blue-600" size={32} /></div>;
  }

  return <div className="app-layout sidebar-v2-layout">
    <SidebarV2 user={user} pathname={pathname} />
    <TopbarV2 user={user} onLogout={handleLogout} />
    <main className={`main-content ${sidebarStyles.main}`}>{children}</main>
  </div>;
}
